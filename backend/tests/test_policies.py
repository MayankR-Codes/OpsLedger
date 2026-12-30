"""Phase 02: policy facts, explicit precedence, boundaries and citations.

These pure tests need neither PostgreSQL nor Gemini. They isolate the rules
that later typed eligibility tools will call with authoritative database facts.
"""

from dataclasses import replace
from datetime import date
from pathlib import Path
import re

import pytest

from app.policies.rules import (
    ADDENDUM_EFFECTIVE, BASE_EFFECTIVE, RULES, SOURCES,
    PolicyConflict, PolicyContext, PolicyUnavailable, Topic,
    delivered_return_fee, delivery_age_days, is_within_return_window,
    policy_version, resolve, round_fee_paise, shipping_sla, validate_registry,
)


TODAY = date(2026, 12, 30)


def fee_context(age: int, *, tier: str = "STANDARD", defect: bool = False, as_of: date = TODAY) -> PolicyContext:
    """Helper models trusted DB facts; customer assertions never set defect."""
    return PolicyContext(as_of=as_of, age_days=age, tier=tier, verified_defect=defect)


@pytest.mark.parametrize(("age", "expected_fee"), [(0, 0), (14, 0), (15, 10000), (30, 10000)])
def test_return_window_and_fee_boundaries(age, expected_fee):
    decision = delivered_return_fee(100000, fee_context(age))
    assert is_within_return_window(age)
    assert decision.fee_paise == expected_fee
    assert decision.refund_paise == 100000 - expected_fee
    assert SOURCES["refund_window"] in decision.citations
    assert SOURCES["payment_math"] in decision.citations


@pytest.mark.parametrize("age", [-1, 31])
def test_outside_window_never_gets_fee_exception(age):
    assert not is_within_return_window(age)
    with pytest.raises(PolicyUnavailable):
        delivered_return_fee(100000, fee_context(age, tier="ENTERPRISE", defect=True))


def test_enterprise_override_preserves_baseline_evidence():
    result = delivered_return_fee(100000, fee_context(20, tier="ENTERPRISE"))
    assert result.fee_paise == 0 and result.refund_paise == 100000
    assert result.resolution.governing_rule_ids == ("fee_enterprise_15_30",)
    assert result.resolution.overridden_rule_ids == ("fee_standard_15_30",)
    assert SOURCES["standard_fee"] in result.citations
    assert SOURCES["enterprise_fee"] in result.citations


def test_defect_addendum_before_and_on_effective_date():
    before = delivered_return_fee(100000, fee_context(20, defect=True, as_of=date(2026, 11, 30)))
    active = delivered_return_fee(100000, fee_context(20, defect=True, as_of=ADDENDUM_EFFECTIVE))
    assert before.fee_paise == 10000 and active.fee_paise == 0
    assert SOURCES["defect_addendum"] not in before.citations
    assert SOURCES["defect_addendum"] in active.citations
    assert SOURCES["standard_fee"] in active.citations
    assert policy_version(date(2026, 11, 30)) != policy_version(ADDENDUM_EFFECTIVE)


def test_two_compatible_exceptions_agree_and_cite_both():
    result = delivered_return_fee(100000, fee_context(20, tier="ENTERPRISE", defect=True))
    assert result.fee_paise == 0
    assert set(result.resolution.governing_rule_ids) == {"fee_enterprise_15_30", "fee_verified_defect_addendum"}
    assert {SOURCES["standard_fee"], SOURCES["enterprise_fee"], SOURCES["defect_addendum"]} <= set(result.citations)


def test_shipping_region_override():
    general = shipping_sla(PolicyContext(as_of=TODAY, region="STANDARD"))
    remote = shipping_sla(PolicyContext(as_of=TODAY, region="REMOTE"))
    assert general.value == 5 and remote.value == 8
    assert remote.overridden_rule_ids == ("shipping_standard_sla",)
    assert remote.citations == (SOURCES["shipping_sla"], SOURCES["remote_sla"])


def test_conflicting_equal_authority_rules_require_human_review():
    # Invent a test-only competing rule with no declared override relationship.
    base = next(rule for rule in RULES if rule.rule_id == "shipping_standard_sla")
    conflict = replace(base, rule_id="test_unresolved", value=7)
    with pytest.raises(PolicyConflict) as exc:
        resolve(Topic.SHIPPING_SLA, PolicyContext(as_of=TODAY, region="STANDARD"), RULES + (conflict,))
    assert set(exc.value.rule_ids) == {"shipping_standard_sla", "test_unresolved"}


def test_missing_facts_and_inactive_policy_abstain():
    with pytest.raises(PolicyUnavailable):
        shipping_sla(PolicyContext(as_of=TODAY))
    with pytest.raises(PolicyUnavailable):
        delivered_return_fee(100000, PolicyContext(as_of=TODAY, age_days=20, tier="STANDARD"))
    with pytest.raises(PolicyUnavailable):
        shipping_sla(PolicyContext(as_of=date(2025, 12, 31), region="STANDARD"))
    with pytest.raises(PolicyUnavailable):
        delivered_return_fee(0, fee_context(20))
    with pytest.raises(PolicyUnavailable):
        delivery_age_days(date(2026, 12, 31), TODAY)
    assert delivery_age_days(date(2026, 12, 10), TODAY) == 20


@pytest.mark.parametrize(("amount", "expected"), [(100000, 10000), (104, 10), (105, 11), (106, 11)])
def test_round_half_up_integer_paise(amount, expected):
    assert round_fee_paise(amount, 1000) == expected


def test_rule_registry_rejects_cycles_and_unknown_target():
    validate_registry(RULES)
    base = next(rule for rule in RULES if rule.rule_id == "shipping_standard_sla")
    with pytest.raises(ValueError, match="cycle"):
        validate_registry(tuple(replace(r, overrides=("shipping_remote_sla",)) if r == base else r for r in RULES))
    with pytest.raises(ValueError, match="same topic"):
        validate_registry(tuple(replace(r, overrides=("nonexistent",)) if r == base else r for r in RULES))


def test_ten_document_ids_sections_and_effective_dates_match_registry():
    """Prevent a renamed/missing section from silently breaking citations."""
    root = Path(__file__).resolve().parent.parent / "knowledge"
    files = sorted(root.glob("*.md"))
    assert len(files) == 10
    documents = {}
    for file in files:
        text = file.read_text(encoding="utf-8")
        doc_id = re.search(r"^Document ID: ([A-Z]+)$", text, re.MULTILINE)
        effective = re.search(r"^Effective date: (\d{4}-\d{2}-\d{2})$", text, re.MULTILINE)
        sections = re.findall(r"^## ([A-Z]+\d+)\s", text, re.MULTILINE)
        assert doc_id and effective and sections, file.name
        assert doc_id.group(1) not in documents
        assert len(sections) == len(set(sections))
        documents[doc_id.group(1)] = (date.fromisoformat(effective.group(1)), set(sections))
    assert set(documents) == {ref.document_id for ref in SOURCES.values()}
    for ref in SOURCES.values():
        assert ref.section_id in documents[ref.document_id][1]
    for rule in RULES:
        assert rule.effective_on == documents[rule.source.document_id][0]
    assert documents["REFUNDS"][0] == BASE_EFFECTIVE
    assert documents["ADDENDUM"][0] == ADDENDUM_EFFECTIVE
