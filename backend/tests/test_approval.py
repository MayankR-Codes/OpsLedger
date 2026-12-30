"""Phase 05 scope/approval checks; live DB tests use disposable test schema only."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import create_app
from app.models import Approval, Operation, Order, Refund, Shipment, TicketSession
from app.services.approval_contracts import ApprovalPreview, ApprovalScope
from app.services.refunds import (APPROVAL_TTL, confirm_refund, invalidate_pending, load_scope,
                                  preview_approval, same_quote, start_session)
from app.tools.contracts import EligibilityInput, LookupSuccess, OrderFacts, RefundExecutorInput, RefundExecutorResult
from app.tools.eligibility import evaluate_eligibility
from test_db import FIXED_DATE, integration_engine
from test_lookup import fixture_row


NOW = datetime.combine(FIXED_DATE, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=12)


def make_scope(order_id="ORD-1001", reason="return"):
    facts = OrderFacts.model_validate(fixture_row(order_id))
    return ApprovalScope(operation_id="operation-1", idempotency_key="key-1", facts=facts,
                         decision=evaluate_eligibility(facts, reason, as_of=FIXED_DATE))


def make_approval(scope=None):
    scope = scope or make_scope()
    quote = scope.decision
    return Approval(approval_id="approval-1", session_id="session-1", order_id=quote.order_id,
                    amount_paise=quote.refund_amount_paise, fee_paise=quote.fee_paise,
                    reason=quote.reason, policy_version=quote.policy_version, status="PENDING",
                    expires_at=NOW + APPROVAL_TTL, scope=scope.model_dump(mode="json"))


def confirm_input(preview):
    return RefundExecutorInput(approval_id=preview.approval_id, idempotency_key=preview.idempotency_key)


def create_preview(engine, order_id="ORD-1001", reason="return", *, session_id=None):
    """Use a real short-lived session for each simulated browser action."""
    with Session(engine) as db:
        sid = session_id or start_session(db)
        preview = preview_approval(db, sid, EligibilityInput(order_id=order_id, reason=reason), now=NOW)
        return sid, preview


@pytest.mark.parametrize("extra", [{"amount_paise": 100000}, {"session_id": "fake"}, {"approved": True},
                                   {"reason": "cancel"}, {"order_id": "ORD-1002"}, {"policy_version": "fake"}])
def test_confirm_contract_accepts_only_server_issued_pair(extra):
    with pytest.raises(ValidationError):
        RefundExecutorInput.model_validate({"approval_id": "approval-1", "idempotency_key": "key-1", **extra})


def test_scope_json_roundtrip_and_relational_checks():
    scope = make_scope()
    approval = make_approval(scope)
    assert load_scope(approval) == scope
    assert approval.amount_paise == 90000 and approval.fee_paise == 10000
    assert scope.decision.required_steps == ("CONFIRM_APPROVAL", "ISSUE_REFUND")
    approval.amount_paise = 100000
    assert load_scope(approval) is None
    approval.scope = None
    assert load_scope(approval) is None


@pytest.mark.parametrize("change", [{"tier": "ENTERPRISE"}, {"paid_amount_paise": 120000},
                                    {"verified_defect": True}, {"fraud_hold": True},
                                    {"shipment_id": "SHP-CHANGED"}, {"refund_id": "REF-EXISTING"}])
def test_revalidation_detects_changed_snapshot(change):
    scope = make_scope()
    row = scope.facts.model_dump()
    row.update(change)
    facts = OrderFacts.model_validate(row)
    current = evaluate_eligibility(facts, scope.decision.reason, as_of=FIXED_DATE)
    assert not same_quote(scope, facts, current)


def test_revalidation_rejects_changed_operation_date_even_if_fee_same():
    scope = make_scope()
    tomorrow = evaluate_eligibility(scope.facts, scope.decision.reason, as_of=FIXED_DATE + timedelta(days=1))
    assert tomorrow.refund_amount_paise == scope.decision.refund_amount_paise
    assert not same_quote(scope, scope.facts, tomorrow)


def test_preview_service_constructs_only_pending_approval_offline(monkeypatch):
    db = MagicMock(spec=Session)
    ticket = TicketSession(session_id="session-1", context={})
    scope = make_scope()
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (None, None))
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda *_: LookupSuccess(order=scope.facts))
    result = preview_approval(db, "session-1", EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
    assert result.status == "pending" and result.decision.refund_amount_paise == 90000
    created = db.add.call_args.args[0]
    assert isinstance(created, Approval) and created.status == "PENDING"
    assert load_scope(created).idempotency_key == result.idempotency_key
    assert ticket.context["pending_approval_id"] == created.approval_id
    db.add.assert_called_once()
    db.begin.assert_called_once()


@pytest.mark.parametrize("sqlstate,code", [("42703", "DATABASE_SCHEMA_OUTDATED"),
                                         ("42P01", "DATABASE_SCHEMA_MISSING"),
                                         ("42501", "DATABASE_PERMISSION_DENIED"),
                                         ("08006", "DATABASE_UNAVAILABLE")])
def test_preview_reports_safe_postgresql_error_category(sqlstate, code, monkeypatch):
    """Simulate a failed commit without leaking SQL, parameters or driver messages."""
    class DriverError(Exception):
        pass
    original = DriverError("private connection details")
    original.sqlstate = sqlstate
    db = MagicMock(spec=Session)
    db.begin.return_value.__exit__.side_effect = ProgrammingError("private SQL", {}, original)
    ticket = TicketSession(session_id="session-1", context={})
    scope = make_scope()
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (None, None))
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda *_: LookupSuccess(order=scope.facts))
    result = preview_approval(db, "session-1", EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
    assert result.status == "rejected" and result.code == code
    assert "private" not in result.model_dump_json() and "No refund was executed" in result.message


@pytest.mark.parametrize("case,code", [("expired", "APPROVAL_EXPIRED"), ("wrong_key", "KEY_SCOPE_MISMATCH"),
                                      ("inactive", "APPROVAL_INACTIVE"), ("changed_facts", "APPROVAL_STALE"),
                                      ("foreign", "APPROVAL_NOT_FOUND")])
def test_confirm_service_rejects_before_effect_offline(case, code, monkeypatch):
    db = MagicMock(spec=Session)
    approval = make_approval()
    scope = load_scope(approval)
    ticket = TicketSession(session_id="session-1", current_order_id=approval.order_id,
                           context={"pending_approval_id": approval.approval_id})
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (Order(order_id=approval.order_id), Shipment(shipment_id="SHP-1001")))
    facts = scope.facts.model_copy(update={"tier": "ENTERPRISE"}) if case == "changed_facts" else scope.facts
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda *_: LookupSuccess(order=facts))
    effect = MagicMock()
    monkeypatch.setattr("app.services.refunds.execute_confirmed_workflow", effect)
    db.scalar.side_effect = [None if case == "foreign" else approval, None]
    key = "wrong" if case == "wrong_key" else scope.idempotency_key
    if case == "inactive":
        approval.status = "CANCELLED"
    result = confirm_refund(db, ticket.session_id, RefundExecutorInput(approval_id=approval.approval_id, idempotency_key=key),
                            now=NOW + APPROVAL_TTL if case == "expired" else NOW)
    assert result.code == code and result.status == "rejected"
    effect.assert_not_called()
    db.add.assert_not_called()


def test_confirm_service_matching_scope_enters_effect_offline(monkeypatch):
    db = MagicMock(spec=Session)
    approval = make_approval()
    scope = load_scope(approval)
    ticket = TicketSession(session_id="session-1", current_order_id=approval.order_id,
                           context={"pending_approval_id": approval.approval_id})
    db.scalar.side_effect = [approval, None]
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (Order(order_id=approval.order_id), Shipment(shipment_id="SHP-1001")))
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda *_: LookupSuccess(order=scope.facts))
    effect = MagicMock(return_value=RefundExecutorResult(status="succeeded", code="REFUND_SUCCEEDED", message="Recorded"))
    monkeypatch.setattr("app.services.refunds.execute_confirmed_workflow", effect)
    result = confirm_refund(db, ticket.session_id, RefundExecutorInput(approval_id=approval.approval_id, idempotency_key=scope.idempotency_key), now=NOW)
    assert result.status == "succeeded" and ticket.context["pending_approval_id"] is None
    effect.assert_called_once()


def test_http_explicit_confirmation_route_and_cookie(monkeypatch):
    """Offline route wiring test: injected service, not a live DB mutation claim."""
    app = create_app()
    db = MagicMock(spec=Session)
    app.dependency_overrides[get_db] = lambda: db
    issue = MagicMock(return_value="browser-session-1")
    preview = MagicMock(return_value=ApprovalPreview(status="pending", code="APPROVAL_PENDING", message="Review",
                        decision=make_scope().decision, approval_id="approval-1", operation_id="operation-1",
                        idempotency_key="key-1", expires_at=NOW + APPROVAL_TTL))
    execute = MagicMock(return_value=RefundExecutorResult(status="succeeded", code="REFUND_SUCCEEDED", message="Recorded",
                         operation_id="operation-1", refund_id="refund-1", amount_paise=90000, currency="INR"))
    monkeypatch.setattr("app.approval_routes.start_session", issue)
    monkeypatch.setattr("app.approval_routes.preview_approval", preview)
    monkeypatch.setattr("app.approval_routes.confirm_refund", execute)
    with TestClient(app) as client:
        session = client.post("/api/approvals/session")
        assert session.status_code == 200 and "HttpOnly" in session.headers["set-cookie"] and "SameSite=strict" in session.headers["set-cookie"]
        assert session.json() == {"status": "ready"}
        res = client.post("/api/approvals/preview", json={"order_id": "ORD-1001", "reason": "return"})
        assert res.json()["status"] == "pending"
        execute.assert_not_called()
        assert client.post("/api/approvals/confirm", json={"message": "yes"}).status_code == 422
        assert client.post("/api/tools/refund_executor", json={"approval_id": "approval-1", "idempotency_key": "key-1"}).status_code == 404
        assert client.post("/api/approvals/confirm", json={"approval_id": "approval-1", "idempotency_key": "key-1", "amount_paise": 1}).status_code == 422
        execute.assert_not_called()
        result = client.post("/api/approvals/confirm", json={"approval_id": "approval-1", "idempotency_key": "key-1"})
        assert result.json()["refund_id"] == "refund-1"
    assert execute.call_args.args[1] == "browser-session-1"
    assert preview.call_args.args[1] == "browser-session-1"


def test_preview_persists_only_metadata_and_expiry(integration_engine):
    sid, result = create_preview(integration_engine)
    assert result.status == "pending" and result.expires_at == NOW + APPROVAL_TTL
    assert result.decision.refund_amount_paise == 90000
    with Session(integration_engine) as db:
        row = db.get(Approval, result.approval_id)
        assert row.session_id == sid and row.status == "PENDING" and load_scope(row).idempotency_key == result.idempotency_key
        assert db.scalar(select(func.count()).select_from(Operation).where(Operation.approval_id == row.approval_id)) == 0
        assert db.scalar(select(func.count()).select_from(Refund).where(Refund.order_id == row.order_id)) == 0
        assert db.scalar(select(Shipment.status).where(Shipment.order_id == row.order_id)) == "DELIVERED"


def test_missing_foreign_wrong_key_and_expired_approval(integration_engine):
    sid, result = create_preview(integration_engine)
    with Session(integration_engine) as db:
        foreign = start_session(db)
        assert confirm_refund(db, None, confirm_input(result), now=NOW).code == "SESSION_REQUIRED"
        assert confirm_refund(db, foreign, confirm_input(result), now=NOW).code == "APPROVAL_NOT_FOUND"
        wrong = RefundExecutorInput(approval_id=result.approval_id, idempotency_key="forged")
        assert confirm_refund(db, sid, wrong, now=NOW).code == "KEY_SCOPE_MISMATCH"
        expired = confirm_refund(db, sid, confirm_input(result), now=NOW + APPROVAL_TTL)
        assert expired.code == "APPROVAL_EXPIRED"
    with Session(integration_engine) as db:
        assert db.get(Approval, result.approval_id).status == "EXPIRED"
        assert db.scalar(select(func.count()).select_from(Refund).where(Refund.order_id == "ORD-1001")) == 0


def test_changed_request_and_discard_cancel_pending(integration_engine):
    sid, first = create_preview(integration_engine, "ORD-1001")
    _, second = create_preview(integration_engine, "ORD-1002", session_id=sid)
    assert second.status == "pending"
    with Session(integration_engine) as db:
        assert confirm_refund(db, sid, confirm_input(first), now=NOW).code == "APPROVAL_INACTIVE"
        assert invalidate_pending(db, sid).status == "invalidated"
        assert confirm_refund(db, sid, confirm_input(second), now=NOW).code == "APPROVAL_INACTIVE"
    # Even an ineligible new request invalidates an earlier quote.
    _, third = create_preview(integration_engine, "ORD-1001", session_id=sid)
    _, denied = create_preview(integration_engine, "ORD-REFUNDED", session_id=sid)
    assert denied.status == "rejected" and denied.code == "ALREADY_REFUNDED" and denied.approval_id is None
    with Session(integration_engine) as db:
        assert confirm_refund(db, sid, confirm_input(third), now=NOW).code == "APPROVAL_INACTIVE"


def test_changed_authoritative_facts_reject_old_scope(integration_engine):
    sid, result = create_preview(integration_engine, "ORD-1003", "defective")
    from app.models import Order
    with Session(integration_engine) as db, db.begin():
        db.get(Order, "ORD-1003").verified_defect = False
    try:
        with Session(integration_engine) as db:
            assert confirm_refund(db, sid, confirm_input(result), now=NOW).code == "APPROVAL_STALE"
        with Session(integration_engine) as db:
            assert db.get(Approval, result.approval_id).status == "CANCELLED"
            assert db.scalar(select(func.count()).select_from(Refund).where(Refund.order_id == "ORD-1003")) == 0
    finally:
        with Session(integration_engine) as db, db.begin():
            db.get(Order, "ORD-1003").verified_defect = True
