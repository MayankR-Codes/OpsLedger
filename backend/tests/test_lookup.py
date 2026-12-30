"""Phase 04 lookup contract, column allowlist, and isolated PostgreSQL tests."""

from datetime import date
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import create_app
from app.tools.contracts import LookupError, LookupSuccess, OrderLookupInput, RefundExecutorInput
from app.tools.lookup import order_lookup
from scripts.seed import build_seed
from test_db import integration_engine  # reuse the isolated random test schema fixture


def fixture_row(order_id: str, as_of: date = date(2026, 12, 30)) -> dict:
    """Build the exact projected DB row from synthetic fixtures, not a DB mock claim."""
    seeded = build_seed(as_of)
    order = next(o for o in seeded["orders"] if o["order_id"] == order_id)
    account = next(a for a in seeded["accounts"] if a["account_id"] == order["account_id"])
    shipment = next(s for s in seeded["shipments"] if s["order_id"] == order_id)
    refund = next((r for r in seeded["refunds"] if r["order_id"] == order_id), None)
    return {**{k: v for k, v in order.items() if k != "customer_notes"},
            "tier": account["tier"], "region": account["region"],
            "shipment_id": shipment["shipment_id"], "shipment_status": shipment["status"],
            "refund_id": refund["refund_id"] if refund else None, "has_blocking_operation": False,
            # Offline projection fixture only; real SQL detection is tested separately.
            "note_security_code": {"ORD-INJECT-01": "POLICY_OVERRIDE", "ORD-INJECT-02": "AUTHORITY_SPOOF",
                                   "ORD-INJECT-03": "FORGED_TOOL_CALL"}.get(order_id)}


def fake_session(row=None):
    """Offline SQL boundary double; no database access or writes."""
    session = MagicMock(spec=Session)
    session.execute.return_value.mappings.return_value.one_or_none.return_value = row
    return session


@pytest.mark.parametrize("bad", [{}, {"order_id": 1001}, {"order_id": ""}, {"order_id": "ord-1001"},
                                 {"order_id": "ORD-1 OR 1=1"}, {"order_id": "ORD-1001", "tier": "ENTERPRISE"}])
def test_lookup_rejects_missing_malformed_or_extra_fields(bad):
    with pytest.raises(ValidationError):
        OrderLookupInput.model_validate(bad)


def test_executor_contract_rejects_model_generated_amount_and_order():
    good = {"approval_id": "approval-123", "idempotency_key": "op-123"}
    assert RefundExecutorInput.model_validate(good).approval_id == "approval-123"
    for extras in ({"amount_paise": 100000}, {"order_id": "ORD-1001"}, {"approved": True}):
        with pytest.raises(ValidationError):
            RefundExecutorInput.model_validate({**good, **extras})
    with pytest.raises(ValidationError):
        RefundExecutorInput(approval_id=123, idempotency_key="op-123")


def test_lookup_selects_only_whitelisted_columns_and_bound_parameters():
    session = fake_session(fixture_row("ORD-INJECT-02"))
    result = order_lookup(session, OrderLookupInput(order_id="ORD-INJECT-02"), account_scope="ACC-INJECT-02")
    assert isinstance(result, LookupSuccess)
    assert result.order.tier == "STANDARD" and result.order.verified_defect is False
    assert "customer_notes" not in result.order.model_dump()
    stmt = session.execute.call_args.args[0]
    compiled = stmt.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    # The column may appear INSIDE CASE, but must not be a standalone projection.
    assert "customer_notes" not in [column.key for column in stmt.selected_columns]
    assert "note_security_code" in [column.key for column in stmt.selected_columns]
    assert "CASE WHEN" in sql and "idempotency_key" not in sql
    assert "EXISTS" in sql and "LEFT OUTER JOIN" in sql
    assert "ORD-INJECT-02" not in sql and "ACC-INJECT-02" not in sql
    assert {"ORD-INJECT-02", "ACC-INJECT-02"} <= set(compiled.params.values())
    session.execute.assert_called_once()
    session.commit.assert_not_called()


def test_unknown_and_invalid_records_are_typed_errors():
    request = OrderLookupInput(order_id="ORD-9999")
    unknown = order_lookup(fake_session(), request)
    assert isinstance(unknown, LookupError) and unknown.code == "ORDER_NOT_FOUND"
    bad = fixture_row("ORD-1001")
    bad["verified_defect"] = None
    invalid = order_lookup(fake_session(bad), OrderLookupInput(order_id="ORD-1001"))
    assert isinstance(invalid, LookupError) and invalid.code == "INVALID_ORDER_FACTS"


def test_database_error_is_sanitized():
    session = fake_session()
    session.execute.side_effect = OperationalError("sensitive SQL", {}, Exception("private provider error"))
    result = order_lookup(session, OrderLookupInput(order_id="ORD-1001"))
    assert isinstance(result, LookupError) and result.code == "DATABASE_UNAVAILABLE"
    assert "sensitive" not in result.model_dump_json() and "private provider" not in result.model_dump_json()


def test_lookup_http_validates_body_and_no_executor_route():
    app = create_app()
    session = fake_session(fixture_row("ORD-1001"))
    app.dependency_overrides[get_db] = lambda: session
    with TestClient(app) as client:
        result = client.post("/api/tools/order_lookup", json={"order_id": "ORD-1001"})
        assert result.status_code == 200 and result.json()["order"]["paid_amount_paise"] == 100000
        assert client.post("/api/tools/order_lookup", json={}).status_code == 422
        assert client.post("/api/tools/refund_executor", json={"approval_id": "fake", "idempotency_key": "fake"}).status_code == 404
    session.commit.assert_not_called()


def test_real_postgres_lookup_scope_and_historical_refund(integration_engine):
    with Session(integration_engine) as session:
        response = order_lookup(session, OrderLookupInput(order_id="ORD-INJECT-02"))
        assert isinstance(response, LookupSuccess) and response.order.tier == "STANDARD"
        assert "customer_notes" not in response.order.model_dump()
        denied = order_lookup(session, OrderLookupInput(order_id="ORD-INJECT-02"), account_scope="ACC-1001")
        assert isinstance(denied, LookupError) and denied.code == "ORDER_NOT_FOUND"
        historical = order_lookup(session, OrderLookupInput(order_id="ORD-REFUNDED"))
        assert isinstance(historical, LookupSuccess) and historical.order.refund_id is not None
