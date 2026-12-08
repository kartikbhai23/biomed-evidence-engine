import pytest

from app.models import Citation, DocumentIn
from app.retrieval import SearchHit
from app.store import DocumentStore
from app.synthesis import GroundedSynthesizer
from app.validation import validate_citations


@pytest.fixture
def document_store():
    store = DocumentStore()
    store.add(DocumentIn(
        document_id="sequencing",
        title="Sequencing quality",
        text="RNA sequencing quality includes read quality and adapter contamination.",
    ))
    store.add(DocumentIn(
        document_id="evidence",
        title="Evidence logging",
        text="Evidence assistants should log source passages and request identifiers.",
    ))
    return store


def _store() -> DocumentStore:
    store = DocumentStore()
    store.add(DocumentIn(
        document_id="evidence",
        title="Evidence Policy",
        text="Every grounded answer should cite a stable source passage. "
             "Unsupported questions should abstain.",
    ))
    return store


@pytest.mark.parametrize("document_id, question", [
    ("sequencing", "What affects RNA sequencing quality?"),
    ("evidence", "What should evidence assistants log?"),
])
def test_answer_citations_match_current_store(document_store, document_id, question):
    passage = next(
        passage for passage in document_store.passages()
        if passage.document_id == document_id
    )
    hit = SearchHit(
        passage=passage,
        score=0.5,
        confidence=0.8,
        lexical_rank=1,
        tfidf_rank=1,
    )
    _, citations, abstained = GroundedSynthesizer().answer(question, [hit])

    assert abstained is False
    assert citations, "Every non-abstained answer must include a citation"

    passages = {passage.passage_id: passage for passage in document_store.passages()}
    for citation in citations:
        assert citation.passage_id in passages
        passage = passages[citation.passage_id]
        assert citation.document_id == passage.document_id
        assert citation.excerpt == passage.text[:240].strip()


def test_answer_without_hits_abstains_without_citations():
    _, citations, abstained = GroundedSynthesizer().answer("unknown question", [])

    assert abstained is True
    assert citations == []


def test_low_confidence_answer_abstains_without_citations(document_store):
    passage = document_store.passages()[0]
    low_confidence_hit = SearchHit(
        passage=passage,
        score=0.5,
        confidence=0.01,
        lexical_rank=1,
        tfidf_rank=1,
    )

    _, citations, abstained = GroundedSynthesizer().answer(
        "unrelated question", [low_confidence_hit]
    )

    assert abstained is True
    assert citations == []


def test_valid_citation_matches_indexed_passage():
    store = _store()
    passage = store.passages()[0]
    citation = Citation(
        document_id=passage.document_id,
        passage_id=passage.passage_id,
        title=passage.title,
        score=0.1,
        excerpt="Every grounded answer should cite a stable source passage.",
    )

    assert validate_citations([citation], store.passages()) == []


def test_unknown_passage_is_rejected():
    store = _store()
    citation = Citation(
        document_id="evidence",
        passage_id="evidence:missing",
        title="Evidence Policy",
        score=0.1,
        excerpt="Every grounded answer should cite a stable source passage.",
    )

    errors = validate_citations([citation], store.passages())

    assert errors == ["unknown passage_id: evidence:missing"]


def test_document_and_excerpt_mismatches_are_reported():
    store = _store()
    passage = store.passages()[0]
    citation = Citation(
        document_id="wrong-document",
        passage_id=passage.passage_id,
        title=passage.title,
        score=0.1,
        excerpt="This text never appeared in the source.",
    )

    errors = validate_citations([citation], store.passages())

    assert any("document mismatch" in error for error in errors)
    assert any("excerpt mismatch" in error for error in errors)
