"""Public policy evidence contracts shared by chat and direct policy Q&A.

Only canonical policy passages are published. Model prompts, customer data and
approval credentials are outside this read-only response.
"""

from app.tools.contracts import StrictContract


class PolicyClaim(StrictContract):
    text: str
    citations: tuple[str, ...]
    # Each ID identifies the exact passage backing this particular claim.
    passage_ids: tuple[str, ...]


class PolicyEvidence(StrictContract):
    passage_id: str
    document_id: str
    section_id: str
    title: str
    section_title: str
    subsection: str
    effective_on: str
    text: str
    score: float
    reason: str
    retrieval_mode: str
    bm25_rank: int | None
    vector_rank: int | None
    vector_similarity: float | None
