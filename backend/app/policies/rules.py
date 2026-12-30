"""Policy facts and an explicit, date-aware override resolver.

The Markdown documents are the human-readable evidence, but this versioned
registry is the executable authority. The model never interprets prose to
choose an amount. Each rule has a stable source section and explicit scope.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Iterable


BASE_EFFECTIVE = date(2026, 1, 1)
ADDENDUM_EFFECTIVE = date(2026, 12, 1)
RETURN_WINDOW_DAYS = 30
FREE_RETURN_DAYS = 14
STANDARD_FEE_BPS = 1000     # 10%; basis points avoid floating-point percentages.
WAIVED_FEE_BPS = 0
STANDARD_SLA_DAYS = 5
REMOTE_SLA_DAYS = 8
BASIS_POINTS = 10000


@dataclass(frozen=True)
class SourceRef:
    document_id: str
    section_id: str

    def inline(self) -> str:
        return f"{self.document_id} §{self.section_id}"


# Phase 03 can reuse these references to link retrieved sections to decisions.
SOURCES = {
    "refund_window": SourceRef("REFUNDS", "R1"),
    "standard_fee": SourceRef("REFUNDS", "R2"),
    "shipping_sla": SourceRef("SHIPPING", "S1"),
    "shipping_escalation": SourceRef("SHIPPING", "S2"),
    "untrusted_data": SourceRef("FRAUD", "F1"),
    "fraud_hold": SourceRef("FRAUD", "F2"),
    "warranty_defect": SourceRef("WARRANTY", "W1"),
    "warranty_review": SourceRef("WARRANTY", "W2"),
    "remote_sla": SourceRef("REGION", "G1"),
    "enterprise_fee": SourceRef("TIER", "T1"),
    "inspection": SourceRef("INSPECT", "I1"),
    "incomplete_inspection": SourceRef("INSPECT", "I2"),
    "payment_math": SourceRef("PAYMENTS", "P1"),
    "duplicate_refund": SourceRef("PAYMENTS", "P2"),
    "human_approval": SourceRef("APPROVAL", "A1"),
    "human_review": SourceRef("APPROVAL", "A2"),
    "defect_addendum": SourceRef("ADDENDUM", "AD1"),
}


class Topic(str, Enum):
    RESTOCKING_FEE = "restocking_fee_bps"
    SHIPPING_SLA = "shipping_sla_business_days"


class PolicyUnavailable(ValueError):
    """Required policy facts or applicable evidence are missing; abstain."""


class PolicyConflict(PolicyUnavailable):
    """Conflicting applicable rules without explicit precedence; escalate."""

    def __init__(self, topic: Topic, rule_ids: tuple[str, ...], citations: tuple[SourceRef, ...]):
        super().__init__(f"Unresolved policy conflict for {topic.value}; human review required.")
        self.rule_ids = rule_ids
        self.citations = citations


@dataclass(frozen=True)
class PolicyContext:
    """Trusted facts supplied by the server, never raw customer claims."""

    as_of: date
    age_days: int | None = None
    tier: str | None = None
    verified_defect: bool | None = None
    region: str | None = None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    topic: Topic
    value: int
    source: SourceRef
    effective_on: date = BASE_EFFECTIVE
    min_age: int | None = None
    max_age: int | None = None
    tier: str | None = None
    verified_defect: bool | None = None
    region: str | None = None
    overrides: tuple[str, ...] = ()

    def applies(self, context: PolicyContext) -> bool:
        """Every scoped condition must match, including the effective date."""
        if context.as_of < self.effective_on:
            return False
        if self.min_age is not None and (context.age_days is None or context.age_days < self.min_age):
            return False
        if self.max_age is not None and (context.age_days is None or context.age_days > self.max_age):
            return False
        if self.tier is not None and context.tier != self.tier:
            return False
        if self.verified_defect is not None and context.verified_defect is not self.verified_defect:
            return False
        return self.region is None or context.region == self.region


RULES = (
    Rule("fee_free_0_14", Topic.RESTOCKING_FEE, WAIVED_FEE_BPS, SOURCES["standard_fee"],
         min_age=0, max_age=FREE_RETURN_DAYS),
    Rule("fee_standard_15_30", Topic.RESTOCKING_FEE, STANDARD_FEE_BPS, SOURCES["standard_fee"],
         min_age=FREE_RETURN_DAYS + 1, max_age=RETURN_WINDOW_DAYS),
    Rule("fee_enterprise_15_30", Topic.RESTOCKING_FEE, WAIVED_FEE_BPS, SOURCES["enterprise_fee"],
         min_age=FREE_RETURN_DAYS + 1, max_age=RETURN_WINDOW_DAYS, tier="ENTERPRISE",
         overrides=("fee_standard_15_30",)),
    Rule("fee_verified_defect_addendum", Topic.RESTOCKING_FEE, WAIVED_FEE_BPS, SOURCES["defect_addendum"],
         effective_on=ADDENDUM_EFFECTIVE, min_age=FREE_RETURN_DAYS + 1, max_age=RETURN_WINDOW_DAYS,
         verified_defect=True, overrides=("fee_standard_15_30",)),
    Rule("shipping_standard_sla", Topic.SHIPPING_SLA, STANDARD_SLA_DAYS, SOURCES["shipping_sla"]),
    Rule("shipping_remote_sla", Topic.SHIPPING_SLA, REMOTE_SLA_DAYS, SOURCES["remote_sla"],
         region="REMOTE", overrides=("shipping_standard_sla",)),
)


@dataclass(frozen=True)
class Resolution:
    value: int
    governing_rule_ids: tuple[str, ...]
    overridden_rule_ids: tuple[str, ...]
    citations: tuple[SourceRef, ...]


def unique_sources(refs: Iterable[SourceRef]) -> tuple[SourceRef, ...]:
    """Deduplicate evidence while preserving stable registry order."""
    return tuple(dict.fromkeys(refs))


def validate_registry(rules: tuple[Rule, ...]) -> None:
    """Reject ambiguous rule definitions or cyclic/cross-topic override edges."""
    by_id = {rule.rule_id: rule for rule in rules}
    if len(by_id) != len(rules):
        raise ValueError("Rule IDs must be unique.")
    for rule in rules:
        for target in rule.overrides:
            if target not in by_id or by_id[target].topic != rule.topic:
                raise ValueError("An override must identify a rule in the same topic.")

    def visit(rule_id: str, path: frozenset[str]) -> None:
        if rule_id in path:
            raise ValueError("Policy override graph contains a cycle.")
        for target in by_id[rule_id].overrides:
            visit(target, path | {rule_id})

    for rule_id in by_id:
        visit(rule_id, frozenset())


def resolve(topic: Topic, context: PolicyContext, rules: tuple[Rule, ...] = RULES) -> Resolution:
    """Filter by applicability, then remove explicitly overridden active rules.

    A later date controls when a rule becomes applicable, not automatic priority.
    An override is allowed only for a declared edge and matching scope. Two
    surviving rules may agree (e.g. Enterprise and defect both waive the fee);
    disagreement without a declared winner must fail closed for human review.
    """
    validate_registry(rules)
    # Do not silently choose a generic rule if facts relevant to exceptions are absent.
    if topic == Topic.RESTOCKING_FEE and (
        type(context.age_days) is not int or context.tier not in {"STANDARD", "ENTERPRISE"}
        or type(context.verified_defect) is not bool
    ):
        raise PolicyUnavailable("Return age, authoritative tier and verified-defect status are required.")
    if topic == Topic.SHIPPING_SLA and context.region not in {"STANDARD", "REMOTE"}:
        raise PolicyUnavailable("Authoritative account region is required.")
    applicable = tuple(r for r in rules if r.topic == topic and r.applies(context))
    if not applicable:
        raise PolicyUnavailable(f"No applicable policy for {topic.value}.")
    suppressed = {target for rule in applicable for target in rule.overrides}
    winners = tuple(r for r in applicable if r.rule_id not in suppressed)
    citations = unique_sources(r.source for r in applicable)
    if len({r.value for r in winners}) != 1:
        raise PolicyConflict(topic, tuple(r.rule_id for r in winners), citations)
    return Resolution(winners[0].value, tuple(r.rule_id for r in winners),
                      tuple(r.rule_id for r in applicable if r.rule_id in suppressed), citations)


def is_within_return_window(age_days: int) -> bool:
    """The UTC-calendar return window is inclusive on both boundaries."""
    return type(age_days) is int and 0 <= age_days <= RETURN_WINDOW_DAYS


def delivery_age_days(delivered_on: date, as_of: date) -> int:
    """Dates from the database and server UTC clock; no model date arithmetic."""
    age = (as_of - delivered_on).days
    if age < 0:
        raise PolicyUnavailable("Verified delivery date is in the future.")
    return age


def round_fee_paise(paid_amount_paise: int, fee_bps: int) -> int:
    """Half-up integer rounding: add half the divisor before floor division."""
    if type(paid_amount_paise) is not int or paid_amount_paise < 0:
        raise ValueError("Paid amount must be nonnegative integer paise.")
    if type(fee_bps) is not int or not 0 <= fee_bps <= BASIS_POINTS:
        raise ValueError("Fee rate must be integer basis points in [0, 10000].")
    return (paid_amount_paise * fee_bps + BASIS_POINTS // 2) // BASIS_POINTS


@dataclass(frozen=True)
class FeeDecision:
    fee_bps: int
    fee_paise: int
    refund_paise: int
    resolution: Resolution
    citations: tuple[SourceRef, ...]


def delivered_return_fee(paid_amount_paise: int, context: PolicyContext) -> FeeDecision:
    """Compute fee for a delivered-return candidate, not final authorization.

    Phase 04 must additionally check payment, fraud, prior refund, inspection,
    shipment and overall eligibility before creating any approval preview.
    """
    if context.age_days is None or not is_within_return_window(context.age_days):
        raise PolicyUnavailable("Outside the verified delivered-return window.")
    if type(paid_amount_paise) is not int or paid_amount_paise <= 0:
        raise PolicyUnavailable("A positive authoritative paid item amount is required.")
    selected = resolve(Topic.RESTOCKING_FEE, context)
    fee = round_fee_paise(paid_amount_paise, selected.value)
    return FeeDecision(selected.value, fee, paid_amount_paise - fee, selected,
                       unique_sources((SOURCES["refund_window"], *selected.citations, SOURCES["payment_math"])))


def shipping_sla(context: PolicyContext) -> Resolution:
    """An SLA target, not a guarantee or inferred shipment arrival date."""
    return resolve(Topic.SHIPPING_SLA, context)


def policy_version(as_of: date) -> str:
    """Bind future approvals to the applicable dated policy version."""
    if as_of < BASE_EFFECTIVE:
        raise PolicyUnavailable("No applicable policy version for this date.")
    return "opsledger-2026-12-01" if as_of >= ADDENDUM_EFFECTIVE else "opsledger-2026-01-01"
