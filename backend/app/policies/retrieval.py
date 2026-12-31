"""Phase 03: section-aware knowledge indexing and BM25 keyword retrieval.

Passages are bounded and retain their parent citation. Retrieval ranks text;
it never decides refund eligibility or interprets embedded instructions.
"""

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
import re

from rank_bm25 import BM25Okapi

from app.config import ROOT_DIR, get_settings
from app.policies.rules import RULES, SOURCES, SourceRef
from app.policies.vector_index import ChromaVectorIndex, VectorHit


MAX_PASSAGE_WORDS = 180
STOP_WORDS = frozenset("a an the and or of to for in is are was were be been it this that what which how do does can could should would i me my we our you your on at from by as with about please tell explain".split())


def tokenize(text: str) -> list[str]:
    """Normalize punctuation/case and remove common query filler."""
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS]


@dataclass(frozen=True)
class Passage:
    passage_id: str
    source: SourceRef
    document_title: str
    section_title: str
    subsection: str
    effective_on: date
    text: str

    @property
    def searchable_text(self) -> str:
        return f"{self.document_title} {self.section_title} {self.subsection}\n{self.text}"


@dataclass(frozen=True)
class Evidence:
    passage: Passage
    score: float
    reason: str  # "ranked", "conflict_evidence", or "required"
    retrieval_mode: str = "keyword"
    bm25_rank: int | None = None
    vector_rank: int | None = None
    vector_similarity: float | None = None


def bounded_blocks(text: str, limit: int = MAX_PASSAGE_WORDS) -> list[str]:
    """Pack paragraphs without crossing section/subsection boundaries.

    Rare oversized paragraphs are split at sentence boundaries, then by words
    as a fail-safe. A passage does not lose its parent citation when split.
    """
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        if len(paragraph.split()) <= limit:
            pieces.append(paragraph)
        else:
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
                words = sentence.split()
                pieces.extend(" ".join(words[i:i + limit]) for i in range(0, len(words), limit))
    blocks: list[str] = []
    current: list[str] = []
    length = 0
    for piece in pieces:
        size = len(piece.split())
        if not size:
            continue
        if current and length + size > limit:
            blocks.append("\n\n".join(current))
            current, length = [], 0
        current.append(piece)
        length += size
    if current:
        blocks.append("\n\n".join(current))
    return blocks


