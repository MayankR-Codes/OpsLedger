"""Transactional approval and synthetic refund execution.

The browser submits only IDs to the confirmation endpoint. A persisted quote
is revalidated under PostgreSQL row locks; the approval, shipment changes,
operation, refund and ordered events commit atomically. No provider/payment
API is called. Phase 06 optionally claims a durable chaos workflow instead of
the normal single-transaction simulation; it resumes after claim commit.
"""

from datetime import datetime, timedelta, timezone
import json
from secrets import compare_digest, token_urlsafe
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Account, Approval, Operation, OperationEvent, Order, Refund, Shipment, TicketSession
from app.security import REFUSAL
from app.services.approval_contracts import ApprovalPreview, ApprovalScope, ChaosToggleResult, InvalidationResult
from app.tools.contracts import (EligibilityDecision, EligibilityInput, LookupError, OrderFacts, OrderLookupInput,
                                 RefundExecutorInput, RefundExecutorResult)
from app.tools.eligibility import evaluate_eligibility
from app.tools.lookup import order_lookup


APPROVAL_TTL = timedelta(minutes=10)


class LookupUnavailable(RuntimeError):
    """Force rollback rather than committing any preview/confirmation work on DB failure."""


def utc_now() -> datetime:
    """Server clock; only tests/internal code can inject a different clock."""
    return datetime.now(timezone.utc)


def start_session(db: Session, existing_id: str | None = None) -> str:
    """An unguessable server-issued browser capability, never accepted as a tool arg."""
    with db.begin():
        existing = lock_ticket(db, existing_id)
        if existing is not None:
            return existing.session_id
        session_id = token_urlsafe(32)
        db.add(TicketSession(session_id=session_id, context={}))
    return session_id


def lock_ticket(db: Session, session_id: str | None) -> TicketSession | None:
    if not session_id:
        return None
    return db.scalar(select(TicketSession).where(TicketSession.session_id == session_id).with_for_update())


def invalidate_locked(db: Session, ticket: TicketSession) -> None:
    """All pending quotes for this already-locked session become unusable."""
    db.execute(update(Approval).where(Approval.session_id == ticket.session_id, Approval.status == "PENDING")
               .values(status="CANCELLED"))
    # A new manual request, chat turn, discard or mode change supersedes
    # any in-flight model result. Never hold this lock across a model call.
    ticket.context = {**(ticket.context or {}), "pending_approval_id": None,
                      "agent_state": None, "turn_revision": uuid4().hex}
    ticket.current_order_id = None


def invalidate_pending(db: Session, session_id: str | None) -> InvalidationResult:
    try:
        with db.begin():
            ticket = lock_ticket(db, session_id)
            if ticket is None:
                return InvalidationResult(status="rejected", code="SESSION_REQUIRED")
            invalidate_locked(db, ticket)
            return InvalidationResult(status="invalidated", code="PENDING_APPROVAL_CANCELLED")
    except SQLAlchemyError:
        return InvalidationResult(status="rejected", code="DATABASE_UNAVAILABLE")


def set_chaos_mode(db: Session, session_id: str | None, enabled: bool) -> ChaosToggleResult:
    """Change session-scoped simulation settings, invalidating an old quote on change."""
    try:
        with db.begin():
            ticket = lock_ticket(db, session_id)
            if ticket is None:
                return ChaosToggleResult(status="rejected", code="SESSION_REQUIRED")
            if (ticket.context or {}).get("chaos_enabled", False) != enabled:
                invalidate_locked(db, ticket)
                ticket.context = {**(ticket.context or {}), "chaos_enabled": enabled}
            return ChaosToggleResult(status="updated", code="CHAOS_MODE_SET", enabled=enabled)
    except SQLAlchemyError:
        return ChaosToggleResult(status="rejected", code="DATABASE_UNAVAILABLE")


def lock_order_facts(db: Session, order_id: str) -> tuple[Order | None, Shipment | None]:
    """Lock in a stable order: order -> authoritative account -> shipment.

    The order lock serializes competing confirmations across browser sessions.
    Account and shipment locks prevent a tier/state change during revalidation.
    Refund uniqueness is the final independent database invariant.
    """
    order = db.scalar(select(Order).where(Order.order_id == order_id).with_for_update())
    if order is None:
        return None, None
    db.scalar(select(Account).where(Account.account_id == order.account_id).with_for_update())
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order_id).with_for_update())
    return order, shipment


