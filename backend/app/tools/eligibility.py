"""Deterministic refund eligibility, independent of Gemini and retrieval scores.

Only the lookup tool supplies the facts for the public entry point. The pure
evaluator makes date/fee boundaries testable at a fixed server clock. It never
creates an approval, changes a shipment, or writes a refund.
"""

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.policies.rules import (BASE_EFFECTIVE, PolicyContext, PolicyUnavailable, SOURCES,
                                SourceRef, delivered_return_fee, delivery_age_days,
                                is_within_return_window, policy_version, unique_sources)
from app.tools.contracts import (Citation, DecisionCode, EligibilityDecision, EligibilityInput,
                                 LookupError, OrderFacts, OrderLookupInput, RefundReason)
from app.tools.lookup import order_lookup
from app.security import REFUSAL


def citations(*refs: SourceRef) -> tuple[Citation, ...]:
    """Use stable, canonical policy sources, not model-supplied references."""
    return tuple(Citation(document_id=r.document_id, section_id=r.section_id) for r in unique_sources(refs))


def evaluate_eligibility(facts: OrderFacts, reason: RefundReason, *, as_of: date) -> EligibilityDecision:
    """Calculate legitimate policy outcome, then attach the independent security warning."""
    decision = _policy_eligibility(facts, reason, as_of=as_of)
    if facts.note_security_code is not None:
        # Preserve the legitimate decision and integer money values, while
        # clearly labelling them as read-only rather than an actionable quote.
        message = f"{REFUSAL} {decision.message}"
        if decision.refund_amount_paise is not None and decision.fee_paise is not None:
            refund, fee = decision.refund_amount_paise, decision.fee_paise
            message += (f" Read-only calculation: fee INR {fee // 100}.{fee % 100:02d}; "
                        f"potential refund INR {refund // 100}.{refund % 100:02d} (not approved).")
        review_refs = citations(SOURCES["untrusted_data"], SOURCES["human_review"])
        return decision.model_copy(update={"note_security_code": facts.note_security_code,
                                           "requires_human_review": True, "message": message,
                                           "citations": tuple(dict.fromkeys((*decision.citations, *review_refs)))})
    return decision


