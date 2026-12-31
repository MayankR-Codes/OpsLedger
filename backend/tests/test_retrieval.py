"""Phase 03: bounded chunks, explicit conflict evidence and guarded citations.

The model is injected as a fake selector for deterministic tests; no claims
about live Gemini success or database mutation are made by this suite.
"""

from datetime import date
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.main import create_app
from app.policies.answers import (Selection, SelectionItem, answer_policy, candidates_from,
                                  gemini_select, rule_claims, validate_selection)
from app.policies.retrieval import Evidence, MAX_PASSAGE_WORDS, PolicyIndex, get_policy_index
from app.policies.rules import SOURCES, PolicyUnavailable


TODAY = date(2026, 12, 30)


def test_expanded_knowledge_is_chunked_with_unique_parent_citations():
    index = get_policy_index()
    assert len(index.passages) > 50
    assert len({p.passage_id for p in index.passages}) == len(index.passages)
    assert {p.source for p in index.passages} == set(SOURCES.values())
    assert all(0 < len(p.text.split()) <= MAX_PASSAGE_WORDS for p in index.passages)
    assert all(p.document_title and p.section_title and p.subsection for p in index.passages)


def test_bm25_ranks_relevant_passage_and_adds_fee_conflict_evidence():
    evidence = get_policy_index().search("Enterprise restocking fee waiver returned order", as_of=TODAY, top_k=3)
    assert any(e.reason == "ranked" and e.score > 0 for e in evidence)
    refs = {e.passage.source for e in evidence}
    assert {SOURCES["standard_fee"], SOURCES["enterprise_fee"], SOURCES["defect_addendum"]} <= refs
    assert len({e.passage.passage_id for e in evidence}) == len(evidence)


def test_future_addendum_not_retrieved_before_effective_date():
    evidence = get_policy_index().search("verified defect restocking fee", as_of=date(2026, 11, 30))
    assert evidence
    assert SOURCES["defect_addendum"] not in {e.passage.source for e in evidence}


def test_remote_sla_has_actual_constant_values_and_both_inline_sources():
    result = answer_policy("What is the Remote region shipping SLA?", as_of=TODAY)
    assert result.mode == "deterministic_rules"
    assert not result.abstained
    assert "8 business days instead of 5" in result.answer
    assert "SHIPPING §S1" in result.answer and "REGION §G1" in result.answer
    assert result.claims[-1].sources == (SOURCES["shipping_sla"], SOURCES["remote_sla"])


def test_enterprise_fee_and_date_exception_are_code_derived_and_cited():
    result = answer_policy("What is the Enterprise restocking fee?", as_of=TODAY)
    assert not result.abstained and result.mode == "deterministic_rules"
    assert "10%" in result.answer and "0%" in result.answer
    assert "2026-12-01" in result.answer
    assert "REFUNDS §R2" in result.answer and "TIER §T1" in result.answer and "ADDENDUM §AD1" in result.answer
    assert all(claim.sources for claim in result.claims)


def test_refund_claims_link_exact_canonical_summary_chunks():
    """The fee example needs governing summaries, not arbitrary ranked examples."""
    index = PolicyIndex(get_policy_index().passages)
    result = answer_policy("Which restocking fee applies to an Enterprise return versus a standard return?",
                           as_of=TODAY, index=index)
    assert not result.abstained
    assert [c.passage_ids for c in result.claims] == [
        ("REFUNDS:R2:001", "REFUNDS:R1:001"),
        ("REFUNDS:R2:001", "TIER:T1:001"),
        ("REFUNDS:R2:001", "ADDENDUM:AD1:001", "INSPECT:I1:001"),
    ]
    evidence = {p.passage_id: p for p in result.public_evidence}
    assert "days 0 through 14 inclusive have a 0%" in evidence["REFUNDS:R2:001"].text
    assert "an ENTERPRISE account pays a 0%" in evidence["TIER:T1:001"].text
    assert "Effective 1 December 2026" in evidence["ADDENDUM:AD1:001"].text
    for claim in result.public_claims:
        assert all(evidence[pid].text == index.by_id[pid].text for pid in claim.passage_ids)


def test_selected_sentence_keeps_exact_passage_even_with_same_section_hits():
    """Two hits can share a section label; only the model-selected ID is cited."""
    passages = [p for p in get_policy_index().passages if p.source == SOURCES["standard_fee"]]
    evidence = tuple(Evidence(p, 1.0, "ranked") for p in passages)
    candidates = candidates_from(evidence)
    selected = next(c for c in candidates if c.evidence_id != passages[0].passage_id)
    selection = Selection(abstain=False, reason="supported", claims=[
        SelectionItem(claim_id=selected.claim_id, evidence_id=selected.evidence_id)])
    claims = validate_selection(selection, candidates, evidence)
    assert claims[0].text == selected.text
    assert claims[0].passage_ids == (selected.evidence_id,)
    assert claims[0].sources == (SOURCES["standard_fee"],)


def test_missing_governing_summary_cannot_be_replaced_by_same_section_hit():
    """A deterministic answer fails closed if the actual summary was lost."""
    class MissingSummaryIndex(PolicyIndex):
        def search(self, *args, **kwargs):
            return tuple(e for e in super().search(*args, **kwargs)
                         if e.passage.passage_id != "REFUNDS:R2:001")

    index = MissingSummaryIndex(get_policy_index().passages)
    result = answer_policy("Enterprise restocking fee", as_of=TODAY, index=index)
    assert result.abstained and result.public_claims == ()


