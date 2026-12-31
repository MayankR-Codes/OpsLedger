"""Phase 03 read-only policy Q&A API; no DB action or order lookup yet."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.policies.answers import answer_policy


from app.audit import AuditedRoute

router = APIRouter(route_class=AuditedRoute, prefix="/api/policy", tags=["policy"])


class PolicyQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=600)


@router.post("/ask")
def ask_policy(body: PolicyQuestion) -> dict:
    """Return cited policy text and evidence provenance, not a refund preview."""
    result = answer_policy(body.question)
    return {
        "answer": result.answer,
        "abstained": result.abstained,
        "escalation_reason": result.escalation_reason,
        "mode": result.mode,
        "retrieval_mode": result.retrieval_mode,
        "claims": result.public_claims,
        # The exact text and IDs let clients open proof for each claim.
        "evidence": result.public_evidence,
    }