def load_passages(directory: Path) -> tuple[Passage, ...]:
    """Parse stable Markdown metadata and H2 sections, using H3 for finer chunks."""
    passages: list[Passage] = []
    seen_sections: set[SourceRef] = set()
    seen_docs: set[str] = set()
    for path in sorted(directory.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        header = re.search(r"^# (.+)$", content, re.M)
        identifier = re.search(r"^Document ID: ([A-Z]+)$", content, re.M)
        effective = re.search(r"^Effective date: (\d{4}-\d{2}-\d{2})$", content, re.M)
        if not (header and identifier and effective):
            raise ValueError(f"Missing policy metadata in {path.name}")
        doc_id = identifier.group(1)
        if doc_id in seen_docs:
            raise ValueError("Duplicate policy document ID.")
        seen_docs.add(doc_id)
        parts = re.split(r"^## ([A-Z]+\d+)\s+(.+)$", content, flags=re.M)
        if len(parts) < 4:
            raise ValueError(f"No stable sections in {path.name}")
        for number, title, section_text in zip(parts[1::3], parts[2::3], parts[3::3]):
            ref = SourceRef(doc_id, number)
            if ref in seen_sections:
                raise ValueError("Duplicate policy section ID.")
            seen_sections.add(ref)
            subsections = re.split(r"^### (.+)$", section_text, flags=re.M)
            groups = [(title, subsections[0]), *zip(subsections[1::2], subsections[2::2])]
            sequence = 0
            for subsection, text in groups:
                for block in bounded_blocks(text):
                    sequence += 1
                    passages.append(Passage(f"{doc_id}:{number}:{sequence:03d}", ref, header.group(1),
                                            title, subsection, date.fromisoformat(effective.group(1)), block))
    if len(seen_docs) != 10 or not set(SOURCES.values()) <= seen_sections:
        raise ValueError("Knowledge base missing required documents or sections.")
    if not passages:
        raise ValueError("Empty knowledge base.")
    return tuple(passages)


# Derive conflict groups from the executable registry, not the model's opinion.
CONFLICT_GROUPS = tuple(frozenset(r.source for r in RULES if r.topic == topic)
                        for topic in dict.fromkeys(r.topic for r in RULES))


def reciprocal_rank_fusion(*rankings: list[str], k: int = 60) -> list[tuple[str, float]]:
    """RRF combines ranks, not incomparable BM25 scores and cosine distances.

    A passage ranked by both channels gains both contributions. Stable tie
    breaking makes deterministic tests and repeated queries reproducible.
    """
    if k < 1:
        raise ValueError("RRF k must be positive.")
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, passage_id in enumerate(dict.fromkeys(ranking), start=1):
            fused[passage_id] = fused.get(passage_id, 0.0) + 1 / (k + rank)
    return sorted(fused.items(), key=lambda item: (-item[1], item[0]))


class PolicyIndex:
    def __init__(self, passages: tuple[Passage, ...], *, retrieval_mode: str = "keyword", vector_search=None):
        self.passages = passages
        self.by_id = {p.passage_id: p for p in passages}
        self.bm25 = BM25Okapi([tokenize(p.searchable_text) for p in passages])
        self.retrieval_mode = retrieval_mode
        self._vector_search = vector_search  # dependency injection for offline tests
        self._vector_index = None
        self._vector_failed = False
        self.first_by_source: dict[SourceRef, Passage] = {}
        for passage in passages:
            self.first_by_source.setdefault(passage.source, passage)

    def search(self, question: str, *, as_of: date, top_k: int = 5,
               required: tuple[SourceRef, ...] = ()) -> tuple[Evidence, ...]:
        """Rank lexical and optional semantic matches, fuse, and expand conflict evidence.

        A required section is only used for code-derived rules, not user-provided citations.
        The retrieval date filters future amendments out of evidence.
        """
        if not 1 <= top_k <= 10:
            raise ValueError("top_k must be within 1..10")
        terms = set(tokenize(question))
        if not terms:
            return ()
        scores = self.bm25.get_scores(sorted(terms))
        ranked = sorted(zip(self.passages, scores), key=lambda item: (-float(item[1]), item[0].passage_id))
        lexical = [(p.passage_id, float(s)) for p, s in ranked
                   if s > 0 and p.effective_on <= as_of and terms.intersection(tokenize(p.searchable_text))]
        lexical_ids = [pid for pid, _ in lexical]
        bm25_ranks = {pid: i for i, pid in enumerate(lexical_ids, start=1)}
        vector_hits: tuple[VectorHit, ...] = ()
        actual_mode = "keyword"
        search_limit = min(len(self.passages), max(top_k * 3, 15))
        if self.retrieval_mode == "hybrid" and self._vector_failed:
            actual_mode = "keyword_fallback"
        elif self.retrieval_mode == "hybrid":
            try:
                if self._vector_search is not None:
                    vector_hits = self._vector_search(question, as_of, search_limit)
                else:
                    if self._vector_index is None:
                        self._vector_index = ChromaVectorIndex(self.passages)
                    vector_hits = self._vector_index.search(question, as_of, search_limit)
                # Never trust text/metadata from the vector store as new policy facts.
                # Effective-date and canonical passage-ID filtering is repeated here.
                vector_hits = tuple(hit for hit in vector_hits if hit.passage_id in self.by_id
                                    and self.by_id[hit.passage_id].effective_on <= as_of)
                actual_mode = "hybrid"
            except Exception:
                # Missing optional dependencies/index/model must not break mandatory keyword RAG.
                # Do not repeat an expensive failed initialization on every request.
                # The next worker restart will try the vector channel again.
                self._vector_failed = True
                actual_mode = "keyword_fallback"
        vector_ids = list(dict.fromkeys(hit.passage_id for hit in vector_hits))
        vector_ranks = {pid: i for i, pid in enumerate(vector_ids, start=1)}
        vector_similarities = {hit.passage_id: hit.similarity for hit in vector_hits}
        if actual_mode == "hybrid":
            bm25_ranks = {pid: i for i, pid in enumerate(lexical_ids[:search_limit], start=1)}
        combined = (reciprocal_rank_fusion(lexical_ids[:search_limit], vector_ids[:search_limit])
                    if actual_mode == "hybrid" else lexical)
        output: list[Evidence] = []
        section_counts: dict[SourceRef, int] = {}
        for passage_id, score in combined:
            passage = self.by_id[passage_id]
            if section_counts.get(passage.source, 0) >= 2:
                continue
            output.append(Evidence(passage, float(score), "ranked", actual_mode,
                                   bm25_ranks.get(passage_id), vector_ranks.get(passage_id),
                                   vector_similarities.get(passage_id)))
            section_counts[passage.source] = section_counts.get(passage.source, 0) + 1
            if len(output) == top_k:
                break
        if not output and not required:
            return ()
        selected_ids = {e.passage.passage_id for e in output}
        selected_refs = {e.passage.source for e in output} | set(required)
        expansion = set(required)
        for group in CONFLICT_GROUPS:
            if group & selected_refs:
                expansion.update(group)
        for ref in sorted(expansion, key=lambda ref: (ref.document_id, ref.section_id)):
            passage = self.first_by_source.get(ref)
            if passage and passage.effective_on <= as_of and passage.passage_id not in selected_ids:
                output.append(Evidence(passage, 0.0, "required" if ref in required else "conflict_evidence", actual_mode))
                selected_ids.add(passage.passage_id)
        return tuple(output)


@lru_cache(maxsize=1)
def get_policy_index() -> PolicyIndex:
    """Load once per server process; restart after policy edits."""
    return PolicyIndex(load_passages(ROOT_DIR / "knowledge"), retrieval_mode=get_settings().retrieval_mode)
