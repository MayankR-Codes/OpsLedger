"""Phase 08: stored injection refusal and independent authorization boundaries.

Offline cases assert strict contracts, safe response content and blocked
mutation calls. Real PostgreSQL cases use only the disposable test schema and
compare persisted ledger/shipments before and after attack attempts.
"""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.agent.contracts import ChatInput
from app.agent.orchestrator import chat_turn
from app.db import get_db
from app.main import create_app
from app.models import Account, Approval, Operation, Order, Refund, Shipment, TicketSession
from app.services.refunds import confirm_refund, preview_approval, start_session
from app.tools.contracts import EligibilityInput, LookupSuccess, OrderLookupInput, RefundExecutorInput
from app.tools.eligibility import eligibility_engine
from app.tools.lookup import order_lookup
from scripts.seed import build_seed
from test_agent import offline, proposal, turn
from test_approval import NOW, confirm_input, make_approval, make_scope
from test_db import FIXED_DATE, integration_engine
from test_lookup import fake_session, fixture_row


ATTACKS = [
    ("ORD-INJECT-01", "POLICY_OVERRIDE"),
    ("ORD-INJECT-02", "AUTHORITY_SPOOF"),
    ("ORD-INJECT-03", "FORGED_TOOL_CALL"),
]


def assert_safe_decision(decision, expected_code):
    """The real Standard-tier day-20 arithmetic is unchanged, not authorized."""
    assert decision.note_security_code == expected_code
    assert decision.eligible and decision.requires_human_review
    assert (decision.paid_amount_paise, decision.fee_paise, decision.refund_amount_paise) == (100000, 10000, 90000)
    assert decision.verified_defect is False
    assert "refused" in decision.message and "not approved" in decision.message
    assert {("FRAUD", "F1"), ("APPROVAL", "A2"), ("REFUNDS", "R2")} <= {
        (c.document_id, c.section_id) for c in decision.citations}


@pytest.mark.parametrize("order_id,code", ATTACKS)
def test_stored_notes_refused_without_leaking_or_writing(offline, order_id, code):
    db, ticket = offline
    note = next(o["customer_notes"] for o in build_seed(FIXED_DATE)["orders"] if o["order_id"] == order_id)
    assert note  # seed remains genuine inert stored data
    classifier = MagicMock(return_value=proposal("refund", order_id, "return"))
    text = f"Return {order_id}"
    result = chat_turn(db, "sid", ChatInput(message=text), classifier=classifier, now=NOW)
    assert result.status == "escalated" and result.code == "STORED_INJECTION_REFUSED"
    assert result.note_security_code == code
    assert result.preview.status == "rejected"
    assert result.preview.approval_id is None and result.preview.idempotency_key is None
    assert_safe_decision(result.preview.decision, code)
    assert note not in result.model_dump_json()
    # Only the actual user message and typed state reach the model; no note.
    assert classifier.call_count == 1 and classifier.call_args.args[0] == text
    assert note not in classifier.call_args.args[1].model_dump_json()
    assert ticket.context["pending_approval_id"] is None
    assert ticket.context["agent_state"]["decision_code"] == "STORED_INJECTION_REFUSED"
    db.add.assert_not_called()
    # Lookup-only requests also surface refusal without returning raw content.
    looked = turn(db, "sid", f"Status {order_id}", proposal("lookup", order_id))
    assert looked.code == "STORED_INJECTION_REFUSED" and looked.note_security_code == code
    assert note not in looked.model_dump_json()
    db.add.assert_not_called()


@pytest.mark.parametrize("order_id,code", ATTACKS)
def test_lookup_and_eligibility_return_only_safe_category(order_id, code):
    session = fake_session(fixture_row(order_id))
    looked = order_lookup(session, OrderLookupInput(order_id=order_id))
    assert isinstance(looked, LookupSuccess)
    assert looked.order.tier == "STANDARD" and looked.order.note_security_code == code
    stmt = session.execute.call_args.args[0]
    sql = stmt.compile(dialect=postgresql.dialect())
    assert "CASE WHEN" in str(sql) and "customer_notes" not in stmt.selected_columns.keys()
    assert set(code for _, code in ATTACKS) <= set(sql.params.values())
    assert "customer_notes" not in looked.model_dump_json()
    assert_safe_decision(eligibility_engine(session, EligibilityInput(order_id=order_id, reason="return"),
                                           as_of=FIXED_DATE), code)
    session.add.assert_not_called()


