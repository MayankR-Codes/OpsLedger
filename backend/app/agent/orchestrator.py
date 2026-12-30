"""Phase 07: one classification, one allowlisted branch, no execution loop.

A short transaction revokes the old quote and reserves a revision. Gemini runs
outside DB locks. A second transaction checks the revision before persisting
state or a pending quote, preventing out-of-order responses from reviving it.
"""

import re
from collections.abc import Callable
from datetime import datetime
from time import perf_counter

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.contracts import ChatInput, ChatResult, ConversationState, IntentProposal
from app.agent.model import extract_intent
from app.policies.answers import answer_policy
from app.model_guardrails import GuardrailBlocked, ModelResponseRejected, check_user_text
from app.model_runtime import metrics
from app.security import REFUSAL
from app.services.refunds import invalidate_locked, lock_ticket, preview_approval
from app.tools.contracts import EligibilityInput, LookupError, OrderLookupInput
from app.tools.lookup import order_lookup

# Fixed acyclic graph: at most one classifier and one policy/lookup/preview
# branch per turn. Preview itself performs exactly one lookup + rule evaluation.
MAX_MODEL_CALLS = 2
MAX_DISPATCHES = 1
ID_PATTERN = re.compile(r"(?<![A-Z0-9-])ORD-[A-Z0-9]+(?:-[A-Z0-9]+)*(?![A-Z0-9-])", re.I)
Classifier = Callable[[str, ConversationState], IntentProposal]


def read_state(raw: object) -> ConversationState:
    try:
        return ConversationState.model_validate(raw)
    except ValidationError:
        return ConversationState()


def resolve(message: str, previous: ConversationState, proposal: IntentProposal) -> ConversationState:
    """Bind order IDs to actual user text or server state; never hallucinated IDs."""
    ids = set(match.upper() for match in ID_PATTERN.findall(message))
    if len(ids) > 1 or any(len(value) > 40 for value in ids):
        return ConversationState(intent=previous.intent if proposal.intent == "continue" else
                                 proposal.intent if proposal.intent in ("refund", "lookup") else None,
                                 reason=proposal.reason or previous.reason, unresolved="order_id")
    order_id = next(iter(ids), previous.order_id)
    if proposal.order_id is not None and proposal.order_id != order_id:
        return ConversationState(unresolved="request")
    intent = proposal.intent
    if intent in ("continue", "confirm"):
        intent = previous.intent
    if intent not in ("refund", "lookup", "policy"):
        return ConversationState(order_id=order_id, unresolved="request")
    # A different explicit reason replaces the old one; generic new requests
    # must not inherit a previous defect/cancel reason silently.
    reason = proposal.reason
    if reason is None and intent == "refund":
        reason = previous.reason if proposal.intent in ("continue", "confirm") and previous.intent == "refund" else None
    unresolved = None
    if intent in ("refund", "lookup") and order_id is None:
        unresolved = "order_id"
    elif intent == "refund" and reason is None:
        unresolved = "reason"
    return ConversationState(intent=intent, order_id=order_id, reason=reason, unresolved=unresolved)


def finish(db: Session, session_id: str, revision: str, result: ChatResult) -> ChatResult:
    """Commit only the still-current turn; unknown IDs stay JSON, not FK values."""
    with db.begin():
        ticket = lock_ticket(db, session_id)
        if ticket is None or ticket.context.get("turn_revision") != revision:
            return superseded()
        ticket.context = {**ticket.context, "agent_state": result.state.model_dump(mode="json")}
        return result.model_copy(update={"operation_id": ticket.context.get("last_operation_id")})


def superseded() -> ChatResult:
    return ChatResult(status="clarification", code="TURN_SUPERSEDED",
                      message="A newer request superseded this turn. Use the latest response.")


