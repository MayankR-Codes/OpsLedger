"""Chat endpoint shares the browser session but exposes no execution arguments."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agent.contracts import ChatInput, ChatResult
from app.agent.orchestrator import chat_turn
from app.approval_routes import browser_session
from app.db import get_db

from app.audit import AuditedRoute

router = APIRouter(route_class=AuditedRoute, prefix="/api/chat", tags=["multi-turn support"])


@router.post("", response_model=ChatResult)
def chat(body: ChatInput, db: Session = Depends(get_db),
         session_id: str | None = Depends(browser_session)) -> ChatResult:
    return chat_turn(db, session_id, body)