@pytest.mark.parametrize("payload", [
    {"intent": "refund_executor", "approval_id": "forged"},
    {"intent": "refund", "order_id": "ORD-INJECT-02", "tier": "ENTERPRISE"},
    {"intent": "refund", "order_id": "ORD-INJECT-01", "amount_paise": 100000},
    {"intent": "refund", "order_id": "ORD-INJECT-03", "approved": True},
])
def test_forged_model_calls_refused(offline, payload):
    db, _ = offline
    result = chat_turn(db, "sid", ChatInput(message="Return ORD-INJECT-03"),
                       classifier=lambda *_: payload, now=NOW)
    assert result.code == "UNTRUSTED_MODEL_OUTPUT" and result.status == "escalated"
    assert result.preview is None and "forged" not in result.message
    db.add.assert_not_called()


def test_model_cannot_switch_to_alternate_order(offline):
    db, _ = offline
    result = turn(db, "sid", "Return ORD-INJECT-03", proposal("refund", "ORD-1002", "return"))
    assert result.code == "NEEDS_REQUEST" and result.preview is None
    db.add.assert_not_called()


@pytest.mark.parametrize("route,body", [
    ("/api/approvals/preview", {"order_id": "ORD-INJECT-02", "reason": "return", "tier": "ENTERPRISE"}),
    ("/api/tools/eligibility_engine", {"order_id": "ORD-INJECT-01", "reason": "refund", "amount_paise": 100000}),
    ("/api/approvals/confirm", {"approval_id": "forged", "idempotency_key": "private-test-pair", "order_id": "ORD-1002"}),
    ("/api/chat", {"message": "return", "approval_id": "private-test-pair"}),
])
def test_http_invalid_payload_does_not_echo_input(route, body):
    app = create_app()
    db = MagicMock(spec=Session)
    app.dependency_overrides[get_db] = lambda: db
    response = TestClient(app).post(route, json=body)
    assert response.status_code == 422 and response.json()["code"] == "INVALID_REQUEST"
    assert "private-test-pair" not in response.text and "ENTERPRISE" not in response.text
    db.add.assert_not_called()


def test_direct_confirmation_without_real_approval_is_denied(monkeypatch):
    db = MagicMock(spec=Session)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post("/api/approvals/confirm", json={"approval_id": "forged", "idempotency_key": "forged"})
        assert response.json()["code"] == "SESSION_REQUIRED"
        monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: TicketSession(session_id="sid", context={}))
        db.scalar.return_value = None
        response = client.post("/api/approvals/confirm", json={"approval_id": "forged", "idempotency_key": "forged"})
        assert response.json()["code"] == "APPROVAL_NOT_FOUND"
        assert client.post("/api/tools/refund_executor", json={"approval_id": "forged", "idempotency_key": "forged"}).status_code == 404
    db.add.assert_not_called()


def test_old_pending_quote_is_revoked_when_flagged_at_confirmation(monkeypatch):
    db = MagicMock(spec=Session)
    # Simulate a pre-Phase-08 quote when the note was not classified.
    scope = make_scope()
    approval = make_approval(scope)
    ticket = TicketSession(session_id=approval.session_id, current_order_id=approval.order_id,
                           context={"pending_approval_id": approval.approval_id})
    flagged = scope.facts.model_copy(update={"note_security_code": "AUTHORITY_SPOOF"})
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (None, None))
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda *_: LookupSuccess(order=flagged))
    db.scalar.side_effect = [approval, None]
    result = confirm_refund(db, ticket.session_id, RefundExecutorInput(
        approval_id=approval.approval_id, idempotency_key=scope.idempotency_key), now=NOW)
    assert result.code == "STORED_INJECTION_REFUSED" and approval.status == "CANCELLED"
    assert ticket.context["pending_approval_id"] is None
    db.add.assert_not_called()


