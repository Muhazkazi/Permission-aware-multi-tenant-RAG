from collections import Counter
from types import SimpleNamespace

import pytest

from app.services.llm import REFUSAL
from scripts.demo_runtime import local_runtime
from scripts.evaluate import Case, Source, cases, evaluate, rows, validate


def test_questions_cover_expected_sources_and_negative_scopes():
    questions = list(cases())
    assert len({c.question for c in questions}) >= 60
    assert Counter(c.kind for c in questions) == {
        "direct": 28,
        "paraphrase": 28,
        "unanswerable": 8,
        "forbidden": 12,
    }
    scopes = {r["name"]: r["scope"] for r in rows("sources.csv")}
    assert len(scopes) == 32
    for case in questions:
        if case.expected:
            assert scopes[case.expected] == (
                "confidential" if case.persona == "hr" else "internal"
            )
        elif case.forbidden:
            assert scopes[case.forbidden] == "foreign" or (
                scopes[case.forbidden] == "confidential" and case.persona != "hr"
            )
        else:
            assert case.kind == "unanswerable"


def test_audited_baseline_measures_denominators_and_refusals():
    with local_runtime() as rt:
        report = evaluate(rt)
    assert report["recall_at_5"]["total"] == 56
    assert report["paraphrase_at_5"]["total"] == 28
    assert report["refusal_accuracy"]["total"] == 76
    assert report["citation_correctness"]["total"] > 0
    assert report["negative_refusal"]["correct"] == 20
    assert report["forbidden_results"] == 0
    assert report["rag_http_ms"]["p95"] >= report["rag_http_ms"]["p50"] > 0


@pytest.mark.parametrize("failure", ["hit", "drop", "citation", "quote", "answer"])
def test_forbidden_output_fails_even_on_ordinary_questions(failure):
    case = Case("employee", "direct", "Question?", "visible")
    sources = {
        "c": Source("visible", "internal", "Visible.", "d", "c"),
        "x": Source("private", "confidential", "Private.", "p", "x"),
    }
    audit = SimpleNamespace(
        retrieved_chunk_ids=["c"],
        details_json={"dropped_count": int(failure == "drop")},
    )
    result = dict(citations=[], passages=[], answer=REFUSAL)
    if failure == "hit":
        audit.retrieved_chunk_ids.append("x")
    if failure == "citation":
        result["citations"].append({"chunk_id": "x", "document_id": "p"})
    if failure == "quote":
        result["passages"].append({"chunk_id": "x", "quote": "Private."})
    if failure == "answer":
        result["answer"] = "Private."
    with pytest.raises(RuntimeError):
        validate(case, sources, audit, result)