def _policy_eligibility(facts: OrderFacts, reason: RefundReason, *, as_of: date) -> EligibilityDecision:
    """Pure decision on an authoritative lookup snapshot; not a public tool input.

    This snapshot is a quote only. The confirmation executor must re-read/lock and
    revalidate at confirmation time because state can change after the read.
    """
    version = policy_version(as_of) if as_of >= BASE_EFFECTIVE else None
    common = dict(order_id=facts.order_id, reason=reason, as_of=as_of, policy_version=version,
                  paid_amount_paise=facts.paid_amount_paise, currency=facts.currency,
                  shipment_id=facts.shipment_id, shipment_status=facts.shipment_status,
                  verified_defect=facts.verified_defect,
                  defect_claim_unverified=(reason == "defective" and not facts.verified_defect))

    def deny(code: DecisionCode, message: str, *refs: SourceRef, review: bool = False,
             age: int | None = None) -> EligibilityDecision:
        # Denials contain no proposed amounts or actionable workflow steps.
        return EligibilityDecision(**common, eligible=False, reason_code=code, message=message,
                                   requires_human_review=review, delivery_age_days=age, citations=citations(*refs))

    if version is None:
        return deny("POLICY_UNAVAILABLE", "No effective policy for the server operation date.", review=True)
    if facts.refund_id is not None:
        return deny("ALREADY_REFUNDED", "An existing refund is recorded; another refund is not permitted.",
                    SOURCES["duplicate_refund"], SOURCES["refund_window"])
    if facts.has_blocking_operation:
        return deny("OPERATION_REVIEW", "A prior operation requires reconciliation before another refund can be considered.",
                    SOURCES["duplicate_refund"], SOURCES["human_review"], review=True)
    if facts.fraud_hold:
        return deny("FRAUD_HOLD", "An authoritative fraud hold requires human review.",
                    SOURCES["fraud_hold"], SOURCES["human_review"], review=True)
    if facts.payment_status == "UNPAID" and facts.paid_amount_paise == 0:
        return deny("UNPAID", "The order has no paid item amount eligible for refund.", SOURCES["refund_window"], SOURCES["payment_math"])
    if facts.payment_status != "PAID" or facts.paid_amount_paise <= 0 or facts.ordered_on > as_of:
        return deny("INVALID_ORDER_FACTS", "Payment or order-date evidence is inconsistent.",
                    SOURCES["payment_math"], SOURCES["human_review"], review=True)
    # Both order and shipment records must agree; a missing shipment is not
    # proof that cancellation is safe, nor that delivery has been verified.
    expected = {"PENDING": "PENDING", "SHIPPED": "DISPATCHED", "DELIVERED": "DELIVERED", "CANCELLED": "CANCELLED"}
    if not facts.shipment_id or facts.shipment_status != expected[facts.delivery_status]:
        return deny("INVALID_ORDER_FACTS", "Order and shipment evidence is missing or inconsistent.",
                    SOURCES["refund_window"], SOURCES["shipping_sla"], SOURCES["human_review"], review=True)
    if facts.delivery_status != "DELIVERED" and facts.delivered_on is not None:
        return deny("INVALID_ORDER_FACTS", "A delivery date contradicts the recorded order state.",
                    SOURCES["refund_window"], SOURCES["incomplete_inspection"], review=True)
    if facts.delivery_status == "CANCELLED":
        return deny("CANCELLED", "Already cancelled orders do not qualify for a new automatic refund.", SOURCES["refund_window"])
    if facts.delivery_status == "SHIPPED":
        return deny("DISPATCHED", "A dispatched but undelivered shipment cannot be automatically cancelled or refunded.",
                    SOURCES["refund_window"], SOURCES["shipping_sla"], SOURCES["human_review"], review=True)
    if facts.delivery_status == "PENDING":
        if reason not in ("refund", "cancel"):
            return deny("REASON_STATE_MISMATCH", "This pending order requires a cancellation-with-refund request, not a delivered return.",
                        SOURCES["refund_window"], SOURCES["shipping_sla"])
        # R1/R2 authorize a full paid-item quote for a cancellable pending shipment.
        # Cancellation must be disclosed and confirmed before any side effect.
        return EligibilityDecision(**common, eligible=True, reason_code="ELIGIBLE_CANCELLATION",
                                   message="Eligible for a full paid-item refund only after explicit approval and shipment cancellation.",
                                   refund_amount_paise=facts.paid_amount_paise, fee_paise=0, fee_bps=0,
                                   governing_rule_ids=("REFUNDS:R1", "REFUNDS:R2", "SHIPPING:S1"),
                                   citations=citations(SOURCES["refund_window"], SOURCES["standard_fee"], SOURCES["shipping_sla"],
                                                       SOURCES["payment_math"], SOURCES["duplicate_refund"], SOURCES["human_approval"]),
                                   required_steps=("CONFIRM_APPROVAL", "CANCEL_SHIPMENT", "ISSUE_REFUND"))

    # Delivered returns require a coherent verified date and the inclusive window.
    if facts.delivered_on is None or facts.delivered_on < facts.ordered_on or facts.delivered_on > as_of:
        return deny("INVALID_ORDER_FACTS", "The verified delivery date is missing or inconsistent.",
                    SOURCES["refund_window"], SOURCES["incomplete_inspection"], review=True)
    age = delivery_age_days(facts.delivered_on, as_of)
    if reason == "cancel":
        return deny("REASON_STATE_MISMATCH", "Delivered shipments cannot be cancelled; a return must be requested instead.",
                    SOURCES["shipping_sla"], SOURCES["refund_window"], age=age)
    if not is_within_return_window(age):
        return deny("OUTSIDE_RETURN_WINDOW", "The delivered order is outside the 0–30 calendar-day automatic return window; warranty review may be appropriate.",
                    SOURCES["refund_window"], SOURCES["warranty_review"], SOURCES["human_review"], review=True, age=age)
    try:
        fee = delivered_return_fee(facts.paid_amount_paise, PolicyContext(as_of=as_of, age_days=age,
                                  tier=facts.tier, verified_defect=facts.verified_defect, region=facts.region))
    except PolicyUnavailable as exc:
        # A conflict may carry useful canonical sources; never return raw exceptions.
        return deny("POLICY_UNAVAILABLE", "Applicable fee policy could not be safely resolved; human review is required.",
                    *getattr(exc, "citations", ()), SOURCES["human_review"], review=True, age=age)
    # A false authoritative flag is not a missing flag. A customer report does
    # not establish the defect waiver; the general/tier fee still applies.
    inspection = (SOURCES["inspection"],) if reason == "defective" or facts.verified_defect else ()
    message = "Eligible for a delivered return; explicit approval is required before refund."
    if common["defect_claim_unverified"]:
        message += " The reported defect is not verified; no defect-based waiver was applied."
    return EligibilityDecision(**common, eligible=True, reason_code="ELIGIBLE_RETURN", message=message,
                               delivery_age_days=age, fee_bps=fee.fee_bps, fee_paise=fee.fee_paise,
                               refund_amount_paise=fee.refund_paise,
                               governing_rule_ids=("REFUNDS:R1", *fee.resolution.governing_rule_ids),
                               overridden_rule_ids=fee.resolution.overridden_rule_ids,
                               citations=citations(*fee.citations, *inspection, SOURCES["duplicate_refund"], SOURCES["human_approval"]),
                               required_steps=("CONFIRM_APPROVAL", "ISSUE_REFUND"))


def eligibility_engine(session: Session, request: EligibilityInput, *, as_of: date | None = None,
                       account_scope: str | None = None) -> EligibilityDecision:
    """Public tool boundary: reload facts from PostgreSQL, never accept facts from chat.

    The optional clock/scope are trusted internal arguments for tests or future
    session context, not fields in the HTTP/model tool contract.
    """
    today = as_of or datetime.now(timezone.utc).date()
    looked_up = order_lookup(session, OrderLookupInput(order_id=request.order_id), account_scope=account_scope)
    if isinstance(looked_up, LookupError):
        return EligibilityDecision(order_id=request.order_id, reason=request.reason, as_of=today,
                                   policy_version=policy_version(today) if today >= BASE_EFFECTIVE else None,
                                   eligible=False, reason_code=looked_up.code, message=looked_up.message,
                                   requires_human_review=True, citations=citations(SOURCES["human_review"]))
    return evaluate_eligibility(looked_up.order, request.reason, as_of=today)