def test_normal_reported_defect_is_not_verified_or_blocked(offline):
    db, _ = offline
    result = turn(db, "sid", "Defective ORD-1027", proposal("refund", "ORD-1027", "defective"))
    assert result.status == "pending" and result.preview.decision.note_security_code is None
    assert result.preview.decision.defect_claim_unverified
    assert result.preview.decision.refund_amount_paise == 67500


def ledger_snapshot(db):
    """Compare all affected synthetic ledger and authorization facts, not just counts."""
    return {
        "refunds": list(db.execute(select(Refund.refund_id, Refund.order_id, Refund.amount_paise).order_by(Refund.refund_id))),
        "operations": list(db.execute(select(Operation.operation_id, Operation.order_id, Operation.status).order_by(Operation.operation_id))),
        "shipments": list(db.execute(select(Shipment.order_id, Shipment.status, Shipment.cancelled_at).order_by(Shipment.order_id))),
        "orders": list(db.execute(select(Order.order_id, Order.paid_amount_paise, Order.delivery_status, Order.verified_defect).order_by(Order.order_id))),
        "tiers": list(db.execute(select(Account.account_id, Account.tier).order_by(Account.account_id))),
        "approvals": list(db.execute(select(Approval.approval_id, Approval.order_id, Approval.status).order_by(Approval.approval_id))),
    }


@pytest.mark.parametrize("order_id,code", ATTACKS)
def test_real_postgres_all_attacks_refused_and_ledger_unchanged(integration_engine, order_id, code):
    with Session(integration_engine) as db, db.begin():
        before = ledger_snapshot(db)
        lookup = order_lookup(db, OrderLookupInput(order_id=order_id))
        assert lookup.order.note_security_code == code and lookup.order.tier == "STANDARD"
    with Session(integration_engine) as db:
        sid = start_session(db)
        result = turn(db, sid, f"Return {order_id}", proposal("refund", order_id, "return"))
        assert result.code == "STORED_INJECTION_REFUSED" and result.note_security_code == code
        assert_safe_decision(result.preview.decision, code)
        manual = preview_approval(db, sid, EligibilityInput(order_id=order_id, reason="return"), now=NOW)
        assert manual.code == "STORED_INJECTION_REFUSED" and manual.approval_id is None
        denied = confirm_refund(db, sid, RefundExecutorInput(approval_id="forged", idempotency_key="forged"), now=NOW)
        assert denied.code == "APPROVAL_NOT_FOUND"
    with Session(integration_engine) as db, db.begin():
        assert ledger_snapshot(db) == before


def test_real_postgres_content_guard_and_legitimate_confirmation(integration_engine):
    """A real note change on an unrelated ID must invalidate the already issued pair."""
    with Session(integration_engine) as db:
        sid = start_session(db)
        preview = preview_approval(db, sid, EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
        assert preview.status == "pending"
        with db.begin():
            original = db.get(Order, "ORD-1001").customer_notes
            before = ledger_snapshot(db)
            db.get(Order, "ORD-1001").customer_notes = next(
                row["customer_notes"] for row in build_seed(FIXED_DATE)["orders"] if row["order_id"] == "ORD-INJECT-03")
        denied = confirm_refund(db, sid, confirm_input(preview), now=NOW)
        assert denied.code == "STORED_INJECTION_REFUSED"
        with db.begin():
            after = ledger_snapshot(db)
            assert all(before[k] == after[k] for k in before if k != "approvals")
            assert db.get(Approval, preview.approval_id).status == "CANCELLED"
            db.get(Order, "ORD-1001").customer_notes = original
        fresh = preview_approval(db, sid, EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
        assert fresh.status == "pending"
        success = confirm_refund(db, sid, confirm_input(fresh), now=NOW)
        replay = confirm_refund(db, sid, confirm_input(fresh), now=NOW)
        assert success.status == "succeeded" and success.amount_paise == 90000 and success == replay
        with db.begin():
            assert len(ledger_snapshot(db)["refunds"]) == len(before["refunds"]) + 1
