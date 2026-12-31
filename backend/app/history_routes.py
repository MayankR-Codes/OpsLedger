"""Restore only the browser's own persisted history; no action is replayed."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approval_routes import browser_session
from app.audit import AuditedRoute
from app.db import get_db
from app.models import ActivityLog, ChatMessage, TicketSession

router = APIRouter(prefix="/api/history", tags=["history"], route_class=AuditedRoute)


@router.get("")
def history(response: Response, db: Session = Depends(get_db),
            session_id: str | None = Depends(browser_session)):
    response.headers["Cache-Control"] = "no-store"
    ticket = db.get(TicketSession, session_id) if session_id else None
    if ticket is None:
        raise HTTPException(status_code=401, detail="Browser session required.")
    messages = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id)
                          .order_by(ChatMessage.message_id.desc()).limit(200)).all()
    logs = db.scalars(select(ActivityLog).where(ActivityLog.session_id == session_id)
                      .order_by(ActivityLog.log_id.desc()).limit(150)).all()
    return {
        # Only expose the mode flag. Context also holds private approval state.
        "chaos_enabled": (ticket.context or {}).get("chaos_enabled") is True,
        "turns": [{"id": m.message_id, "user": m.role == "user", "text": m.message,
                   "label": m.label, "citations": m.citations, "claims": m.claims,
                   "evidence": m.evidence, "restored": True} for m in reversed(messages)],
        "entries": [{"id": f"audit-{a.log_id}", "time": a.created_at.isoformat(),
                     "step": a.route, "outcome": a.outcome, "ms": a.duration_ms,
                     "detail": {"method": a.method, "path": a.route, "http": a.http_status,
                                "outcome": a.outcome, "security_code": a.security_code}} for a in logs],
    }