def load_scope(approval: Approval) -> ApprovalScope | None:
    """Strict JSON decoding plus cross-check duplicated relational fields.

    Legacy approvals without durable scope are never executable. JSON parsing
    restores dates and tuple fields; only a server-produced eligible quote can
    match the relational amount, fee, order, reason and policy version.
    """
    try:
        scope = ApprovalScope.model_validate_json(json.dumps(approval.scope))
    except (ValidationError, TypeError, ValueError):
        return None
    quote = scope.decision
    if (not quote.eligible or quote.refund_amount_paise is None or quote.refund_amount_paise <= 0
            or quote.fee_paise is None or quote.fee_paise < 0
            or quote.order_id != approval.order_id or scope.facts.order_id != approval.order_id
            or quote.reason != approval.reason or quote.refund_amount_paise != approval.amount_paise
            or quote.fee_paise != approval.fee_paise or quote.policy_version != approval.policy_version):
        return None
    return scope


def same_quote(scope: ApprovalScope, facts: OrderFacts, decision: EligibilityDecision) -> bool:
    """Compare exact authoritative snapshot and derived quote, not only price."""
    return decision.eligible and scope.facts == facts and scope.decision == decision


def preview_approval(db: Session, session_id: str | None, request: EligibilityInput, *,
                     now: datetime | None = None, expected_revision: str | None = None,
                     agent_state: dict | None = None) -> ApprovalPreview:
    """Persist approval metadata only; never create an operation or refund here."""
    try:
        with db.begin():
            ticket = lock_ticket(db, session_id)
            if ticket is None:
                return ApprovalPreview(status="rejected", code="SESSION_REQUIRED", message="Start a browser session first.")
            if expected_revision is not None and ticket.context.get("turn_revision") != expected_revision:
                return ApprovalPreview(status="rejected", code="TURN_SUPERSEDED",
                                       message="A newer request superseded this turn.")
            # Any new request, even an ineligible one, invalidates the old scope.
            invalidate_locked(db, ticket)
            if agent_state is not None:
                ticket.context = {**ticket.context, "agent_state": agent_state}
            lock_order_facts(db, request.order_id)
            looked_up = order_lookup(db, OrderLookupInput(order_id=request.order_id))
            if isinstance(looked_up, LookupError):
                if looked_up.code == "DATABASE_UNAVAILABLE":
                    raise LookupUnavailable()
                if agent_state is not None:
                    ticket.context = {**ticket.context, "agent_state": {
                        **agent_state, "decision_code": looked_up.code,
                        "unresolved": "order_id" if looked_up.code == "ORDER_NOT_FOUND" else None}}
                return ApprovalPreview(status="rejected", code=looked_up.code, message=looked_up.message)
            # Take the clock after potentially waiting for database locks.
            clock = now or utc_now()
            decision = evaluate_eligibility(looked_up.order, request.reason, as_of=clock.date())
            ticket.current_order_id = request.order_id
            if agent_state is not None:
                ticket.context = {**ticket.context, "agent_state": {
                    **agent_state, "decision_code": decision.reason_code}}
            # A flagged note never becomes permission or an executable quote.
            # The read-only calculation remains visible for human review.
            if decision.note_security_code is not None:
                if agent_state is not None:
                    ticket.context = {**ticket.context, "agent_state": {
                        **agent_state, "decision_code": "STORED_INJECTION_REFUSED"}}
                return ApprovalPreview(status="rejected", code="STORED_INJECTION_REFUSED",
                                       message=decision.message, decision=decision)
            if not decision.eligible:
                return ApprovalPreview(status="rejected", code=decision.reason_code, message=decision.message, decision=decision)
            approval_id = uuid4().hex
            expires_at = clock + APPROVAL_TTL
            scope = ApprovalScope(operation_id=uuid4().hex, idempotency_key=token_urlsafe(32),
                                  facts=looked_up.order, decision=decision,
                                  chaos_enabled=(ticket.context or {}).get("chaos_enabled") is True)
            db.add(Approval(approval_id=approval_id, session_id=ticket.session_id, order_id=request.order_id,
                            amount_paise=decision.refund_amount_paise, fee_paise=decision.fee_paise,
                            reason=request.reason, policy_version=decision.policy_version, status="PENDING",
                            expires_at=expires_at, scope=scope.model_dump(mode="json")))
            ticket.context = {**(ticket.context or {}), "pending_approval_id": approval_id}
            # No durable operation row is inserted until explicit confirmation.
            return ApprovalPreview(status="pending", code="APPROVAL_PENDING", message="Review the quote and confirm explicitly.",
                                   decision=decision, approval_id=approval_id, operation_id=scope.operation_id,
                                   idempotency_key=scope.idempotency_key, expires_at=expires_at,
                                   chaos_enabled=scope.chaos_enabled)
    except SQLAlchemyError as exc:
        # SQLSTATE is a PostgreSQL error classification, not raw SQL or credentials.
        # An older Phase 04 database can serve orders and sessions successfully
        # but reject an Approval INSERT because the new scope column is absent.
        state = getattr(getattr(exc, "orig", None), "sqlstate", None)
        if state == "42703":
            return ApprovalPreview(status="rejected", code="DATABASE_SCHEMA_OUTDATED",
                                   message="Database column missing. Run python -m scripts.migrate_phase5, then review again. No refund was executed.")
        if state == "42P01":
            return ApprovalPreview(status="rejected", code="DATABASE_SCHEMA_MISSING",
                                   message="A required table is missing. Check the configured database and initialization. No refund was executed.")
        if state == "42501":
            return ApprovalPreview(status="rejected", code="DATABASE_PERMISSION_DENIED",
                                   message="PostgreSQL denied access to approval records. Check database permissions. No refund was executed.")
        if isinstance(exc, IntegrityError):
            return ApprovalPreview(status="rejected", code="APPROVAL_WRITE_CONFLICT",
                                   message="Approval could not be stored because of a database constraint. No refund was executed.")
        return ApprovalPreview(status="rejected", code="DATABASE_UNAVAILABLE",
                               message="Approval could not be saved. No refund was executed.")
    except LookupUnavailable:
        return ApprovalPreview(status="rejected", code="DATABASE_UNAVAILABLE",
                               message="Approval could not be saved. No refund was executed.")


