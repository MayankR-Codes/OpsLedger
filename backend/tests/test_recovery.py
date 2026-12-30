"""Phase 06 recovery, confirmed absence, ambiguity and durable resume."""

from unittest.mock import MagicMock

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Refund
from app.services.chaos import Outcome, Step, operation_status, run_workflow
from app.services.refunds import _confirm_or_claim, confirm_refund
from test_approval import NOW, confirm_input
from test_chaos import FakeClock, Harness, ScriptedAdapter, prepare_chaos
from test_db import integration_engine


def test_confirmed_timeout_before_effect_can_retry_and_compensate():
    h = Harness(adapter=ScriptedAdapter([Outcome.TIMEOUT_NO_EFFECT] * 3))
    result = h.run()
    assert result.status == "compensated" and h.refund is None and h.shipment.status == "PENDING"
    assert h.op.attempt_count == 3 and h.clock.waits == [.25, .5]
    assert h.kinds.count("REFUND_ABSENCE_CONFIRMED") == 3


def test_unknown_outcome_never_retries_or_restores():
    h = Harness(adapter=ScriptedAdapter([Outcome.UNKNOWN]))
    result = h.run()
    assert result.status == "escalated" and h.op.attempt_count == 1
    assert h.shipment.status == "CANCELLED" and h.refund is None
    assert "SHIPMENT_RESTORED" not in h.kinds and "OPERATION_ESCALATED" in h.kinds


def test_failed_compensation_escalates_with_known_no_refund():
    h = Harness(adapter=ScriptedAdapter([Outcome.FAILED_NO_EFFECT], restore=False))
    result = h.run()
    assert result.status == "escalated" and h.shipment.status == "CANCELLED" and h.refund is None
    assert h.events[-1].details == {"reason": "COMPENSATION_FAILED", "refund_state": "not_recorded", "shipment_status": "CANCELLED"}


def test_lost_expected_refund_is_ambiguous_not_cancellation_rollback():
    h = Harness("ORD-CHAOS-TIMEOUT")
    h.step(); h.step()
    h.refund = None  # simulate unavailable/missing expected ledger evidence
    result = h.run()
    assert result.status == "escalated" and h.shipment.status == "CANCELLED"
    assert h.op.attempt_count == 1 and "SHIPMENT_RESTORED" not in h.kinds


def test_inconsistent_persisted_state_escalates_before_effect():
    h = Harness()
    h.op.last_step = "unexpected"
    result = h.run()
    assert result.status == "escalated" and not h.adapter.calls and h.shipment.status == "PENDING"


def test_hard_transition_cap_even_if_adapter_never_finishes(monkeypatch):
    db = MagicMock(spec=Session)
    step = MagicMock(return_value=Step())
    monkeypatch.setattr("app.services.chaos._step_transaction", step)
    result = run_workflow(db, "operation-1", max_transitions=1000)
    assert result.status == "in_progress" and step.call_count == 16


def test_real_postgres_resume_after_cancellation(integration_engine):
    sid, preview = prepare_chaos(integration_engine, "ORD-CHAOS-503")
    request = confirm_input(preview)
    with Session(integration_engine) as db:
        op_id = _confirm_or_claim(db, sid, request, now=NOW)
        assert isinstance(op_id, str)
        paused = run_workflow(db, op_id, max_transitions=1)
        assert paused.status == "in_progress"
        trace = operation_status(db, sid, request)
        assert trace.operation_state == "SHIPMENT_CANCELLED" and trace.refund_state == "not_recorded"
    # New connection simulates process/request restart; existing pair resumes.
    with Session(integration_engine) as db:
        result = confirm_refund(db, sid, request, now=NOW)
        assert result.status == "succeeded" and result.operation_id == op_id
        assert operation_status(db, sid, request).attempt_count == 2


def test_real_postgres_resume_after_committed_timeout(integration_engine):
    sid, preview = prepare_chaos(integration_engine, "ORD-CHAOS-TIMEOUT")
    request = confirm_input(preview)
    with Session(integration_engine) as db:
        op_id = _confirm_or_claim(db, sid, request, now=NOW)
        assert run_workflow(db, op_id, max_transitions=2).status == "in_progress"
        trace = operation_status(db, sid, request)
        assert trace.operation_state == "REFUND_RECONCILING" and trace.refund_state == "recorded"
        ref = trace.refund_id
    with Session(integration_engine) as db:
        result = confirm_refund(db, sid, request, now=NOW)
        assert result.status == "succeeded" and result.refund_id == ref
        assert operation_status(db, sid, request).attempt_count == 1
        assert db.scalar(select(func.count()).select_from(Refund).where(Refund.order_id == "ORD-CHAOS-TIMEOUT")) == 1


def test_real_postgres_confirmed_absence_compensates_and_replay(integration_engine):
    # Another pending seeded order: test fault injection is internal only.
    sid, preview = prepare_chaos(integration_engine, "ORD-1022")
    request = confirm_input(preview)
    clock = FakeClock()
    with Session(integration_engine) as db:
        op_id = _confirm_or_claim(db, sid, request, now=NOW)
        result = run_workflow(db, op_id, adapter=ScriptedAdapter([Outcome.TRANSIENT_503] * 3),
                              clock=clock, sleeper=clock.sleep)
        assert result.status == "compensated" and clock.waits == [.25, .5]
        assert confirm_refund(db, sid, request, now=NOW) == result
        trace = operation_status(db, sid, request)
        assert trace.refund_state == "not_recorded" and trace.shipment_status == "PENDING" and trace.attempt_count == 3


def test_real_postgres_unknown_outcome_blocks_fresh_approval(integration_engine):
    sid, preview = prepare_chaos(integration_engine, "ORD-1030")
    request = confirm_input(preview)
    with Session(integration_engine) as db:
        op_id = _confirm_or_claim(db, sid, request, now=NOW)
        result = run_workflow(db, op_id, adapter=ScriptedAdapter([Outcome.UNKNOWN]))
        assert result.status == "escalated"
        assert confirm_refund(db, sid, request, now=NOW) == result
        trace = operation_status(db, sid, request)
        assert trace.refund_state == "unknown" and trace.shipment_status == "CANCELLED"
        from app.services.refunds import preview_approval, start_session
        from app.tools.contracts import EligibilityInput
        new_sid = start_session(db)
        denied = preview_approval(db, new_sid, EligibilityInput(order_id="ORD-1030", reason="cancel"), now=NOW)
        assert denied.status == "rejected" and denied.code == "OPERATION_REVIEW"

