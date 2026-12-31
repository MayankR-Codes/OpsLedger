"""Capture safe API metadata and conversation projections after execution.

Each audit transaction is independent of any refund transaction. A logging
failure cannot turn an already committed refund into an apparent failure.
"""
import json
import logging
import re
from time import perf_counter

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import ActivityLog, ChatMessage, Refund, TicketSession

logger = logging.getLogger(__name__)
CHAT_ROUTES = {"/api/chat", "/api/policy/ask", "/api/approvals/preview"}
APPROVAL = "/api/approvals/"


def safe_text(value: str) -> str:
    # Best-effort redaction of recognizable credentials if pasted into chat.
    value = re.sub(r'(?i)postgres(?:ql)?(?:\+psycopg)?://\S+', '[redacted database URL]', value)
    value = re.sub(r'(?i)\b(api[_ -]?key|password|idempotency[_ -]?key|approval[_ -]?id|opsledger_session|authorization)\s*["\x27]?\s*[:=]\s*["\x27]?[^\s,}"\x27]+', r'\1=[redacted]', value)
    return re.sub(r'(?i)\bBearer\s+\S+', 'Bearer [redacted]', value)


def code(value, fallback=None):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value) else fallback


def audit_fields(result, status):
    data = result if isinstance(result, dict) else {}
    preview = data.get("preview") or data
    decision = preview.get("decision") or preview
    security = code(data.get("note_security_code") or decision.get("note_security_code"))
    outcome = code(data.get("code") or preview.get("code") or decision.get("reason_code")
                   or data.get("operation_state") or data.get("status"),
                   "ABSTAINED" if data.get("abstained") else f"HTTP_{status}")
    if not security and ("REFUSED" in outcome or outcome == "UNTRUSTED_MODEL_OUTPUT"):
        security = outcome
    return outcome, security


def conversation(route, body, result):
    """Only explicit chat and review inputs, and display-safe server outputs."""
    messages = []
    if route in CHAT_ROUTES:
        prompt = body.get("message") if route == "/api/chat" else body.get("question")
        if route.endswith("/preview"):
            prompt = f"Review {body.get('order_id', '')} · {body.get('reason', '')}"
        if isinstance(prompt, str):
            messages.append(dict(role="user", message=safe_text(prompt)))
        preview = result.get("preview") or (result if route.endswith("/preview") else {})
        decision = preview.get("decision") or {}
        outcome, security = audit_fields(result, 200)
        label = None
        if security or (preview.get("status") == "rejected" and decision and not decision.get("requires_human_review")):
            label = "Refused"
        elif result.get("abstained") or outcome == "POLICY_ABSTAINED":
            label = "Abstained"
        elif result.get("status") == "escalated" or preview.get("status") == "rejected":
            label = "Escalated"
        text = (decision.get("message") if preview.get("status") == "pending" else preview.get("message")) or result.get("answer") or result.get("message")
        if isinstance(text, str):
            claims, evidence = result.get("claims", []), result.get("evidence", [])
            used = {passage for claim in claims for passage in claim.get("passage_ids", [])}
            citations = list(decision.get("citations", []))
            for passage in evidence:
                if passage.get("passage_id") in used and passage.get("document_id") and passage.get("section_id"):
                    reference = {"document_id": passage["document_id"], "section_id": passage["section_id"]}
                    if reference not in citations:
                        citations.append(reference)
            messages.append(dict(role="assistant", message=safe_text(text), label=label,
                                 citations=citations, claims=claims, evidence=evidence))
    elif route == APPROVAL + "invalidate" and result.get("status") == "invalidated":
        messages.append(dict(role="assistant", message="Cancelled. Nothing was changed."))
    elif route == APPROVAL + "confirm" and result.get("status") == "rejected":
        messages.append(dict(role="assistant", message=safe_text(result["message"]), label="Refused"))
    return messages


def terminal_message(db, route, result):
    """Deduplicate terminal confirmations, including recovery after a timeout."""
    if route not in {APPROVAL + "confirm", APPROVAL + "status"}:
        return None
    operation = result.get("operation_id")
    if not operation:
        return None
    state = result.get("operation_state") if route.endswith("/status") else str(result.get("status", "")).upper()
    if state == "SUCCEEDED":
        refund = db.query(Refund).filter_by(operation_id=operation).one_or_none()
        if not refund:
            return None
        whole, cents = divmod(refund.amount_paise, 100)
        message = f"Refund approved · {refund.currency} {whole}.{cents:02d}"
        label = "Refunded"
    elif state == "COMPENSATED":
        message, label = "The operation was compensated. No refund was recorded.", "Compensated"
    elif state == "ESCALATED":
        message = result.get("message") or ("Shipment cancelled. Refund not confirmed. Escalated to a person."
            if result.get("shipment_status") == "CANCELLED" and result.get("refund_state") != "recorded"
            else "The operation requires human review. Check the activity log.")
        label = "Escalated"
    else:
        return None
    return dict(role="assistant", message=safe_text(message), label=label, event_key=f"{operation}:{state}")


def persist_audit(session_id, method, route, status, duration, body, result, *, engine=None):
    with Session(engine if engine is not None else get_engine()) as db, db.begin():
        # Never create a session from an untrusted or stale cookie.
        if not session_id or len(session_id) > 64 or db.get(TicketSession, session_id) is None:
            session_id = None
        outcome, security = audit_fields(result, status)
        db.add(ActivityLog(session_id=session_id, method=method, route=route,
                           http_status=status, outcome=outcome, security_code=security, duration_ms=duration))
        if not session_id or status >= 400 or not isinstance(result, dict):
            return
        rows = conversation(route, body, result)
        terminal = terminal_message(db, route, result)
        if terminal:
            rows.append(terminal)
        for row in rows:
            stmt = insert(ChatMessage).values(session_id=session_id, source=route, **row)
            db.execute(stmt.on_conflict_do_nothing(constraint="uq_chat_terminal_event"))


class AuditedRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def audited(request: Request):
            writer = getattr(request.app.state, "audit_writer", None)
            if not writer or not self.path.startswith("/api/"):
                return await handler(request)
            started = perf_counter()
            status, data, body = 500, {}, {}
            try:
                response = await handler(request)
                status = response.status_code
                if self.path != "/api/history":
                    try:
                        data = json.loads(response.body)
                    except (ValueError, AttributeError):
                        pass
                if self.path in CHAT_ROUTES and status < 400:
                    body = await request.json()
                return response
            except RequestValidationError:
                status, data = 422, {"code": "INVALID_REQUEST"}
                raise
            except HTTPException as exc:
                status = exc.status_code
                raise
            finally:
                try:
                    await run_in_threadpool(writer,
                        getattr(request.state, "audit_session_id", None) or request.cookies.get("opsledger_session"),
                        request.method, self.path, status, round((perf_counter() - started) * 1000), body, data)
                except Exception:
                    # Do not print SQL, user text, cookie or approval credentials.
                    logger.warning("Audit persistence failed for %s", self.path)

        return audited
