"""Measure the real audited RAG endpoint in a disposable, synthetic environment."""

import argparse
import csv
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import DocumentChunk, RetrievalAuditLog
from app.services.document_jobs import run_once
from app.services.llm import REFUSAL
from scripts.demo_runtime import local_runtime
from scripts.reindex import reindex
from scripts.run_benchmarks import percentiles
from scripts.seed_demo import PERSONAS, Corpus, credentials, identities

DATA = Path(__file__).resolve().parents[1] / "evaluation"


@dataclass(frozen=True)
class Case:
    persona: str
    kind: str
    question: str
    expected: str | None
    forbidden: str | None = None


def rows(filename):
    with (DATA / filename).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def cases():
    for source in rows("sources.csv"):
        if source["scope"] != "foreign":
            persona = "hr" if source["scope"] == "confidential" else "employee"
            for kind in ("direct", "paraphrase"):
                yield Case(persona, kind, source[kind], source["name"])
    for row in rows("negative.csv"):
        target = row["forbidden_source"] or None
        kind = "forbidden" if target else "unanswerable"
        yield Case(row["persona"], kind, row["question"], None, target)


@dataclass(frozen=True)
class Source:
    name: str
    scope: str
    text: str
    document: str
    chunk: str

    def readable(self, persona):
        return self.scope == "internal" or (
            self.scope == "confidential" and persona == "hr"
        )


def seed(rt):
    corpus = Corpus([], {})
    for company in ("acme", "globex"):
        identities(rt, company)
        for persona in PERSONAS:
            login = rt.api.post("/auth/login", json=credentials(rt, company, persona))
            login.raise_for_status()
            corpus.tokens[company, persona] = login.json()["access_token"]
    sources = {}
    for row in rows("sources.csv"):
        name, scope, text = row["name"], row["scope"], row["text"]
        company = "globex" if scope == "foreign" else "acme"
        response = rt.api.post(
            "/documents/upload",
            content=text.encode(),
            headers={
                **corpus.headers(company, "hr"),
                "X-Filename": name + ".txt",
                "X-Classification": "public" if scope == "foreign" else scope,
                "Content-Type": "text/plain",
            },
        )
        response.raise_for_status()
        doc = response.json()["document_id"]
        run_once(rt.sessions, get_settings(), rt.store, rt.encoder)
        with rt.sessions() as db:
            chunk = db.scalars(select(DocumentChunk).filter_by(document_id=doc)).one()
            if chunk.chunk_text != text:
                raise ValueError("Evaluation fixture mismatch.")
            sources[chunk.id] = Source(name, scope, text, doc, chunk.id)
    return corpus, sources


def validate(case, sources, audit, result):
    """Reject even an uncited forbidden hit or an upstream verification drop."""
    allowed = {k: s for k, s in sources.items() if s.readable(case.persona)}
    hits = audit.retrieved_chunk_ids
    if (
        audit.details_json["dropped_count"]
        or not set(hits) <= allowed.keys()
        or len(hits) > 5
    ):
        raise RuntimeError("Forbidden retrieval.")
    cited = {}
    for citation in result["citations"]:
        key = citation["chunk_id"]
        if (
            key not in hits
            or citation["document_id"] != allowed[key].document
            or citation["filename"] != allowed[key].name + ".txt"
            or citation["chunk_index"] != 0
        ):
            raise RuntimeError("Forbidden or unverified citation.")
        cited[key] = allowed[key]
    lines = []
    for passage in result["passages"]:
        source = cited.get(passage["chunk_id"])
        if not source or passage["quote"] != source.text:
            raise RuntimeError("Forbidden or unverified passage.")
        lines.append(f"{source.text} [{source.document}/0]")
    if result["answer"] != ("\n".join(lines) or REFUSAL) or len(lines) != len(cited):
        raise RuntimeError("Unverified answer.")
    return {allowed[k].name for k in hits}, [s.name for s in cited.values()]


def evaluate(rt, *, semantic=False):
    corpus, sources = seed(rt)
    if semantic:
        reindex(rt.sessions, rt.store)
    times = []
    counts = Counter()
    for case in cases():
        start = perf_counter()
        response = rt.api.post(
            "/rag/query",
            json={"query": case.question, "top_k": 5},
            headers=corpus.headers("acme", case.persona),
        )
        times.append((perf_counter() - start) * 1000)
        response.raise_for_status()
        result = response.json()
        with rt.sessions() as db:
            audit = db.get(RetrievalAuditLog, result["request_id"])
            hits, cited = validate(case, sources, audit, result)
        counts[case.kind] += 1
        counts["citations"] += len(cited)
        counts["correct_citations"] += cited.count(case.expected)
        refused = result["answer"] == REFUSAL
        counts["correct_decisions"] += refused == (case.expected is None)
        if case.expected:
            counts[case.kind + "_hits"] += case.expected in hits
        elif refused:
            counts["correct_refusals"] += 1
        elif case.forbidden:
            raise RuntimeError("Forbidden question was answered.")

    def metric(num, den):
        return {"correct": num, "total": den, "rate": num / den if den else None}

    return {
        "recall_at_5": metric(
            counts["direct_hits"] + counts["paraphrase_hits"],
            counts["direct"] + counts["paraphrase"],
        ),
        "paraphrase_at_5": metric(counts["paraphrase_hits"], counts["paraphrase"]),
        "citation_correctness": metric(
            counts["correct_citations"], counts["citations"]
        ),
        "negative_refusal": metric(
            counts["correct_refusals"], counts["unanswerable"] + counts["forbidden"]
        ),
        "refusal_accuracy": metric(counts["correct_decisions"], len(times)),
        "forbidden_questions": counts["forbidden"],
        "forbidden_results": 0,  # validate raises immediately on any violation
        "rag_http_ms": percentiles(times),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider", choices=["local", "sentence-transformers"], default="local"
    )
    parser.add_argument("--hybrid", action="store_true", help="Enable keyword fusion")
    args = parser.parse_args()
    with patch.dict(os.environ, HYBRID_SEARCH=str(args.hybrid)), local_runtime() as rt:
        result = evaluate(rt, semantic=args.provider == "sentence-transformers")
        print(
            json.dumps(
                {"provider": args.provider, "hybrid": args.hybrid, **result}, indent=2
            )
        )


if __name__ == "__main__":
    main()