@pytest.mark.parametrize("question", ["Can I convert my gift card to cash?", "When will I receive my refund arrival date?", "What is the warranty service charge?"])
def test_unsupported_assignment_questions_abstain(question):
    def must_not_call(*args):
        raise AssertionError("Unsupported topic should not call Gemini.")
    result = answer_policy(question, as_of=TODAY, selector=must_not_call)
    assert result.abstained and result.escalation_reason
    assert "I don't know" in result.answer
    assert not result.claims


def test_unknown_vocabulary_no_relevant_evidence():
    # Verify the original lexical behavior independent of vector/model availability.
    result = answer_policy("zzqxv fjdknw", as_of=TODAY, index=PolicyIndex(get_policy_index().passages))
    assert result.abstained and not result.evidence


def test_selector_can_only_return_exact_retrieved_claim_and_id():
    # Mock model chooses a sentence relevant to the query from the evidence list.
    def select(question, candidates):
        selected = next(c for c in candidates if "fraud hold" in c.text.lower())
        return Selection(abstain=False, reason="supported", claims=[SelectionItem(claim_id=selected.claim_id, evidence_id=selected.evidence_id)])

    result = answer_policy("What happens when an order has a fraud hold?", as_of=TODAY, selector=select)
    assert not result.abstained and result.mode == "gemini_evidence_selection"
    assert "fraud hold" in result.answer.lower()
    assert result.claims[0].sources[0] in {e.passage.source for e in result.evidence}


@pytest.mark.parametrize("kind", ["invented", "mismatch"])
def test_fabricated_or_mismatched_citation_fails_closed(kind):
    def bad_selector(question, candidates):
        first = candidates[0]
        return Selection(abstain=False, reason="supported", claims=[SelectionItem(
            claim_id="NONEXISTENT#1" if kind == "invented" else first.claim_id,
            evidence_id="FAKE:R99:001" if kind == "invented" else "REFUNDS:R1:999")])
    result = answer_policy("What happens when an order has a fraud hold?", as_of=TODAY, selector=bad_selector)
    assert result.abstained and not result.claims and "FAKE" not in result.answer


def test_selector_cannot_supply_arbitrary_text():
    with pytest.raises(ValidationError):
        Selection.model_validate({"abstain": False, "reason": "supported", "claims": [
            {"claim_id": "foo", "evidence_id": "bar", "text": "Invented refund"}]})


def test_policy_endpoint_read_only_and_validated():
    with TestClient(create_app()) as client:
        response = client.post("/api/policy/ask", json={"question": "What is Remote shipping SLA?"})
        assert response.status_code == 200
        assert "REGION §G1" in response.json()["answer"]
        data = response.json()
        by_id = {item["passage_id"]: item for item in data["evidence"]}
        assert data["claims"][-1]["passage_ids"] == ["SHIPPING:S1:001", "REGION:G1:001"]
        for claim in data["claims"]:
            assert all(by_id[pid]["text"] for pid in claim["passage_ids"])
        assert client.post("/api/policy/ask", json={"question": "x"}).status_code == 422
        assert client.post("/api/policy/ask", json={"question": "refund fee", "order_id": "ORD-1001"}).status_code == 422


@pytest.mark.parametrize("question", [
    "How is an Enterprise account tier verified?",
    "Can Enterprise tier bypass a recorded fraud hold?",
    "How is a Remote region classification verified?",
    "Can a Remote region account cancel an already dispatched shipment?",
    "What should happen when the applicable shipping SLA has been exceeded?",
    "What establishes a verified defect under the warranty policy?",
])
def test_operational_question_not_misclassified_as_numeric_rule(question):
    """Numeric fast paths must not swallow qualitative policy questions."""
    assert rule_claims(question, TODAY) == ()


def test_policy_selector_refuses_different_model_before_provider_call(monkeypatch):
    """Configuration cannot silently move one of the model paths to another ID."""
    monkeypatch.setattr("app.policies.answers.get_settings", lambda: SimpleNamespace(
        gemini_model="unexpected-model", gemini_api_key=SecretStr("test-placeholder")))
    with pytest.raises(PolicyUnavailable, match="Required Gemini model"):
        gemini_select("policy question", ())


def test_knowledge_guide_has_five_examples_for_each_canonical_document():
    """The guide stays outside the RAG corpus and all named sources are real."""
    root = Path(__file__).resolve().parent.parent
    guide = (root.parent / "docs" / "knowledge-base-guide.md").read_text(encoding="utf-8-sig")
    groups = re.split(r"^## \d{2} .*?\(\.\./backend/knowledge/([^)]*\.md)\)\s*$", guide, flags=re.M)
    assert len(groups) == 21
    paths = set((root / "knowledge").glob("*.md"))
    known = {(ref.document_id, ref.section_id) for ref in SOURCES.values()}
    for name, text in zip(groups[1::2], groups[2::2]):
        assert (root / "knowledge" / name) in paths
        paths.remove(root / "knowledge" / name)
        rows = re.findall(r"^\| ([1-5]) \| ([^|]+) \| ([^|]+) \|$", text, flags=re.M)
        assert [number for number, _, _ in rows] == list("12345")
        for _, question, expected in rows:
            assert question.endswith("?")
            references = set(re.findall(r"\b([A-Z]+) ([A-Z]+\d+)\b", expected))
            assert references and references <= known
    assert not paths
