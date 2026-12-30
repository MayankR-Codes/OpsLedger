"""Phase 06 scripted adapter and state transitions; separate real DB tests.

Offline harness drives the actual transition function with synthetic ORM
objects and a fake clock; live tests use the isolated PostgreSQL test schema.
"""

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import create_app
from app.models import Operation, OperationEvent, Order, Refund, Shipment
from app.services.approval_contracts import ChaosToggleResult
from app.services.chaos import (BASE_BACKOFF_SECONDS, CALL_TIMEOUT_MS, MAX_ATTEMPTS, Outcome,
                                SimulatedRefundAdapter, Step, advance_locked, operation_status, run_workflow)
from app.services.refunds import confirm_refund, preview_approval, set_chaos_mode, start_session
from app.tools.contracts import EligibilityInput, RefundExecutorResult
from test_approval import NOW, confirm_input, make_approval, make_scope
from test_db import integration_engine


class FakeClock:
    def __init__(self):
        self.now = NOW
        self.waits = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += timedelta(seconds=seconds)


class ScriptedAdapter(SimulatedRefundAdapter):
    """Test-only fault sequences. No public API accepts these outcomes."""

    def __init__(self, outcomes=(), restore=True):
        self.outcomes = list(outcomes)
        self.restore = restore
        self.calls = []

    def call(self, **kwargs):
        self.calls.append(kwargs)
        return self.outcomes.pop(0) if self.outcomes else super().call(**kwargs)

    def can_restore_shipment(self, *, idempotency_key):
        return self.restore


class Harness:
    """In-memory unit harness, not a substitute for actual transaction tests."""

    def __init__(self, order_id="ORD-CHAOS-503", adapter=None):
        reason = "cancel" if "CHAOS" in order_id else "return"
        self.scope = make_scope(order_id, reason).model_copy(update={"chaos_enabled": True})
        self.approval = make_approval(self.scope)
        self.approval.status = "APPROVED"
        self.op = Operation(operation_id=self.scope.operation_id, approval_id=self.approval.approval_id,
                            order_id=order_id, idempotency_key=self.scope.idempotency_key,
                            status="APPROVED", attempt_count=0, chaos_enabled=True, last_step="APPROVAL_CONFIRMED")
        self.order = Order(order_id=order_id, delivery_status=self.scope.facts.delivery_status)
        self.shipment = Shipment(shipment_id=self.scope.facts.shipment_id, order_id=order_id,
                                 status=self.scope.facts.shipment_status)
        self.events = [OperationEvent(operation_id=self.op.operation_id, step_no=1, event_type="APPROVAL_CONFIRMED", details={})]
        self.refund = None
        self.clock = FakeClock()
        self.adapter = adapter or ScriptedAdapter()
        self.db = MagicMock(spec=Session)
        self.db.add.side_effect = self.add

    def add(self, row):
        if isinstance(row, OperationEvent):
            self.events.append(row)
        if isinstance(row, Refund):
            assert self.refund is None, "second refund effect in harness"
            self.refund = row

    def step(self):
        facts = self.scope.facts.model_copy(update={"delivery_status": self.order.delivery_status,
                      "shipment_status": self.shipment.status, "has_blocking_operation": True,
                      "refund_id": self.refund.refund_id if self.refund else None})
        return advance_locked(self.db, self.op, self.approval, self.scope, self.order, self.shipment, facts,
                              self.refund, self.events[-1], self.adapter, self.clock())

    def run(self):
        for _ in range(16):
            step = self.step()
            if step.result is not None:
                return step.result
            if step.wait_seconds:
                self.clock.sleep(step.wait_seconds)
        raise AssertionError("state machine did not terminate")

    @property
    def kinds(self):
        return [e.event_type for e in self.events]


def test_first_503_retries_once_with_same_key():
    h = Harness()
    result = h.run()
    assert result.status == "succeeded" and result.amount_paise == 120000
    assert h.op.attempt_count == 2 and h.clock.waits == [0.25]
    assert h.kinds == ["APPROVAL_CONFIRMED", "SHIPMENT_CANCELLED", "REFUND_ATTEMPT", "TRANSIENT_503", "RETRY_SCHEDULED",
                       "REFUND_ATTEMPT", "REFUND_RECORDED", "OPERATION_SUCCEEDED"]
    assert {c["idempotency_key"] for c in h.adapter.calls} == {h.op.idempotency_key}
    assert all(c["timeout_ms"] == CALL_TIMEOUT_MS for c in h.adapter.calls)


def test_timeout_after_effect_reconciles_without_second_attempt():
    h = Harness("ORD-CHAOS-TIMEOUT")
    h.step()  # cancellation committed as a distinct step in production
    h.step()  # simulated refund committed but response timed out
    assert h.shipment.status == "CANCELLED" and h.refund is not None and h.op.status == "REFUND_RECONCILING"
    ref = h.refund.refund_id
    final = h.run()
    assert final.status == "succeeded" and final.refund_id == ref and h.op.attempt_count == 1
    assert len(h.adapter.calls) == 1 and "REFUND_RESPONSE_TIMEOUT" in h.kinds and "REFUND_RECONCILED" in h.kinds