def reject(code: str, message: str) -> RefundExecutorResult:
    return RefundExecutorResult(status="rejected", code=code, message=message)


def recorded_result(db: Session, operation: Operation, approval: Approval, scope: ApprovalScope) -> RefundExecutorResult:
    """Replay the existing durable result, including after approval expiry."""
    if (operation.operation_id != scope.operation_id or operation.approval_id != approval.approval_id
            or operation.order_id != approval.order_id or operation.idempotency_key != scope.idempotency_key):
        return reject("KEY_SCOPE_MISMATCH", "The existing operation does not match the approved scope.")
    if operation.status == "SUCCEEDED":
        refund = db.scalar(select(Refund).where(Refund.operation_id == operation.operation_id))
        if (refund is None or refund.order_id != approval.order_id or refund.idempotency_key != operation.idempotency_key
                or refund.amount_paise != approval.amount_paise or refund.currency != scope.decision.currency):
            return RefundExecutorResult(status="escalated", code="REFUND_RECONCILIATION_REQUIRED",
                                        message="Recorded operation and refund disagree; human review required.", operation_id=operation.operation_id)
        return RefundExecutorResult(status="succeeded", code="REFUND_SUCCEEDED", message="Simulated refund recorded successfully.",
                                    operation_id=operation.operation_id, refund_id=refund.refund_id,
                                    amount_paise=refund.amount_paise, currency=refund.currency)
    if operation.status in ("ESCALATED", "COMPENSATED"):
        if operation.status == "ESCALATED":
            return RefundExecutorResult(status="escalated", code="RECONCILIATION_REQUIRED",
                                        message="Outcome or workflow state requires human review; no new refund or restoration attempted.",
                                        operation_id=operation.operation_id)
        return RefundExecutorResult(status="compensated", code="COMPENSATED",
                                    message="No refund was recorded; prior simulated shipment cancellation was restored if applicable.",
                                    operation_id=operation.operation_id)
    return RefundExecutorResult(status="in_progress", code="OPERATION_IN_PROGRESS",
                                message="Existing operation is awaiting completion or reconciliation.", operation_id=operation.operation_id)


