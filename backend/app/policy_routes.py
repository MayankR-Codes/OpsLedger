"""Phase 03 read-only policy Q&A API; no DB action or order lookup yet."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.policies.answers import answer_policy


router = APIRouter(prefix="/api/policy", tags=["policy"])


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
        "claims": [{"text": claim.text, "citations": [r.inline() for r in claim.sources]}
                   for claim in result.claims],
        # Public fictional policy references only; never expose model prompts or credentials.
        "evidence": [{"passage_id": item.passage.passage_id,
                      "document_id": item.passage.source.document_id,
                      "section_id": item.passage.source.section_id,
                      "title": item.passage.document_title,
                      "subsection": item.passage.subsection,
                      "effective_on": item.passage.effective_on.isoformat(),
                      "score": round(item.score, 6), "reason": item.reason,
                      "retrieval_mode": item.retrieval_mode, "bm25_rank": item.bm25_rank,
                      "vector_rank": item.vector_rank, "vector_similarity": item.vector_similarity}
                     for item in result.evidence],
    }