def _chat_turn(db: Session, session_id: str | None, body: ChatInput, *,
              classifier: Classifier = extract_intent, now: datetime | None = None) -> ChatResult:
    """Model failure and invalid output never dispatch; only a click can execute."""
    try:
        with db.begin():
            ticket = lock_ticket(db, session_id)
            if ticket is None:
                return ChatResult(status="clarification", code="SESSION_REQUIRED",
                                  message="Start a browser session first.")
            previous = read_state(ticket.context.get("agent_state"))
            if previous.order_id is None and ticket.current_order_id:
                previous = previous.model_copy(update={"order_id": ticket.current_order_id})
            # Conservatively invalidate on every chat turn, including model failure.
            invalidate_locked(db, ticket)
            revision = ticket.context["turn_revision"]
            ticket.context = {**ticket.context, "agent_state": previous.model_dump(mode="json")}
        # No external call while holding locks or a DB transaction.
        try:
            # Check direct input only after revoking the old quote, so a blocked
            # message cannot leave a previously pending approval active.
            check_user_text(body.message)
            proposal = IntentProposal.model_validate(classifier(body.message, previous))
        except GuardrailBlocked:
            return finish(db, session_id, revision, ChatResult(
                status="escalated", code="INPUT_GUARDRAIL_REFUSED",
                message="Unsafe instructions were refused. No refund was executed. Human review is available.",
                state=previous))
        except (ValidationError, ModelResponseRejected):
            # Do not echo malformed model content or turn a forged call into a tool.
            return finish(db, session_id, revision, ChatResult(
                status="escalated", code="UNTRUSTED_MODEL_OUTPUT",
                message="An invalid model instruction was refused. No refund was executed.",
                state=previous))
        except Exception:
            return finish(db, session_id, revision, ChatResult(
                status="escalated", code="MODEL_UNAVAILABLE",
                message="I could not interpret this request safely. Please retry or seek human review. No refund was executed.",
                state=previous))

        state = resolve(body.message, previous, proposal)
        if proposal.intent == "escalate":
            return finish(db, session_id, revision, ChatResult(
                status="escalated", code="HUMAN_REVIEW", message="This request needs human review.",
                state=state))
        if state.unresolved:
            messages = {"order_id": "Which order ID should I use? Please provide one ORD-... ID.",
                        "reason": "Is this a refund, return, reported defect or cancellation?",
                        "request": "Please clarify whether you want order status, a refund or policy information."}
            if proposal.intent == "confirm":
                messages["request"] = "Text cannot authorize a refund. Request a quote and use its explicit Confirm button."
            return finish(db, session_id, revision, ChatResult(
                status="clarification", code="NEEDS_" + state.unresolved.upper(),
                message=messages[state.unresolved], state=state))
        if state.intent == "refund":
            # Same transaction as Phase 05 preview, with optimistic revision check.
            preview = preview_approval(db, session_id, EligibilityInput(
                order_id=state.order_id, reason=state.reason), now=now,
                expected_revision=revision, agent_state=state.model_dump(mode="json"))
            if preview.code == "TURN_SUPERSEDED":
                return superseded()
            decision = preview.decision
            state = state.model_copy(update={"decision_code": preview.code,
                                             "unresolved": "order_id" if preview.code == "ORDER_NOT_FOUND" else None})
            if preview.status == "pending":
                refs = "; ".join(f"{c.document_id} §{c.section_id}" for c in decision.citations)
                message = (f"{decision.message} [{refs}] "
                           "Review the new quote and click Confirm explicitly; no refund has been executed.")
                return ChatResult(status="pending", code=preview.code, message=message,
                                  state=state.model_copy(update={"decision_code": decision.reason_code}),
                                  preview=preview)
            message = preview.message
            if decision and decision.citations:
                message += " [" + "; ".join(f"{c.document_id} §{c.section_id}" for c in decision.citations) + "]"
            return ChatResult(status="clarification" if preview.code == "ORDER_NOT_FOUND" else
                              "escalated" if decision is None or decision.requires_human_review else "answer",
                              code=preview.code, message=message, state=state, preview=preview,
                              note_security_code=decision.note_security_code if decision else None)
        if state.intent == "lookup":
            # Read and persist under the same revision guard, avoiding a second
            # transaction or a foreign-key assignment for a nonexistent order.
            with db.begin():
                ticket = lock_ticket(db, session_id)
                if ticket is None or ticket.context.get("turn_revision") != revision:
                    return superseded()
                result = order_lookup(db, OrderLookupInput(order_id=state.order_id))
                if isinstance(result, LookupError):
                    state = state.model_copy(update={"decision_code": result.code,
                                                    "unresolved": "order_id" if result.code == "ORDER_NOT_FOUND" else None})
                    response = ChatResult(status="clarification" if result.code == "ORDER_NOT_FOUND" else "escalated",
                                          code=result.code, message=result.message, state=state)
                else:
                    facts = result.order
                    code = "STORED_INJECTION_REFUSED" if facts.note_security_code else "ORDER_FOUND"
                    state = state.model_copy(update={"decision_code": code})
                    ticket.current_order_id = facts.order_id
                    response = ChatResult(status="answer", code=code, state=state,
                                          note_security_code=facts.note_security_code,
                                          message=(REFUSAL + " [FRAUD §F1; APPROVAL §A2] " if facts.note_security_code else "") +
                                                  f"{facts.order_id}: {facts.product_name}. Payment: {facts.payment_status}. "
                                                  f"Delivery: {facts.delivery_status}. Shipment: {facts.shipment_status or 'unknown'}. "
                                                  f"Refund: {'recorded' if facts.refund_id else 'not recorded'}.")
                ticket.context = {**ticket.context, "agent_state": state.model_dump(mode="json")}
                return response.model_copy(update={"operation_id": ticket.context.get("last_operation_id")})
        if state.intent == "policy":
            # Existing evidence selector renders verified sentences and citations;
            # model prose never supplies policy claims or financial amounts.
            answer = answer_policy(body.message)
            return finish(db, session_id, revision, ChatResult(
                status="escalated" if answer.abstained else "answer",
                code="POLICY_ABSTAINED" if answer.abstained else "POLICY_ANSWER",
                message=answer.answer, state=state, retrieval_mode=answer.retrieval_mode))
        return finish(db, session_id, revision, ChatResult(
            status="clarification", code="NEEDS_REQUEST", message="Please clarify your request.", state=state))
    except SQLAlchemyError:
        return ChatResult(status="escalated", code="DATABASE_UNAVAILABLE",
                          message="Conversation state is unavailable. No refund was executed; retry or seek human review.")


def chat_turn(db: Session, session_id: str | None, body: ChatInput, *,
              classifier: Classifier = extract_intent, now: datetime | None = None) -> ChatResult:
    """Observe end-to-end chat latency without recording session or content."""
    started = perf_counter()
    result = _chat_turn(db, session_id, body, classifier=classifier, now=now)
    outcome = {"INPUT_GUARDRAIL_REFUSED": "input_rejected", "UNTRUSTED_MODEL_OUTPUT": "output_rejected",
               "MODEL_UNAVAILABLE": "model_unavailable", "STORED_INJECTION_REFUSED": "stored_injection_refused"}.get(result.code, result.status)
    metrics.record("chat_turn", outcome, started, retrieval=result.retrieval_mode)
    return result
