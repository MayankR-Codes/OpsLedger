"""Phase 05 atomic workflow and real PostgreSQL concurrent confirmations."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import MagicMock

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Approval, Operation, OperationEvent, Order, Refund, Shipment, TicketSession
from app.services.refunds import confirm_refund, execute_confirmed_workflow, lock_order_facts, lock_ticket, recorded_result
from app.tools.contracts import RefundExecutorInput
from test_approval import NOW, confirm_input, create_preview, make_approval, make_scope
from test_db import integration_engine


def test_internal_delivered_effect_has_no_shipment_cancellation():
    """Offline unit check of effect construction; transaction tested on PostgreSQL."""
    scope = make_scope()
    approval = make_approval(scope)
    order = Order(order_id=approval.order_id, delivery_status="DELIVERED")
    shipment = Shipment(shipment_id=scope.facts.shipment_id, order_id=order.order_id, status="DELIVERED")
    db = MagicMock(spec=Session)
    result = execute_confirmed_workflow(db, approval, scope, order, shipment, NOW)
    added = [call.args[0] for call in db.add.call_args_list]
    operations = [row for row in added if isinstance(row, Operation)]
    refunds = [row for row in added if isinstance(row, Refund)]
    events = [row for row in added if isinstance(row, OperationEvent)]
    assert result.status == "succeeded" and result.amount_paise == 90000
    assert len(operations) == len(refunds) == 1 and operations[0].status == "SUCCEEDED"
    assert shipment.status == "DELIVERED" and order.delivery_status == "DELIVERED"
    assert [e.event_type for e in events] == ["APPROVAL_CONFIRMED", "REFUND_RECORDED", "OPERATION_SUCCEEDED"]
    assert db.flush.call_count == 2
    db.commit.assert_not_called()  # caller's transaction owns commit


def test_internal_pending_effect_discloses_and_records_cancellation():
    scope = make_scope("ORD-CHAOS-503", "cancel")
    approval = make_approval(scope)
    order = Order(order_id=approval.order_id, delivery_status="PENDING")
    shipment = Shipment(shipment_id=scope.facts.shipment_id, order_id=order.order_id, status="PENDING")
    db = MagicMock(spec=Session)
    result = execute_confirmed_workflow(db, approval, scope, order, shipment, NOW)
    events = [call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], OperationEvent)]
    assert result.amount_paise == 120000 and approval.status == "APPROVED"
    assert shipment.status == order.delivery_status == "CANCELLED" and shipment.cancelled_at == NOW
    assert [e.step_no for e in events] == [1, 2, 3, 4]
    assert events[1].event_type == "SHIPMENT_CANCELLED"


def test_replay_returns_same_record_and_detects_inconsistent_effect():
    scope = make_scope()
    approval = make_approval(scope)
    op = Operation(operation_id=scope.operation_id, approval_id=approval.approval_id, order_id=approval.order_id,
                   idempotency_key=scope.idempotency_key, status="SUCCEEDED")
    refund = Refund(refund_id="REF-1", order_id=approval.order_id, amount_paise=approval.amount_paise,
                    currency="INR", idempotency_key=scope.idempotency_key, operation_id=op.operation_id)
    db = MagicMock(spec=Session)
    db.scalar.return_value = refund
    first = recorded_result(db, op, approval, scope)
    assert first == recorded_result(db, op, approval, scope) and first.refund_id == "REF-1"
    db.add.assert_not_called()
    db.scalar.return_value = None
    assert recorded_result(db, op, approval, scope).status == "escalated"
    op.status = "RUNNING"
    assert recorded_result(db, op, approval, scope).status == "in_progress"
    op.idempotency_key = "wrong-key"
    assert recorded_result(db, op, approval, scope).code == "KEY_SCOPE_MISMATCH"


def test_lock_statements_compile_to_postgresql_for_update():
    """Check locking SQL shape offline; genuine contention is tested separately."""
    from sqlalchemy.dialects import postgresql
    db = MagicMock(spec=Session)
    db.scalar.side_effect = [TicketSession(session_id="sid"), Order(order_id="ORD-1001", account_id="ACC-1001"),
                             None, Shipment(shipment_id="SHP-1001", order_id="ORD-1001")]
    lock_ticket(db, "sid")
    lock_order_facts(db, "ORD-1001")
    compiled = [str(call.args[0].compile(dialect=postgresql.dialect())) for call in db.scalar.call_args_list]
    assert len(compiled) == 4 and all("FOR UPDATE" in sql for sql in compiled)


def test_exact_replay_precedes_stale_scope_and_expiry_offline(monkeypatch):
    db = MagicMock(spec=Session)
    approval = make_approval()
    scope = make_scope()
    ticket = TicketSession(session_id=approval.session_id, current_order_id="ORD-1002", context={})
    approval.status = "APPROVED"
    op = Operation(operation_id=scope.operation_id, approval_id=approval.approval_id, order_id=approval.order_id,
                   idempotency_key=scope.idempotency_key, status="SUCCEEDED")
    refund = Refund(refund_id="REF-1", order_id=approval.order_id, amount_paise=approval.amount_paise,
                    currency="INR", idempotency_key=scope.idempotency_key, operation_id=op.operation_id)
    db.scalar.side_effect = [approval, op, refund]
    monkeypatch.setattr("app.services.refunds.lock_ticket", lambda *_: ticket)
    lock = MagicMock()
    monkeypatch.setattr("app.services.refunds.lock_order_facts", lock)
    result = confirm_refund(db, ticket.session_id, RefundExecutorInput(approval_id=approval.approval_id,
                            idempotency_key=scope.idempotency_key), now=NOW + timedelta(hours=1))
    assert result.status == "succeeded" and result.refund_id == "REF-1"
    lock.assert_not_called()
    db.add.assert_not_called()


def confirm_once(engine, sid, preview, *, now=NOW):
    with Session(engine) as db:
        return confirm_refund(db, sid, confirm_input(preview), now=now)


def count_effects(engine, order_id):
    with Session(engine) as db:
        return tuple(db.scalar(select(func.count()).select_from(model).where(model.order_id == order_id))
                     for model in (Refund, Operation))


def test_valid_confirmation_and_replay_after_expiry(integration_engine):
    sid, preview = create_preview(integration_engine, "ORD-1001")
    assert count_effects(integration_engine, "ORD-1001") == (0, 0)
    first = confirm_once(integration_engine, sid, preview)
    assert first.status == "succeeded" and first.amount_paise == 90000
    replay = confirm_once(integration_engine, sid, preview, now=NOW + timedelta(hours=1))
    assert replay == first and count_effects(integration_engine, "ORD-1001") == (1, 1)
    with Session(integration_engine) as db:
        assert db.get(Approval, preview.approval_id).status == "APPROVED"
        assert db.get(Order, "ORD-1001").delivery_status == "DELIVERED"
        events = db.scalars(select(OperationEvent).where(OperationEvent.operation_id == first.operation_id).order_by(OperationEvent.step_no)).all()
        assert [e.event_type for e in events] == ["APPROVAL_CONFIRMED", "REFUND_RECORDED", "OPERATION_SUCCEEDED"]


def race(engine, participants):
    """Independent sessions and a barrier make requests contend on real row locks."""
    barrier = Barrier(len(participants))
    def click(pair):
        sid, preview = pair
        barrier.wait(timeout=15)
        return confirm_once(engine, sid, preview)
    with ThreadPoolExecutor(max_workers=len(participants)) as pool:
        futures = [pool.submit(click, pair) for pair in participants]
        return [future.result(timeout=30) for future in futures]


def test_same_key_concurrent_double_click(integration_engine):
    sid, preview = create_preview(integration_engine, "ORD-1002")
    results = race(integration_engine, [(sid, preview), (sid, preview)])
    assert all(r.status == "succeeded" for r in results) and results[0] == results[1]
    assert results[0].amount_paise == 100000 and count_effects(integration_engine, "ORD-1002") == (1, 1)


def test_different_key_concurrent_sessions_one_effect(integration_engine):
    a, first = create_preview(integration_engine, "ORD-1003", "defective")
    b, second = create_preview(integration_engine, "ORD-1003", "defective")
    assert first.idempotency_key != second.idempotency_key
    results = race(integration_engine, [(a, first), (b, second)])
    assert sorted(r.status for r in results) == ["rejected", "succeeded"]
    assert any(r.code == "ALREADY_REFUNDED" for r in results)
    assert count_effects(integration_engine, "ORD-1003") == (1, 1)


def test_pending_cancellation_atomic_with_refund(integration_engine):
    sid, preview = create_preview(integration_engine, "ORD-CHAOS-503", "cancel")
    assert preview.status == "pending" and "CANCEL_SHIPMENT" in preview.decision.required_steps
    result = confirm_once(integration_engine, sid, preview)
    assert result.status == "succeeded" and result.amount_paise == 120000
    assert confirm_once(integration_engine, sid, preview) == result
    with Session(integration_engine) as db:
        assert db.get(Order, "ORD-CHAOS-503").delivery_status == "CANCELLED"
        shipment = db.scalar(select(Shipment).where(Shipment.order_id == "ORD-CHAOS-503"))
        assert shipment.status == "CANCELLED" and shipment.cancelled_at is not None
        events = db.scalars(select(OperationEvent).where(OperationEvent.operation_id == result.operation_id).order_by(OperationEvent.step_no)).all()
        assert [e.event_type for e in events] == ["APPROVAL_CONFIRMED", "SHIPMENT_CANCELLED", "REFUND_RECORDED", "OPERATION_SUCCEEDED"]
    assert count_effects(integration_engine, "ORD-CHAOS-503") == (1, 1)


def test_failure_rolls_back_every_mutation(integration_engine, monkeypatch):
    sid, preview = create_preview(integration_engine, "ORD-CHAOS-TIMEOUT", "cancel")
    # Simulate an exception after the workflow has built and flushed all effects.
    from sqlalchemy.exc import OperationalError
    from app.services import refunds as service
    original = service.execute_confirmed_workflow
    def fail_after_flush(*args, **kwargs):
        original(*args, **kwargs)
        raise OperationalError("simulated", {}, Exception("test failure"))
    with monkeypatch.context() as patch:
        patch.setattr(service, "execute_confirmed_workflow", fail_after_flush)
        assert confirm_once(integration_engine, sid, preview).code == "DATABASE_UNAVAILABLE"
    assert count_effects(integration_engine, "ORD-CHAOS-TIMEOUT") == (0, 0)
    with Session(integration_engine) as db:
        assert db.get(Order, "ORD-CHAOS-TIMEOUT").delivery_status == "PENDING"
        assert db.get(Approval, preview.approval_id).status == "PENDING"
        assert db.scalar(select(Shipment.status).where(Shipment.order_id == "ORD-CHAOS-TIMEOUT")) == "PENDING"
    assert confirm_once(integration_engine, sid, preview).status == "succeeded"
    assert count_effects(integration_engine, "ORD-CHAOS-TIMEOUT") == (1, 1)
