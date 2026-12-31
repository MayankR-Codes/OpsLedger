"""Audit captures safe projections and remains independent of refund success."""
from fastapi.testclient import TestClient

from app.audit import audit_fields, conversation, safe_text
from app.main import create_app


def test_chat_citations_and_redaction():
    evidence = [{"passage_id": "REFUNDS:R2", "document_id": "REFUNDS", "section_id": "R2", "text": "Policy text"}]
    result = {"status": "answer", "code": "POLICY_ANSWER", "message": "Read policy.",
              "claims": [{"text": "Policy text", "passage_ids": ["REFUNDS:R2"]}], "evidence": evidence}
    messages = conversation("/api/chat", {"message": "Explain refunds password=secret"}, result)
    assert messages[0]["message"] == "Explain refunds password=[redacted]"
    assert messages[1]["evidence"] == evidence
    assert messages[1]["citations"] == [{"document_id": "REFUNDS", "section_id": "R2"}]
    assert "secret" not in safe_text("postgresql://user:secret@localhost/db")


def test_security_code_from_preview():
    result = {"status": "rejected", "code": "NOTE_REFUSED", "message": "Refused",
              "decision": {"note_security_code": "FORGED_TOOL_CALL", "requires_human_review": True}}
    assert audit_fields(result, 200) == ("NOTE_REFUSED", "FORGED_TOOL_CALL")
    assert conversation("/api/approvals/preview", {"order_id": "ORD-INJECT-03", "reason": "return"}, result)[1]["label"] == "Refused"


def test_route_audit_invalid_payload_does_not_copy_credentials():
    captured = []
    app = create_app(audit_writer=lambda *args: captured.append(args))
    with TestClient(app) as client:
        response = client.post("/api/policy/ask", json={"question": "test", "password": "secret"})
        assert response.status_code == 422
    assert len(captured) == 1
    _, method, route, status, duration, body, result = captured[0]
    assert (method, route, status) == ("POST", "/api/policy/ask", 422)
    assert duration >= 0 and body == {} and result == {"code": "INVALID_REQUEST"}


def test_audit_failure_does_not_change_response():
    def unavailable(*args):
        raise RuntimeError("audit down")
    with TestClient(create_app(audit_writer=unavailable)) as client:
        assert client.post("/api/policy/ask", json={}).status_code == 422


def test_history_restores_only_the_session_mode():
    """A reload should reflect server state without sending private ticket context."""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.db import get_db

    db = Mock()
    db.get.return_value = SimpleNamespace(context={"chaos_enabled": True, "pending_approval_id": "private"})
    db.scalars.return_value.all.return_value = []
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        assert client.get("/api/history").status_code == 401
        client.cookies.set("opsledger_session", "synthetic")
        assert client.get("/api/history").json() == {"chaos_enabled": True, "turns": [], "entries": []}