def append_event(db: Session, operation: Operation, step_no: int, event_type: str, **details) -> None:
    """Sanitized durable trace; never include cookies, keys or customer notes."""
    db.add(OperationEvent(operation_id=operation.operation_id, step_no=step_no, event_type=event_type, details=details))
    operation.last_step = event_type


def execute_confirmed_workflow(db: Session, approval: Approval, scope: ApprovalScope,
                               order: Order, shipment: Shipment, clock: datetime) -> RefundExecutorResult:
    """Internal simulated effect, called only after locked scope revalidation.

    Every write shares the outer transaction. Any exception rolls back shipment
    cancellation, approval status, refund, operation and events together.
    """
    operation = Operation(operation_id=scope.operation_id, approval_id=approval.approval_id,
                          order_id=order.order_id, idempotency_key=scope.idempotency_key,
                          status="RUNNING", attempt_count=1, chaos_enabled=False)
    approval.status = "APPROVED"
    db.add(operation)
    db.flush()  # establish operation FK and unique operation identity before dependent rows
    step = 1
    append_event(db, operation, step, "APPROVAL_CONFIRMED", order_id=order.order_id, amount_paise=approval.amount_paise)
    if "CANCEL_SHIPMENT" in scope.decision.required_steps:
        # Defensive final invariant even though the quote and locks were checked.
        if order.delivery_status != "PENDING" or shipment.status != "PENDING":
            raise LookupUnavailable()
        shipment.status, shipment.cancelled_at = "CANCELLED", clock
        order.delivery_status = "CANCELLED"
        operation.status = "SHIPMENT_CANCELLED"
        step += 1
        append_event(db, operation, step, "SHIPMENT_CANCELLED", shipment_id=shipment.shipment_id)
    refund = Refund(refund_id=uuid4().hex, order_id=order.order_id, amount_paise=approval.amount_paise,
                    currency=scope.decision.currency, idempotency_key=scope.idempotency_key, operation_id=operation.operation_id)
    db.add(refund)
    db.flush()  # database UNIQUE(order_id) and UNIQUE(idempotency_key) reject duplicate effects
    step += 1
    append_event(db, operation, step, "REFUND_RECORDED", refund_id=refund.refund_id, amount_paise=refund.amount_paise)
    operation.status = "SUCCEEDED"
    append_event(db, operation, step + 1, "OPERATION_SUCCEEDED")
    return RefundExecutorResult(status="succeeded", code="REFUND_SUCCEEDED", message="Simulated refund recorded successfully.",
                                operation_id=operation.operation_id, refund_id=refund.refund_id,
                                amount_paise=refund.amount_paise, currency=refund.currency)


