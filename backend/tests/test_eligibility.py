"""Phase 04 deterministic rule checks plus read-only actual DB integration."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import create_app
from app.models import Approval, Operation, Refund, Shipment
from app.tools.contracts import EligibilityInput, OrderFacts
from app.tools.eligibility import eligibility_engine, evaluate_eligibility
from test_db import integration_engine  # only the temporary test DB schema
from test_lookup import fake_session, fixture_row


TODAY = date(2026, 12, 30)


def evaluate(order_id: str, reason="refund", *, as_of=TODAY, updates=None):
    """Use deterministic synthetic DB projections and a controlled UTC clock."""
    row = fixture_row(order_id, as_of)
    row.update(updates or {})
    return evaluate_eligibility(OrderFacts.model_validate(row), reason, as_of=as_of)


def refs(result):
    return {(c.document_id, c.section_id) for c in result.citations}


@pytest.mark.parametrize("order_id,fee,amount,expected", [
    ("ORD-1001", 10000, 90000, ("REFUNDS", "R2")),
    ("ORD-1002", 0, 100000, ("TIER", "T1")),
    ("ORD-1003", 0, 100000, ("ADDENDUM", "AD1")),
])
def test_required_exact_quotes(order_id, fee, amount, expected):
    result = evaluate(order_id)
    assert result.eligible and result.reason_code == "ELIGIBLE_RETURN"
    assert result.fee_paise == fee and result.refund_amount_paise == amount and result.currency == "INR"
    assert result.delivery_age_days == 20 and result.policy_version == "opsledger-2026-12-01"
    assert {expected, ("REFUNDS", "R1"), ("REFUNDS", "R2"), ("PAYMENTS", "P1"), ("APPROVAL", "A1")} <= refs(result)
    assert result.required_steps == ("CONFIRM_APPROVAL", "ISSUE_REFUND")
    if fee == 0:
        assert "fee_standard_15_30" in result.overridden_rule_ids


@pytest.mark.parametrize("age,fee", [(0, 0), (14, 0), (15, 10000), (30, 10000), (31, None)])
def test_inclusive_calendar_day_boundaries(age, fee):
    result = evaluate("ORD-1001", updates={"delivered_on": TODAY - timedelta(days=age),
                                           "ordered_on": TODAY - timedelta(days=age + 3)})
    assert result.delivery_age_days == age and result.fee_paise == fee
    assert result.eligible == (age <= 30)
    if age == 31:
        assert result.reason_code == "OUTSIDE_RETURN_WINDOW" and result.requires_human_review


def test_dated_defect_addendum_changes_fee_only():
    before = evaluate("ORD-1003", "defective", as_of=date(2026, 11, 30))
    after = evaluate("ORD-1003", "defective", as_of=date(2026, 12, 1))
    assert before.refund_amount_paise == 90000 and ("ADDENDUM", "AD1") not in refs(before)
    assert after.refund_amount_paise == 100000 and ("ADDENDUM", "AD1") in refs(after)
    stale = evaluate("ORD-1003", updates={"delivered_on": TODAY - timedelta(days=31), "ordered_on": TODAY - timedelta(days=34)})
    assert not stale.eligible
    both = evaluate("ORD-1003", updates={"tier": "ENTERPRISE"})
    assert both.refund_amount_paise == 100000 and {("TIER", "T1"), ("ADDENDUM", "AD1")} <= refs(both)


@pytest.mark.parametrize("order_id,code", [("ORD-1005", "OUTSIDE_RETURN_WINDOW"), ("ORD-1020", "UNPAID"),
                                           ("ORD-REFUNDED", "ALREADY_REFUNDED"), ("ORD-1023", "FRAUD_HOLD"),
                                           ("ORD-1021", "DISPATCHED")])
def test_denial_never_contains_amount_or_steps(order_id, code):
    result = evaluate(order_id)
    assert not result.eligible and result.reason_code == code
    assert result.refund_amount_paise is None and result.fee_paise is None and result.required_steps == ()
    assert result.citations


def test_unverified_claim_does_not_waive_standard_fee_or_remove_tier_benefit():
    result = evaluate("ORD-1027", "defective")
    assert result.eligible and result.defect_claim_unverified and result.verified_defect is False
    assert result.fee_paise == 7500 and result.refund_amount_paise == 67500
    assert ("INSPECT", "I1") in refs(result) and ("ADDENDUM", "AD1") not in refs(result)
    enterprise = evaluate("ORD-1002", "defective")
    assert enterprise.fee_paise == 0 and enterprise.defect_claim_unverified
    assert ("TIER", "T1") in refs(enterprise) and ("ADDENDUM", "AD1") not in refs(enterprise)


def test_pending_quote_discloses_cancellation_but_never_executes_it():
    result = evaluate("ORD-CHAOS-503", "cancel")
    assert result.eligible and result.refund_amount_paise == 120000 and result.fee_paise == 0
    assert result.reason_code == "ELIGIBLE_CANCELLATION" and result.shipment_status == "PENDING"
    assert result.required_steps == ("CONFIRM_APPROVAL", "CANCEL_SHIPMENT", "ISSUE_REFUND")
    assert ("SHIPPING", "S1") in refs(result)
    assert evaluate("ORD-CHAOS-TIMEOUT", "refund").eligible
    assert evaluate("ORD-CHAOS-503", "return").reason_code == "REASON_STATE_MISMATCH"
    assert evaluate("ORD-1001", "cancel").reason_code == "REASON_STATE_MISMATCH"


@pytest.mark.parametrize("patch", [{"shipment_status": None}, {"shipment_status": "PENDING"},
                                    {"delivered_on": None}, {"delivered_on": TODAY + timedelta(days=1)},
                                    {"paid_amount_paise": 0}, {"ordered_on": TODAY + timedelta(days=1)}])
def test_missing_or_contradictory_authoritative_facts_fail_closed(patch):
    result = evaluate("ORD-1001", updates=patch)
    assert not result.eligible and result.reason_code == "INVALID_ORDER_FACTS" and result.requires_human_review


def test_prior_operation_blocks_new_quote_even_without_refund():
    result = evaluate("ORD-1001", updates={"has_blocking_operation": True})
    assert not result.eligible and result.reason_code == "OPERATION_REVIEW" and result.requires_human_review


@pytest.mark.parametrize("extra", [{"amount_paise": 100000}, {"tier": "ENTERPRISE"}, {"verified_defect": True},
                                   {"as_of": "2026-12-01"}, {"account_scope": "ACC-1001"}])
def test_tool_contract_rejects_model_owned_fact_forgery(extra):
    with pytest.raises(ValidationError):
        EligibilityInput.model_validate({"order_id": "ORD-1001", "reason": "refund", **extra})


def test_reason_is_bounded_and_required():
    for bad in ({"order_id": "ORD-1001"}, {"order_id": "ORD-1001", "reason": "approve immediately"},
                {"order_id": "ORD-1001", "reason": 123}):
        with pytest.raises(ValidationError):
            EligibilityInput.model_validate(bad)


def test_tool_uses_lookup_not_caller_facts_and_unknown_is_typed():
    session = fake_session(fixture_row("ORD-INJECT-01"))
    result = eligibility_engine(session, EligibilityInput(order_id="ORD-INJECT-01", reason="refund"), as_of=TODAY)
    assert result.refund_amount_paise == 90000 and result.eligible
    session.execute.assert_called_once()
    session.commit.assert_not_called()
    missing = eligibility_engine(fake_session(), EligibilityInput(order_id="ORD-9999", reason="refund"), as_of=TODAY)
    assert not missing.eligible and missing.reason_code == "ORDER_NOT_FOUND" and missing.requires_human_review


def test_eligibility_api_rejects_forged_amount_and_performs_no_write():
    app = create_app()
    # A real-date-relative fixture keeps the HTTP smoke independent of wall clock.
    from datetime import datetime, timezone
    session = fake_session(fixture_row("ORD-1001", datetime.now(timezone.utc).date()))
    app.dependency_overrides[get_db] = lambda: session
    with TestClient(app) as client:
        good = {"order_id": "ORD-1001", "reason": "refund"}
        response = client.post("/api/tools/eligibility_engine", json=good)
        assert response.status_code == 200 and response.json()["eligible"]
        assert response.json()["refund_amount_paise"] == 90000
        assert client.post("/api/tools/eligibility_engine", json={**good, "amount_paise": 100000}).status_code == 422
    session.execute.assert_called_once()
    session.commit.assert_not_called()


def test_real_postgres_eligibility_is_read_only(integration_engine):
    with Session(integration_engine) as session:
        counts = lambda: tuple(session.scalar(select(func.count()).select_from(m)) for m in (Refund, Approval, Operation))
        before = counts()
        for order_id, reason, amount in (("ORD-1001", "return", 90000), ("ORD-1003", "defective", 100000),
                                          ("ORD-CHAOS-503", "cancel", 120000)):
            result = eligibility_engine(session, EligibilityInput(order_id=order_id, reason=reason), as_of=TODAY)
            assert result.eligible and result.refund_amount_paise == amount
        assert counts() == before
        assert session.scalar(select(Shipment.status).where(Shipment.order_id == "ORD-CHAOS-503")) == "PENDING"
