"""Strict model output and chat API contracts: no arbitrary tool or execution fields."""

from typing import Annotated, Literal

from pydantic import StringConstraints

from app.policies.contracts import PolicyClaim, PolicyEvidence
from app.services.approval_contracts import ApprovalPreview
from app.security import NoteSecurityCode
from app.tools.contracts import OrderId, RefundReason, StrictContract

Intent = Literal["refund", "lookup", "policy", "continue", "clarify", "confirm", "escalate"]
ActiveIntent = Literal["refund", "lookup", "policy"]


class ChatInput(StrictContract):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class IntentProposal(StrictContract):
    """Gemini classifies only; the backend binds IDs and chooses the handler."""
    intent: Intent
    order_id: OrderId | None = None
    reason: RefundReason | None = None


class ConversationState(StrictContract):
    """Small persisted state, not a transcript or executable model instruction."""
    intent: ActiveIntent | None = None
    order_id: OrderId | None = None
    reason: RefundReason | None = None
    unresolved: Literal["order_id", "reason", "request"] | None = None
    decision_code: str | None = None


class ChatResult(StrictContract):
    status: Literal["clarification", "answer", "pending", "escalated"]
    code: str
    message: str
    state: ConversationState = ConversationState()
    preview: ApprovalPreview | None = None
    operation_id: str | None = None
    retrieval_mode: str | None = None
    # Populated only for policy Q&A. Transaction citations remain rule references.
    claims: tuple[PolicyClaim, ...] = ()
    evidence: tuple[PolicyEvidence, ...] = ()
    # Safe category for evaluations/UI, never raw stored instructions.
    note_security_code: NoteSecurityCode | None = None