def _confirm_or_claim(db: Session, session_id: str | None, request: RefundExecutorInput, *,
                     now: datetime | None = None) -> RefundExecutorResult | str:
    """Only the explicit confirmation route calls this transaction boundary.

    Lock order is ticket -> approval -> order -> account -> shipment. Same
    session clicks serialize on the ticket; distinct sessions serialize on the
    order. Replay is checked before expiry, current scope, or fresh eligibility.
    """
    try:
        with db.begin():
            ticket = lock_ticket(db, session_id)
            if ticket is None:
                return reject("SESSION_REQUIRED", "Start a browser session first.")
            approval = db.scalar(select(Approval).where(Approval.approval_id == request.approval_id,
                                                        Approval.session_id == ticket.session_id).with_for_update())
            if approval is None:
                return reject("APPROVAL_NOT_FOUND", "Approval does not exist in this session.")
            scope = load_scope(approval)
            if scope is None:
                return reject("INVALID_SCOPE", "Approval is missing its original server-owned scope.")
            if not compare_digest(scope.idempotency_key, request.idempotency_key):
                return reject("KEY_SCOPE_MISMATCH", "Confirmation key does not match this approval.")
            existing = db.scalar(select(Operation).where(Operation.approval_id == approval.approval_id).with_for_update())
            if existing is not None:
                replay = recorded_result(db, existing, approval, scope)
                if replay.status == "in_progress" and existing.chaos_enabled and scope.chaos_enabled:
                    # Resume only the matching already-approved operation, after this transaction exits.
                    return existing.operation_id
                return replay
            if (approval.status != "PENDING" or ticket.current_order_id != approval.order_id
                    or (ticket.context or {}).get("pending_approval_id") != approval.approval_id):
                return reject("APPROVAL_INACTIVE", "This approval is no longer the active pending request.")
            order, shipment = lock_order_facts(db, approval.order_id)
            clock = now or utc_now()
            if approval.expires_at <= clock:
                approval.status = "EXPIRED"
                return reject("APPROVAL_EXPIRED", "Approval expired; request a fresh quote.")
            looked_up = order_lookup(db, OrderLookupInput(order_id=approval.order_id))
            if isinstance(looked_up, LookupError):
                if looked_up.code == "DATABASE_UNAVAILABLE":
                    raise LookupUnavailable()
                approval.status = "CANCELLED"
                return reject("APPROVAL_STALE", "Authoritative order facts could not be verified; request a fresh quote.")
            # Recheck under the same order lock: pre-Phase-08 quotes cannot authorize flagged notes.
            if looked_up.order.note_security_code is not None:
                approval.status = "CANCELLED"
                ticket.context = {**ticket.context, "pending_approval_id": None}
                return reject("STORED_INJECTION_REFUSED", REFUSAL + " [FRAUD §F1; APPROVAL §A2]")
            current = evaluate_eligibility(looked_up.order, scope.decision.reason, as_of=clock.date())
            if not same_quote(scope, looked_up.order, current) or order is None or shipment is None:
                approval.status = "CANCELLED"
                # A competing confirmation can succeed while this request waits for the order lock.
                code = "ALREADY_REFUNDED" if current.reason_code == "ALREADY_REFUNDED" else "APPROVAL_STALE"
                return reject(code, "Order facts or eligibility changed; no refund was issued by this confirmation.")
            ticket.context = {**(ticket.context or {}), "pending_approval_id": None,
                              "last_operation_id": scope.operation_id}
            if scope.chaos_enabled:
                # Claim only. Later cancellation/refund/reconciliation commits separately.
                approval.status = "APPROVED"
                operation = Operation(operation_id=scope.operation_id, approval_id=approval.approval_id,
                                      order_id=approval.order_id, idempotency_key=scope.idempotency_key,
                                      status="APPROVED", attempt_count=0, chaos_enabled=True)
                db.add(operation)
                db.flush()
                append_event(db, operation, 1, "APPROVAL_CONFIRMED", order_id=approval.order_id,
                             amount_paise=approval.amount_paise)
                return operation.operation_id
            return execute_confirmed_workflow(db, approval, scope, order, shipment, clock)
    except IntegrityError:
        # Transaction rolled back; do not silently issue a new key or another refund.
        return reject("CONFLICT_RETRY", "Concurrent ledger conflict; check existing state with the same confirmation key.")
    except (SQLAlchemyError, LookupUnavailable):
        # A lost commit response can be ambiguous. Repeating the SAME key replays
        # a committed result or safely retries a rolled-back transaction.
        return RefundExecutorResult(status="escalated", code="DATABASE_UNAVAILABLE",
                                    message="Outcome could not be verified. Retry only with the same confirmation key or seek review.")


def confirm_refund(db: Session, session_id: str | None, request: RefundExecutorInput, *,
                   now: datetime | None = None) -> RefundExecutorResult:
    """Explicit confirmation; drive a claimed chaos operation outside claim transaction."""
    result = _confirm_or_claim(db, session_id, request, now=now)
    if isinstance(result, str):
        from app.services.chaos import run_workflow
        return run_workflow(db, result)
    return result
