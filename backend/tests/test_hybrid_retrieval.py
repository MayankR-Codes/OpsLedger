"""Hybrid retrieval tests: RRF, fallback, metadata, and real Chroma persistence.

Chroma integration uses a temporary collection and deterministic test vectors,
never the project's persistent policy index or PostgreSQL. The MiniLM smoke
uses a cached real model and never downloads weights during pytest.
"""

from dataclasses import replace
from datetime import date
import math

import pytest

from app.policies.retrieval import PolicyIndex, get_policy_index, reciprocal_rank_fusion
from app.policies.rules import SOURCES
from app.policies.vector_index import (ChromaVectorIndex, DIMENSION, VectorHit,
    VectorIndexUnavailable, build_index, corpus_fingerprint, encode_texts)


TODAY = date(2026, 12, 30)


def passages():
    return get_policy_index().passages


def test_rrf_uses_rank_not_incomparable_scores():
    ranked = reciprocal_rank_fusion(["lexical", "both"], ["vector", "both"])
    assert ranked[0][0] == "both"
    assert ranked[0][1] == pytest.approx(2 / 62)
    assert ranked[1:] == [("lexical", 1 / 61), ("vector", 1 / 61)]


def test_semantic_channel_can_find_passage_without_literal_tokens():
    target = next(p for p in passages() if p.source == SOURCES["enterprise_fee"])
    index = PolicyIndex(passages(), retrieval_mode="hybrid",
                        vector_search=lambda *_: (VectorHit(target.passage_id, 0.75),))
    evidence = index.search("zzqxv fjdknw", as_of=TODAY)
    assert evidence[0].passage.passage_id == target.passage_id
    assert evidence[0].vector_rank == 1 and evidence[0].bm25_rank is None
    assert evidence[0].retrieval_mode == "hybrid"
    refs = {e.passage.source for e in evidence}
    assert {SOURCES["enterprise_fee"], SOURCES["standard_fee"], SOURCES["defect_addendum"]} <= refs


def test_fusion_reports_both_channels_and_conflict_expansion():
    baseline = PolicyIndex(passages())
    question = "Enterprise restocking fee waiver"
    best = baseline.search(question, as_of=TODAY)[0].passage
    hybrid = PolicyIndex(passages(), retrieval_mode="hybrid",
                         vector_search=lambda *_: (VectorHit(best.passage_id, 0.80),))
    first = hybrid.search(question, as_of=TODAY)[0]
    assert first.passage.passage_id == best.passage_id
    assert first.bm25_rank == first.vector_rank == 1
    assert first.score == pytest.approx(2 / 61)


def test_canonical_source_and_effective_date_filter_vector_results():
    future = next(p for p in passages() if p.source == SOURCES["defect_addendum"])
    index = PolicyIndex(passages(), retrieval_mode="hybrid", vector_search=lambda *_:
                        (VectorHit(future.passage_id, 0.99), VectorHit("unknown-id", 0.99)))
    evidence = index.search("defect restocking fee", as_of=date(2026, 11, 30))
    assert evidence
    assert all(e.passage.source != SOURCES["defect_addendum"] for e in evidence)
    assert all(e.passage.passage_id != "unknown-id" for e in evidence)


def test_hybrid_failure_returns_same_lexical_result_and_real_mode():
    calls = []
    def unavailable(*_):
        calls.append(1)
        raise VectorIndexUnavailable("Unavailable")
    question = "Remote region shipping SLA"
    baseline = PolicyIndex(passages()).search(question, as_of=TODAY)
    index = PolicyIndex(passages(), retrieval_mode="hybrid", vector_search=unavailable)
    result = index.search(question, as_of=TODAY)
    assert [e.passage.passage_id for e in result] == [e.passage.passage_id for e in baseline]
    assert all(e.retrieval_mode == "keyword_fallback" for e in result)
    assert index.search(question, as_of=TODAY) == result
    assert len(calls) == 1  # repeated policy reads do not retry a broken vector runtime


def test_missing_model_bundle_fails_before_runtime_import(tmp_path, monkeypatch):
    from app.policies import vector_index as vector
    monkeypatch.setattr(vector, "index_path", lambda: tmp_path)
    vector.load_embedding_model.cache_clear()
    try:
        with pytest.raises(VectorIndexUnavailable, match="Bundled MiniLM"):
            vector.load_embedding_model(True)
        # Even an existing Chroma directory must not trigger an expensive
        # native client or transformer load when its model artifact is absent.
        monkeypatch.setattr(vector, "_client", lambda *_: pytest.fail("Chroma opened before bundle check"))
        with pytest.raises(VectorIndexUnavailable, match="Bundled MiniLM"):
            ChromaVectorIndex(passages())
    finally:
        vector.load_embedding_model.cache_clear()


def test_corpus_fingerprint_changes_when_passage_content_changes():
    original = passages()
    changed = (replace(original[0], text=original[0].text + " test change"), *original[1:])
    assert corpus_fingerprint(original) != corpus_fingerprint(changed)
    assert corpus_fingerprint(original) == corpus_fingerprint(passages())


def test_chroma_persistent_collection_reuse_dates_and_search(tmp_path):
    pytest.importorskip("chromadb")
    subset = tuple(next(p for p in passages() if p.source == ref) for ref in (
        SOURCES["standard_fee"], SOURCES["enterprise_fee"], SOURCES["defect_addendum"]))

    # Test-only orthogonal unit vectors; no real embedding model or download is needed.
    def encode(texts):
        values = []
        for text in texts:
            index = 2 if text == subset[2].searchable_text else 1 if text in ("corporate waiver", subset[1].searchable_text) else 0
            vector = [0.0] * DIMENSION
            vector[index] = 1.0
            values.append(vector)
        return values

    path = tmp_path / "chroma"
    name, count, reused = build_index(subset, path=path, encoder=encode)
    assert count == 3 and not reused
    same_name, same_count, reused = build_index(subset, path=path, encoder=encode)
    assert (same_name, same_count, reused) == (name, 3, True)
    reopened = ChromaVectorIndex(subset, path=path, encoder=encode)
    hits = reopened.search("corporate waiver", TODAY, 3)
    assert hits and hits[0].passage_id == subset[1].passage_id
    assert hits[0].similarity == pytest.approx(1.0)
    old = reopened.search("corporate waiver", date(2026, 11, 30), 3)
    assert all(hit.passage_id != subset[2].passage_id for hit in old)


def test_real_cached_minilm_embedding_dimension_and_normalization():
    pytest.importorskip("sentence_transformers")
    try:
        result = encode_texts(["Enterprise account fee waiver", "Corporate account restocking charge exemption",
                               "Weather forecast for a mountain village"], local_only=True)
    except (OSError, FileNotFoundError, VectorIndexUnavailable):
        pytest.skip("MiniLM bundle is unavailable; run the explicit index build.")
    assert len(result) == 3 and all(len(v) == DIMENSION for v in result)
    assert all(math.sqrt(sum(x * x for x in v)) == pytest.approx(1.0, abs=1e-5) for v in result)
    score = lambda a, b: sum(x * y for x, y in zip(a, b))
    assert score(result[0], result[1]) > score(result[0], result[2])