def test_three_attempt_cap_and_confirmed_no_effect_compensation():
    h = Harness(adapter=ScriptedAdapter([Outcome.TRANSIENT_503] * 5))
    final = h.run()
    assert final.status == "compensated" and h.op.attempt_count == MAX_ATTEMPTS == 3
    assert h.clock.waits == [BASE_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * 2]
    assert h.refund is None and h.order.delivery_status == h.shipment.status == "PENDING"
    assert h.shipment.cancelled_at is None and "RETRY_EXHAUSTED" in h.kinds and "SHIPMENT_RESTORED" in h.kinds


def test_retry_deadline_prevents_early_second_call():
    h = Harness()
    h.step()  # cancel
    first = h.step()
    assert first.wait_seconds == .25 and h.op.attempt_count == 1
    waiting = h.step()  # another caller arrives before deadline
    assert waiting.wait_seconds == .25 and h.op.attempt_count == 1
    h.clock.sleep(waiting.wait_seconds)
    assert h.run().status == "succeeded" and h.op.attempt_count == 2


def test_delivered_order_skips_shipment_step_even_in_chaos_mode():
    h = Harness("ORD-1001")
    result = h.run()
    assert result.amount_paise == 90000 and h.shipment.status == "DELIVERED"
    assert "SHIPMENT_CANCELLED" not in h.kinds and h.op.attempt_count == 1


def test_runner_sleeps_only_after_transaction_exit(monkeypatch):
    active = False
    class Tx:
        def __enter__(self):
            nonlocal active
            active = True
        def __exit__(self, *args):
            nonlocal active
            active = False
    db = MagicMock(spec=Session)
    db.begin.side_effect = Tx
    replies = iter([Step(wait_seconds=.25), Step(RefundExecutorResult(status="succeeded", code="REFUND_SUCCEEDED", message="Recorded"))])
    def step(*args):
        assert active
        return next(replies)
    def fake_sleep(delay):
        assert not active and delay == .25
    monkeypatch.setattr("app.services.chaos._step_transaction", step)
    assert run_workflow(db, "op", sleeper=fake_sleep).status == "succeeded"


def test_chaos_toggle_requires_real_boolean_and_session_cookie(monkeypatch):
    app = create_app()
    app.dependency_overrides[get_db] = lambda: MagicMock(spec=Session)
    toggle = MagicMock(return_value=ChaosToggleResult(status="updated", code="CHAOS_MODE_SET", enabled=True))
    monkeypatch.setattr("app.approval_routes.set_chaos_mode", toggle)
    with TestClient(app) as client:
        assert client.post("/api/approvals/chaos", json={"enabled": "true"}).status_code == 422
        assert client.post("/api/approvals/chaos", json={"enabled": True, "fault": "always_503"}).status_code == 422
        client.cookies.set("opsledger_session", "sid")
        assert client.post("/api/approvals/chaos", json={"enabled": True}).json()["enabled"]
    toggle.assert_called_once()


def prepare_chaos(engine, order_id, enabled=True):
    with Session(engine) as db:
        sid = start_session(db)
        assert set_chaos_mode(db, sid, enabled).status == "updated"
        preview = preview_approval(db, sid, EligibilityInput(order_id=order_id, reason="cancel"), now=NOW)
        assert preview.status == "pending" and preview.chaos_enabled is enabled
        return sid, preview


@pytest.mark.parametrize("order_id,attempts,fault", [("ORD-CHAOS-503", 2, "TRANSIENT_503"), ("ORD-CHAOS-TIMEOUT", 1, "REFUND_RESPONSE_TIMEOUT")])
def test_real_postgres_fixed_faults_and_durable_replay(integration_engine, order_id, attempts, fault):
    sid, preview = prepare_chaos(integration_engine, order_id)
    request = confirm_input(preview)
    with Session(integration_engine) as db:
        first = confirm_refund(db, sid, request, now=NOW)
        assert first.status == "succeeded"
        replay = confirm_refund(db, sid, request, now=NOW + timedelta(hours=1))
        assert replay == first
        trace = operation_status(db, sid, request)
        assert trace.attempt_count == attempts and trace.shipment_status == "CANCELLED" and trace.refund_state == "recorded"
        assert fault in [event.event_type for event in trace.events]
        assert operation_status(db, "foreign-session", request).status == "rejected"
    with Session(integration_engine) as db:
        assert db.scalar(select(func.count()).select_from(Refund).where(Refund.order_id == order_id)) == 1
        assert db.scalar(select(func.count()).select_from(Operation).where(Operation.order_id == order_id)) == 1


def test_session_toggle_invalidates_pending_and_is_scoped(integration_engine):
    with Session(integration_engine) as db:
        sid = start_session(db)
        other = start_session(db)
        preview = preview_approval(db, sid, EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
        assert preview.status == "pending" and not preview.chaos_enabled
        set_chaos_mode(db, sid, True)
        denied = confirm_refund(db, sid, confirm_input(preview), now=NOW)
        assert denied.code == "APPROVAL_INACTIVE"
        replacement = preview_approval(db, sid, EligibilityInput(order_id="ORD-1001", reason="return"), now=NOW)
        independent = preview_approval(db, other, EligibilityInput(order_id="ORD-1002", reason="return"), now=NOW)
        assert replacement.chaos_enabled and not independent.chaos_enabled
