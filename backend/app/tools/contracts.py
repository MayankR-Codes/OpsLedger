"""Strict tool boundaries shared by the HTTP API and the future agent.

The model may supply only an order identifier and a bounded reason. Money,
account tier, inspection facts and approval scope are server-owned data.
The executor contract is consumed only by the explicit Phase 05 confirmation
boundary, not a general model tool-dispatch endpoint.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.security import NoteSecurityCode


OrderId = Annotated[str, StringConstraints(min_length=5, max_length=40, pattern=r"^ORD-[A-Z0-9]+(?:-[A-Z0-9]+)*$")]
OpaqueId = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
IdempotencyKey = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]
RefundReason = Literal["refund", "return", "defective", "cancel"]
LookupErrorCode = Literal["ORDER_NOT_FOUND", "DATABASE_UNAVAILABLE", "INVALID_ORDER_FACTS"]
DecisionCode = Literal[
    "ELIGIBLE_RETURN", "ELIGIBLE_CANCELLATION", "ORDER_NOT_FOUND", "DATABASE_UNAVAILABLE",
    "INVALID_ORDER_FACTS", "ALREADY_REFUNDED", "OPERATION_REVIEW", "UNPAID", "FRAUD_HOLD",
    "CANCELLED", "DISPATCHED", "OUTSIDE_RETURN_WINDOW", "REASON_STATE_MISMATCH", "POLICY_UNAVAILABLE",
]
WorkflowStep = Literal["CONFIRM_APPROVAL", "CANCEL_SHIPMENT", "ISSUE_REFUND"]


class StrictContract(BaseModel):
    # Never coerce numeric IDs, accept unknown fields, or mutate validated scope.
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class OrderLookupInput(StrictContract):
    order_id: OrderId


class EligibilityInput(OrderLookupInput):
    reason: RefundReason


class RefundExecutorInput(StrictContract):
    # No order_id, amount, reason, or model-invented approval fields are accepted.
    approval_id: OpaqueId
    idempotency_key: IdempotencyKey


class Citation(StrictContract):
    document_id: str
    section_id: str


class OrderFacts(StrictContract):
    """Allowlisted authoritative DB snapshot, never customer notes or tokens."""

    order_id: OrderId
    account_id: str
    product_name: str
    tier: Literal["STANDARD", "ENTERPRISE"]
    region: Literal["STANDARD", "REMOTE"]
    paid_amount_paise: Annotated[int, Field(ge=0)]
    currency: Literal["INR"]
    ordered_on: date
    delivered_on: date | None
    payment_status: Literal["PAID", "UNPAID"]
    delivery_status: Literal["PENDING", "SHIPPED", "DELIVERED", "CANCELLED"]
    verified_defect: bool
    fraud_hold: bool
    shipment_id: str | None
    shipment_status: Literal["PENDING", "DISPATCHED", "DELIVERED", "CANCELLED"] | None
    refund_id: str | None
    has_blocking_operation: bool
    # Closed server-derived indicator only; legacy snapshots decode as unflagged.
    note_security_code: NoteSecurityCode | None = None


class LookupSuccess(StrictContract):
    status: Literal["ok"] = "ok"
    order: OrderFacts


class LookupError(StrictContract):
    status: Literal["error"] = "error"
    code: LookupErrorCode
    message: str


LookupResult = Annotated[LookupSuccess | LookupError, Field(discriminator="status")]


class EligibilityDecision(StrictContract):
    """A read-only quote or denial, not an approval and not a completed refund.

    Negative decisions have no proposed amount/fee, and no executable steps.
    A reason code is stable for UI and evals; text explains the policy outcome.
    """

    order_id: OrderId
    reason: RefundReason
    eligible: bool
    reason_code: DecisionCode
    message: str
    requires_human_review: bool = False
    paid_amount_paise: int | None = None
    refund_amount_paise: int | None = None
    fee_paise: int | None = None
    fee_bps: int | None = None
    currency: Literal["INR"] | None = None
    delivery_age_days: int | None = None
    shipment_id: str | None = None
    shipment_status: Literal["PENDING", "DISPATCHED", "DELIVERED", "CANCELLED"] | None = None
    verified_defect: bool | None = None
    defect_claim_unverified: bool = False
    # Read-only policy eligibility remains independent of security review.
    note_security_code: NoteSecurityCode | None = None
    governing_rule_ids: tuple[str, ...] = ()
    overridden_rule_ids: tuple[str, ...] = ()
    citations: tuple[Citation, ...] = ()
    required_steps: tuple[WorkflowStep, ...] = ()
    policy_version: str | None = None
    as_of: date


class RefundExecutorResult(StrictContract):
    """Durable execution result or typed denial; never expose the operation key."""

    status: Literal["succeeded", "in_progress", "rejected", "compensated", "escalated"]
    code: str
    message: str
    operation_id: str | None = None
    refund_id: str | None = None
    amount_paise: int | None = None
    currency: Literal["INR"] | None = None
