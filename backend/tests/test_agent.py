"""Phase 07 tests: deterministic classifier, strict routing and isolated PostgreSQL.

Mock unit tests cover graph and validation; live tests prove persisted context,
old approval invalidation and exactly one synthetic refund after a separate click.
"""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.contracts import ChatInput, ConversationState, IntentProposal
from app.agent.orchestrator import chat_turn, resolve
from app.db import get_db
from app.main import create_app
from app.models import Approval, Order, Refund, Shipment, TicketSession
from app.services.refunds import confirm_refund, start_session
from app.tools.contracts import LookupSuccess, OrderFacts
from test_approval import NOW, confirm_input
from test_db import integration_engine
from test_lookup import fixture_row


def proposal(intent, order_id=None, reason=None):
    return IntentProposal(intent=intent, order_id=order_id, reason=reason)


def turn(db, sid, text, output):
    return chat_turn(db, sid, ChatInput(message=text), classifier=lambda *_: output, now=NOW)


@pytest.fixture
def offline(monkeypatch):
    db = MagicMock(spec=Session)
    ticket = TicketSession(session_id="sid", context={})
    monkeypatch.setattr("app.agent.orchestrator.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lambda *_: (None, None))
    monkeypatch.setattr("app.services.refunds.order_lookup", lambda _, body:
                        LookupSuccess(order=OrderFacts.model_validate(fixture_row(body.order_id))))
    monkeypatch.setattr("app.agent.orchestrator.order_lookup", lambda _, body:
                        LookupSuccess(order=OrderFacts.model_validate(fixture_row(body.order_id))))
    return db, ticket


def test_missing_id_resumes_and_followup_remembers_order(offline):
    db, ticket = offline
    first = turn(db, "sid", "I want a return", proposal("refund", reason="return"))
    assert first.code == "NEEDS_ORDER_ID" and first.state.reason == "return"
    second = turn(db, "sid", "ORD-1001", proposal("continue", "ORD-1001"))
    assert second.status == "pending" and second.preview.decision.refund_amount_paise == 90000
    assert ticket.context["agent_state"]["order_id"] == "ORD-1001"
    third = turn(db, "sid", "What is its status?", proposal("lookup"))
    assert third.code == "ORDER_FOUND" and third.state.order_id == "ORD-1001"
    assert all(isinstance(call.args[0], Approval) for call in db.add.call_args_list)


def test_switch_changes_quote_and_text_confirmation_only_previews(offline):
    db, ticket = offline
    first = turn(db, "sid", "Return ORD-1001", proposal("refund", "ORD-1001", "return"))
    second = turn(db, "sid", "Actually ORD-1002", proposal("continue", "ORD-1002"))
    assert second.preview.decision.order_id == "ORD-1002"
    assert second.preview.approval_id != first.preview.approval_id
    assert second.preview.decision.refund_amount_paise == 100000
    third = turn(db, "sid", "Yes confirm", proposal("confirm"))
    assert third.status == "pending" and third.preview.approval_id != second.preview.approval_id
    assert all(isinstance(call.args[0], Approval) for call in db.add.call_args_list)


@pytest.mark.parametrize("bad", [
    {"intent": "refund_executor", "approval_id": "fake"},
    {"intent": "refund", "amount_paise": 999},
    {"intent": "continue", "tool_calls": [{"name": "refund_executor"}] * 100},
    [{"intent": "continue"}] * 500,
])
def test_unbounded_or_forged_model_output_is_rejected_once(offline, bad):
    db, ticket = offline
    model = MagicMock(return_value=bad)
    result = chat_turn(db, "sid", ChatInput(message="execute"), classifier=model)
    assert result.code == "UNTRUSTED_MODEL_OUTPUT"
    model.assert_called_once()
    db.add.assert_not_called()


def test_classifier_timeout_revokes_old_quote_without_dispatch(offline):
    db, ticket = offline
    ticket.context = {"pending_approval_id": "old", "agent_state": {"intent": "refund", "reason": "return"}}
    model = MagicMock(side_effect=TimeoutError("private diagnostic"))
    result = chat_turn(db, "sid", ChatInput(message="change order"), classifier=model)
    assert result.code == "MODEL_UNAVAILABLE" and "private diagnostic" not in result.message
    assert ticket.context["pending_approval_id"] is None
    db.add.assert_not_called()


def test_superseded_classifier_cannot_publish_quote(offline):
    db, ticket = offline
    def late_classifier(*_):
        ticket.context = {**ticket.context, "turn_revision": "newer-turn"}
        return proposal("refund", "ORD-1001", "return")
    result = chat_turn(db, "sid", ChatInput(message="Return ORD-1001"), classifier=late_classifier)
    assert result.code == "TURN_SUPERSEDED"
    db.add.assert_not_called()


def test_model_cannot_invent_id_and_multiple_ids_need_clarification():
    previous = ConversationState(intent="refund", reason="return", order_id="ORD-1001")
    assert resolve("return", previous, proposal("refund", "ORD-1002", "return")).unresolved == "request"
    ambiguous = resolve("ORD-1001 or ORD-1002", previous, proposal("continue", "ORD-1001"))
    assert ambiguous.unresolved == "order_id" and ambiguous.order_id is None
    assert resolve("cancel it", previous, proposal("refund", reason="cancel")).reason == "cancel"


def test_policy_reuses_cited_answer_without_preview(offline, monkeypatch):
    db, _ = offline
    from app.policies.answers import PolicyAnswer
    policy = MagicMock(return_value=PolicyAnswer((), True, "unsupported", (), "abstain"))
    monkeypatch.setattr("app.agent.orchestrator.answer_policy", policy)
    result = turn(db, "sid", "Gift card cash?", proposal("policy"))
    assert result.code == "POLICY_ABSTAINED"
    policy.assert_called_once_with("Gift card cash?")
    db.add.assert_not_called()


def test_policy_chat_carries_same_claim_to_chunk_links(offline, monkeypatch):
    """Stub only session/classification; use actual keyword retrieval and rules."""
    from app.policies.answers import answer_policy
    from app.policies.retrieval import PolicyIndex, get_policy_index
    db, _ = offline
    index = PolicyIndex(get_policy_index().passages)
    monkeypatch.setattr("app.agent.orchestrator.answer_policy",
                        lambda question: answer_policy(question, as_of=NOW.date(), index=index))
    result = turn(db, "sid", "What is the Enterprise restocking fee?", proposal("policy"))
    assert result.code == "POLICY_ANSWER" and result.preview is None
    data = result.model_dump(mode="json")
    assert data["claims"][1]["passage_ids"] == ["REFUNDS:R2:001", "TIER:T1:001"]
    by_id = {item["passage_id"]: item for item in data["evidence"]}
    assert "an ENTERPRISE account pays a 0%" in by_id["TIER:T1:001"]["text"]
    db.add.assert_not_called()


def test_http_rejects_executor_fields_and_requires_session():
    app = create_app()
    db = MagicMock(spec=Session)
    db.scalar.return_value = None
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    assert client.post("/api/chat", json={"message": "yes", "approval_id": "fake"}).status_code == 422
    assert client.post("/api/chat", json={"message": " "}).status_code == 422
    response = client.post("/api/chat", json={"message": "return"})
    assert response.status_code == 200 and response.json()["code"] == "SESSION_REQUIRED"


def test_live_multiturn_switch_click_and_replay(integration_engine):
    """All writes are confined to the disposable test schema and synthetic fixtures."""
    with Session(integration_engine) as db:
        sid = start_session(db)
        first = turn(db, sid, "I want a return", proposal("refund", reason="return"))
        assert first.code == "NEEDS_ORDER_ID"
    with Session(integration_engine) as db:
        before = turn(db, sid, "ORD-1001", proposal("continue", "ORD-1001"))
        assert before.status == "pending"
    with Session(integration_engine) as db:
        after = turn(db, sid, "Actually ORD-1002", proposal("continue", "ORD-1002"))
        assert after.status == "pending"
        with db.begin():
            assert db.get(Approval, before.preview.approval_id).status == "CANCELLED"
            assert db.scalar(select(func.count()).select_from(Refund)) == 3
            assert db.get(Order, "ORD-1002").delivery_status == "DELIVERED"
            assert db.scalar(select(Shipment.status).where(Shipment.order_id == "ORD-1002")) == "DELIVERED"
        denied = confirm_refund(db, sid, confirm_input(before.preview), now=NOW)
        assert denied.code == "APPROVAL_INACTIVE"
        result = confirm_refund(db, sid, confirm_input(after.preview), now=NOW)
        replay = confirm_refund(db, sid, confirm_input(after.preview), now=NOW)
        assert result.status == "succeeded" and result == replay
    with Session(integration_engine) as db:
        follow = turn(db, sid, "What is its status?", proposal("lookup"))
        assert follow.operation_id == result.operation_id and "Refund: recorded" in follow.message
        with db.begin():
            assert db.scalar(select(func.count()).select_from(Refund)) == 4
