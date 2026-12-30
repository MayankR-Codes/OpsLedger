"""Durable simulated service failures, retries and reconciliation (Phase 06).

All effects are synthetic PostgreSQL rows. Each step commits separately; the
runner never sleeps inside a transaction. The existing operation row is the
serialization point; step events record the attempt and next safe action.
No real payment API, network calls, or model-controlled fault settings.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from time import sleep
from typing import Callable
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Approval, Operation, OperationEvent, Order, Refund, Shipment
from app.services.approval_contracts import ApprovalScope, OperationStatus, PublicOperationEvent
from app.services.refunds import (LookupUnavailable, append_event, load_scope, lock_order_facts,
                                  recorded_result, utc_now)
from app.tools.contracts import LookupError, LookupSuccess, OrderFacts, OrderLookupInput, RefundExecutorInput, RefundExecutorResult
from app.tools.lookup import order_lookup


MAX_ATTEMPTS = 3
CALL_TIMEOUT_MS = 1000
BASE_BACKOFF_SECONDS = 0.25
MAX_TRANSITIONS = 16  # bounded even if a future adapter returns surprising results
TERMINAL = {"SUCCEEDED", "COMPENSATED", "ESCALATED"}


class Outcome(str, Enum):
    OK = "OK"
    TRANSIENT_503 = "TRANSIENT_503"
    TIMEOUT_AFTER_COMMIT = "TIMEOUT_AFTER_COMMIT"
    TIMEOUT_NO_EFFECT = "TIMEOUT_NO_EFFECT"
    FAILED_NO_EFFECT = "FAILED_NO_EFFECT"
    UNKNOWN = "UNKNOWN"


class SimulatedRefundAdapter:
    """Deterministic adapter, not an actual external HTTP request.

    A timeout models a response exceeding the explicit deadline. The caller
    persists the synthetic effect for TIMEOUT_AFTER_COMMIT before attempting
    reconciliation. Tests can inject other outcomes; no public fault-name input.
    """

    def call(self, *, order_id: str, attempt: int, idempotency_key: str, timeout_ms: int) -> Outcome:
        if not idempotency_key or timeout_ms <= 0:
            return Outcome.UNKNOWN
        if attempt == 1 and order_id == "ORD-CHAOS-503":
            return Outcome.TRANSIENT_503
        if attempt == 1 and order_id == "ORD-CHAOS-TIMEOUT":
            return Outcome.TIMEOUT_AFTER_COMMIT
        return Outcome.OK

    def can_restore_shipment(self, *, idempotency_key: str) -> bool:
        """Test-only subclasses can simulate a compensation refusal."""
        return bool(idempotency_key)


@dataclass(frozen=True)
class Step:
    result: RefundExecutorResult | None = None
    wait_seconds: float = 0.0


def result_for(op: Operation, status: str, code: str, message: str, refund: Refund | None = None) -> RefundExecutorResult:
    """Only recorded refunds carry an amount and a refund reference."""
    return RefundExecutorResult(status=status, code=code, message=message, operation_id=op.operation_id,
                                refund_id=refund.refund_id if refund else None,
                                amount_paise=refund.amount_paise if refund else None,
                                currency=refund.currency if refund else None)


def exact_refund(refund: Refund, op: Operation, approval: Approval, scope: ApprovalScope) -> bool:
    return (refund.order_id == op.order_id and refund.operation_id == op.operation_id
            and refund.idempotency_key == op.idempotency_key
            and refund.amount_paise == approval.amount_paise and refund.currency == scope.decision.currency)


def snapshot_matches(scope: ApprovalScope, facts: OrderFacts, *, cancelled: bool) -> bool:
    """Our own blocking operation is expected; all other facts must still match."""
    expected = scope.facts
    if cancelled:
        expected = expected.model_copy(update={"delivery_status": "CANCELLED", "shipment_status": "CANCELLED"})
    return expected == facts.model_copy(update={"has_blocking_operation": False})


def advance_locked(db: Session, op: Operation, approval: Approval, scope: ApprovalScope,
                   order: Order, shipment: Shipment, facts: OrderFacts, refund: Refund | None,
                   latest: OperationEvent | None, adapter: SimulatedRefundAdapter, clock: datetime) -> Step:
    """One transaction-local transition. Caller owns the operation/order locks.

    The only blind effect is never a refund: check the ledger first, validate
    original scope and known workflow state, then make a single simulated call.
    Every effect and its event commit together. Unknown outcomes never restore
    a shipment or issue a fresh refund.
    """
    step_no = latest.step_no if latest else 0

    def emit(event: str, **details) -> None:
        nonlocal step_no
        step_no += 1
        append_event(db, op, step_no, event, **details)

    def escalate(reason: str, refund_state: str = "unknown") -> Step:
        op.status = "ESCALATED"
        emit("OPERATION_ESCALATED", reason=reason, refund_state=refund_state, shipment_status=shipment.status)
        return Step(result_for(op, "escalated", "RECONCILIATION_REQUIRED",
                               "Outcome or workflow state requires human review; no new refund or restoration attempted."))

    def succeeded(record: Refund, *, reconciled: bool) -> Step:
        if reconciled:
            emit("REFUND_RECONCILED", refund_id=record.refund_id, amount_paise=record.amount_paise)
        op.status = "SUCCEEDED"
        emit("OPERATION_SUCCEEDED")
        return Step(result_for(op, "succeeded", "REFUND_SUCCEEDED", "Simulated refund recorded successfully.", record))

    def schedule_retry() -> Step:
        if op.attempt_count >= MAX_ATTEMPTS:
            op.status = "REFUND_RECONCILING"
            emit("RETRY_EXHAUSTED", attempt=op.attempt_count, refund_state="not_recorded")
            return Step()
        delay = BASE_BACKOFF_SECONDS * (2 ** (op.attempt_count - 1))
        retry_at = clock + timedelta(seconds=delay)
        op.status = "REFUND_RECONCILING"
        emit("RETRY_SCHEDULED", attempt=op.attempt_count, delay_ms=int(delay * 1000),
             retry_not_before=retry_at.isoformat(), refund_state="not_recorded")
        return Step(wait_seconds=delay)

    cancellation = "CANCEL_SHIPMENT" in scope.decision.required_steps
    cancelled = cancellation and order.delivery_status == shipment.status == "CANCELLED"
    # Reconcile the durable ledger before any further effect, even on restart.
    if refund is not None:
        if exact_refund(refund, op, approval, scope) and (not cancellation or cancelled):
            return succeeded(refund, reconciled=True)
        return escalate("REFUND_SCOPE_OR_SHIPMENT_MISMATCH", "recorded")
    if latest is None or op.last_step != latest.event_type:
        return escalate("MISSING_OR_INCONSISTENT_WORKFLOW_EVENT")
    last = latest.event_type
    if op.status == "APPROVED" and last == "APPROVAL_CONFIRMED":
        if not snapshot_matches(scope, facts, cancelled=False):
            return escalate("ORDER_CHANGED_AFTER_CLAIM", "not_recorded")
        if cancellation:
            if (order.delivery_status != "PENDING" or shipment.status != "PENDING" or shipment.cancelled_at is not None):
                return escalate("SHIPMENT_NOT_SAFELY_CANCELLABLE", "not_recorded")
            shipment.status, shipment.cancelled_at = "CANCELLED", clock
            order.delivery_status = "CANCELLED"
            op.status = "SHIPMENT_CANCELLED"
            emit("SHIPMENT_CANCELLED", shipment_id=shipment.shipment_id)
        else:
            op.status = "RUNNING"
            emit("REFUND_READY")
        return Step()

    # Subsequent states require the exact disclosed shipment effect, not just a status label.
    if (cancellation and (not cancelled or shipment.cancelled_at is None)) or not snapshot_matches(scope, facts, cancelled=cancellation):
        return escalate("AUTHORITATIVE_FACTS_CHANGED")
    if op.status == "REFUND_RECONCILING" and last in ("REFUND_RESPONSE_TIMEOUT", "REFUND_OUTCOME_UNKNOWN"):
        # Absence from the local ledger is not enough when the simulated service
        # specifically reported an ambiguous effect. Do not compensate or retry.
        return escalate("REFUND_OUTCOME_UNVERIFIED")
    if op.status == "REFUND_RECONCILING" and last == "REFUND_TIMEOUT_NO_EFFECT":
        # This special test adapter provides explicit no-effect evidence.
        emit("REFUND_ABSENCE_CONFIRMED", refund_state="not_recorded")
        return schedule_retry()
    if last in ("RETRY_EXHAUSTED", "REFUND_FAILED_NO_EFFECT") and op.status == "REFUND_RECONCILING":
        # Explicit outcome plus locked ledger absence makes restoration safe.
        if cancellation:
            if not adapter.can_restore_shipment(idempotency_key=op.idempotency_key):
                return escalate("COMPENSATION_FAILED", "not_recorded")
            shipment.status, shipment.cancelled_at = "PENDING", None
            order.delivery_status = "PENDING"
            emit("SHIPMENT_RESTORED", shipment_id=shipment.shipment_id, refund_state="not_recorded")
        else:
            emit("NO_REFUND_EFFECT_CONFIRMED", refund_state="not_recorded")
        op.status = "COMPENSATED"
        emit("OPERATION_COMPENSATED")
        return Step(result_for(op, "compensated", "COMPENSATED", "No refund was recorded; prior simulated shipment cancellation was restored if applicable."))

    ready = ((op.status == "SHIPMENT_CANCELLED" and last == "SHIPMENT_CANCELLED")
             or (op.status == "RUNNING" and last == "REFUND_READY")
             or (op.status == "REFUND_RECONCILING" and last == "RETRY_SCHEDULED"))
    if not ready or op.attempt_count >= MAX_ATTEMPTS:
        return escalate("UNRECOGNIZED_OR_EXHAUSTED_STATE")
    if last == "RETRY_SCHEDULED":
        try:
            remaining = (datetime.fromisoformat(latest.details["retry_not_before"]) - clock).total_seconds()
        except (KeyError, ValueError, TypeError):
            return escalate("INVALID_RETRY_DEADLINE")
        if remaining > 0:
            return Step(wait_seconds=remaining)

    op.attempt_count += 1
    op.status = "RUNNING"
    emit("REFUND_ATTEMPT", attempt=op.attempt_count, timeout_ms=CALL_TIMEOUT_MS)
    outcome = adapter.call(order_id=op.order_id, attempt=op.attempt_count,
                           idempotency_key=op.idempotency_key, timeout_ms=CALL_TIMEOUT_MS)
    if outcome == Outcome.TRANSIENT_503:
        emit("TRANSIENT_503", attempt=op.attempt_count, http_status=503, refund_state="not_recorded")
        return schedule_retry()
    if outcome == Outcome.TIMEOUT_NO_EFFECT:
        op.status = "REFUND_RECONCILING"
        emit("REFUND_TIMEOUT_NO_EFFECT", attempt=op.attempt_count, timeout_ms=CALL_TIMEOUT_MS, refund_state="not_recorded")
        return Step()
    if outcome == Outcome.FAILED_NO_EFFECT:
        op.status = "REFUND_RECONCILING"
        emit("REFUND_FAILED_NO_EFFECT", attempt=op.attempt_count, refund_state="not_recorded")
        return Step()
    if outcome not in (Outcome.OK, Outcome.TIMEOUT_AFTER_COMMIT):
        op.status = "REFUND_RECONCILING"
        emit("REFUND_OUTCOME_UNKNOWN", attempt=op.attempt_count, refund_state="unknown")
        return Step()
    record = Refund(refund_id=uuid4().hex, order_id=op.order_id, amount_paise=approval.amount_paise,
                    currency=scope.decision.currency, idempotency_key=op.idempotency_key, operation_id=op.operation_id)
    db.add(record)
    db.flush()  # UNIQUE(order_id/key/operation_id) remains the durable last line of defense
    if outcome == Outcome.TIMEOUT_AFTER_COMMIT:
        op.status = "REFUND_RECONCILING"
        # The simulation commits the refund and loss-of-response event together.
        # On the next transaction, reconciliation reads the recorded refund by key.
        emit("REFUND_RESPONSE_TIMEOUT", attempt=op.attempt_count, timeout_ms=CALL_TIMEOUT_MS, refund_state="unknown")
        return Step()
    emit("REFUND_RECORDED", refund_id=record.refund_id, amount_paise=record.amount_paise)
    return succeeded(record, reconciled=False)


def _step_transaction(db: Session, operation_id: str, adapter: SimulatedRefundAdapter, clock: Callable[[], datetime]) -> Step:
    op = db.scalar(select(Operation).where(Operation.operation_id == operation_id).with_for_update())
    if op is None:
        return Step(RefundExecutorResult(status="rejected", code="OPERATION_NOT_FOUND", message="Operation not found."))
    approval = db.get(Approval, op.approval_id)
    scope = load_scope(approval) if approval is not None else None
    if (scope is None or approval.status != "APPROVED" or not op.chaos_enabled or not scope.chaos_enabled
            or op.operation_id != scope.operation_id or op.idempotency_key != scope.idempotency_key
            or op.order_id != approval.order_id):
        if op.status not in TERMINAL:
            latest = db.scalar(select(OperationEvent).where(OperationEvent.operation_id == op.operation_id)
                               .order_by(OperationEvent.step_no.desc()).limit(1))
            op.status = "ESCALATED"
            append_event(db, op, (latest.step_no if latest else 0) + 1, "OPERATION_ESCALATED",
                         reason="INVALID_SCOPE", refund_state="unknown")
        return Step(result_for(op, "escalated", "INVALID_SCOPE", "Operation scope does not match; human review required."))
    if op.status in TERMINAL:
        return Step(recorded_result(db, op, approval, scope))
    order, shipment = lock_order_facts(db, op.order_id)
    looked = order_lookup(db, OrderLookupInput(order_id=op.order_id))
    if isinstance(looked, LookupError) and looked.code == "DATABASE_UNAVAILABLE":
        raise LookupUnavailable()
    latest = db.scalar(select(OperationEvent).where(OperationEvent.operation_id == op.operation_id)
                       .order_by(OperationEvent.step_no.desc()).limit(1))
    if order is None or shipment is None or not isinstance(looked, LookupSuccess):
        op.status = "ESCALATED"
        append_event(db, op, (latest.step_no if latest else 0) + 1, "OPERATION_ESCALATED", reason="ORDER_FACTS_UNAVAILABLE", refund_state="unknown")
        return Step(result_for(op, "escalated", "RECONCILIATION_REQUIRED", "Order facts unavailable; human review required."))
    refund = db.scalar(select(Refund).where(Refund.order_id == op.order_id))
    return advance_locked(db, op, approval, scope, order, shipment, looked.order, refund, latest, adapter, clock())


def run_workflow(db: Session, operation_id: str, *, adapter: SimulatedRefundAdapter | None = None,
                 sleeper: Callable[[float], None] = sleep, clock: Callable[[], datetime] = utc_now,
                 max_transitions: int = MAX_TRANSITIONS) -> RefundExecutorResult:
    """Drive committed steps with a hard cap; retry waits happen AFTER commit.

    On restart, the same authenticated confirmation resumes from persisted
    status/events. Concurrent resumes lock the same operation and re-read it.
    A bounded in-progress result is safe; no new operation/key is minted.
    """
    selected = adapter or SimulatedRefundAdapter()
    try:
        for _ in range(min(max_transitions, MAX_TRANSITIONS)):
            with db.begin():
                step = _step_transaction(db, operation_id, selected, clock)
            if step.result is not None:
                return step.result
            if step.wait_seconds > 0:
                # A corrupted deadline or clock rollback must not cause an unbounded sleep.
                if step.wait_seconds > 1.0:
                    break
                sleeper(step.wait_seconds)
    except (SQLAlchemyError, LookupUnavailable):
        return RefundExecutorResult(status="escalated", code="DATABASE_UNAVAILABLE",
                                    message="Workflow outcome could not be verified; retry the exact confirmation or seek review.", operation_id=operation_id)
    return RefundExecutorResult(status="in_progress", code="OPERATION_IN_PROGRESS",
                                message="Workflow paused at a durable step. Retry the same confirmation to resume.", operation_id=operation_id)


PUBLIC_DETAILS = {"order_id", "shipment_id", "refund_id", "amount_paise", "attempt", "timeout_ms", "http_status",
                  "delay_ms", "retry_not_before", "reason", "refund_state", "shipment_status"}


def operation_status(db: Session, session_id: str | None, request: RefundExecutorInput) -> OperationStatus:
    """Read-only, session-bound durable trace. No execution or retry from a status query."""
    try:
        with db.begin():
            approval = db.scalar(select(Approval).where(Approval.approval_id == request.approval_id,
                                                        Approval.session_id == session_id)) if session_id else None
            scope = load_scope(approval) if approval is not None else None
            if scope is None or scope.idempotency_key != request.idempotency_key:
                return OperationStatus(status="rejected", code="APPROVAL_NOT_FOUND")
            op = db.scalar(select(Operation).where(Operation.approval_id == approval.approval_id).with_for_update())
            if op is None:
                return OperationStatus(status="rejected", code="OPERATION_NOT_STARTED")
            if op.operation_id != scope.operation_id or op.idempotency_key != scope.idempotency_key or op.order_id != approval.order_id:
                return OperationStatus(status="rejected", code="INVALID_SCOPE")
            shipment = db.scalar(select(Shipment).where(Shipment.order_id == op.order_id))
            refund = db.scalar(select(Refund).where(Refund.order_id == op.order_id))
            events = db.scalars(select(OperationEvent).where(OperationEvent.operation_id == op.operation_id)
                                .order_by(OperationEvent.step_no)).all()
            trace = tuple(PublicOperationEvent(step_no=e.step_no, event_type=e.event_type, created_at=e.created_at,
                                               details={k: v for k, v in (e.details or {}).items() if k in PUBLIC_DETAILS}) for e in events)
            if refund is not None and exact_refund(refund, op, approval, scope):
                refund_state = "recorded"
            elif refund is not None or op.status in ("REFUND_RECONCILING", "ESCALATED", "SUCCEEDED"):
                refund_state = "unknown"
                if refund is None and events and (events[-1].details or {}).get("refund_state") == "not_recorded":
                    refund_state = "not_recorded"
            else:
                refund_state = "not_recorded"
            return OperationStatus(status="ok", code="OPERATION_STATUS", operation_id=op.operation_id,
                                   operation_state=op.status, chaos_enabled=op.chaos_enabled, attempt_count=op.attempt_count,
                                   shipment_status=shipment.status if shipment else None, refund_state=refund_state,
                                   refund_id=refund.refund_id if refund_state == "recorded" else None, events=trace)
    except SQLAlchemyError:
        return OperationStatus(status="rejected", code="DATABASE_UNAVAILABLE")
