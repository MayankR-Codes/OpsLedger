"""Explicit browser approval endpoints, deliberately separate from AI tool routes.

The opaque HttpOnly cookie establishes the synthetic demo session. A model
tool request cannot supply a session ID, amount, approval status or scope.
There is no free-text chat confirmation shortcut.
"""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.approval_contracts import (ApprovalPreview, ChaosToggle, ChaosToggleResult,
                                             InvalidationResult, OperationStatus, SessionReady)
from app.services.chaos import operation_status
from app.services.refunds import confirm_refund, invalidate_pending, preview_approval, set_chaos_mode, start_session
from app.tools.contracts import EligibilityInput, RefundExecutorInput, RefundExecutorResult


from app.audit import AuditedRoute

router = APIRouter(route_class=AuditedRoute, prefix="/api/approvals", tags=["explicit refund approval"])
SESSION_COOKIE = "opsledger_session"


def browser_session(session_id: str | None = Cookie(default=None, alias=SESSION_COOKIE, max_length=64)) -> str | None:
    """Read the session credential from the browser cookie, not the JSON body."""
    return session_id


@router.post("/session", response_model=SessionReady)
def session(request: Request, response: Response, db: Session = Depends(get_db),
            session_id: str | None = Depends(browser_session)) -> SessionReady:
    try:
        issued = start_session(db, session_id)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Browser session could not be initialized.") from None
    # HttpOnly excludes JS access; SameSite Strict blocks cross-site cookie
    # submission in normal browsers. HTTPS deployments also mark it Secure.
    request.state.audit_session_id = issued
    response.set_cookie(SESSION_COOKIE, issued, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/")
    return SessionReady()


@router.post("/preview", response_model=ApprovalPreview)
def preview(body: EligibilityInput, db: Session = Depends(get_db),
            session_id: str | None = Depends(browser_session)) -> ApprovalPreview:
    """Persist a pending, expiring quote only. No refund or shipment side effect."""
    return preview_approval(db, session_id, body)


@router.post("/invalidate", response_model=InvalidationResult)
def invalidate(db: Session = Depends(get_db), session_id: str | None = Depends(browser_session)) -> InvalidationResult:
    """Discard the active pending quote when the user changes their request."""
    return invalidate_pending(db, session_id)


@router.post("/confirm", response_model=RefundExecutorResult)
def confirm(body: RefundExecutorInput, db: Session = Depends(get_db),
            session_id: str | None = Depends(browser_session)) -> RefundExecutorResult:
    """The only execution entry point; requires a prior matching pending scope."""
    return confirm_refund(db, session_id, body)


@router.post("/chaos", response_model=ChaosToggleResult)
def chaos(body: ChaosToggle, db: Session = Depends(get_db),
          session_id: str | None = Depends(browser_session)) -> ChaosToggleResult:
    """Server-owned session toggle; changing it invalidates earlier pending quotes."""
    return set_chaos_mode(db, session_id, body.enabled)


@router.post("/status", response_model=OperationStatus)
def status(body: RefundExecutorInput, db: Session = Depends(get_db),
           session_id: str | None = Depends(browser_session)) -> OperationStatus:
    """Read a session-bound durable trace; repeat confirmation to resume safely."""
    return operation_status(db, session_id, body)
