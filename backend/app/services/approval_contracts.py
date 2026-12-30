"""Server-issued approval snapshot and browser-facing preview contract.

The browser may request an order/reason or confirm two opaque IDs. The server
owns the quote, session, operation identity, amount, expiry and workflow.
"""

from datetime import datetime
from typing import Literal

from app.tools.contracts import (EligibilityDecision, IdempotencyKey, OpaqueId,
                                 OrderFacts, StrictContract)


class ApprovalScope(StrictContract):
    """Immutable persisted scope (JSONB). Only server code constructs it."""

    operation_id: OpaqueId
    idempotency_key: IdempotencyKey
    facts: OrderFacts
    decision: EligibilityDecision
    # Older Phase 05 scopes decode as normal mode; the toggle is frozen at preview.
    chaos_enabled: bool = False


class ApprovalPreview(StrictContract):
    status: Literal["pending", "rejected"]
    code: str
    message: str
    decision: EligibilityDecision | None = None
    approval_id: OpaqueId | None = None
    operation_id: OpaqueId | None = None
    idempotency_key: IdempotencyKey | None = None
    expires_at: datetime | None = None
    chaos_enabled: bool = False


class SessionReady(StrictContract):
    status: Literal["ready"] = "ready"


class InvalidationResult(StrictContract):
    status: Literal["invalidated", "rejected"]
    code: str


class ChaosToggle(StrictContract):
    enabled: bool


class ChaosToggleResult(StrictContract):
    status: Literal["updated", "rejected"]
    code: str
    enabled: bool | None = None


class PublicOperationEvent(StrictContract):
    step_no: int
    event_type: str
    created_at: datetime
    # Allowlisted server-built details; never return the operation key/cookie.
    details: dict


class OperationStatus(StrictContract):
    status: Literal["ok", "rejected"]
    code: str
    operation_id: OpaqueId | None = None
    operation_state: str | None = None
    chaos_enabled: bool = False
    attempt_count: int = 0
    shipment_status: str | None = None
    refund_state: Literal["recorded", "not_recorded", "unknown"] = "unknown"
    refund_id: str | None = None
    events: tuple[PublicOperationEvent, ...] = ()
