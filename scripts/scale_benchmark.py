"""Measure retrieval stages against disposable SQL and an isolated Qdrant collection."""

import argparse
import json
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from functools import wraps
from hashlib import sha256
from math import ceil
from time import perf_counter_ns
from unittest.mock import patch
from uuid import uuid4

from qdrant_client import QdrantClient, models

from app.db.models import Document, DocumentChunk
from app.services import retrieval
from app.services.document_acl import change_read_grant
from app.services.vector_store import VectorStore
from scripts.demo_runtime import local_runtime
from scripts.run_benchmarks import markdown, percentiles
from scripts.seed_demo import credentials, identities, stable_id

DIMENSION = 384
TOP_K = 5
SENTINEL = "quasar vermilion ledger"
QUERIES = (
    "inventory forecast",
    "regional stock",
    "quarterly warehouse",
    "stock review",
)


@contextmanager
def scale_runtime(server_url):
    client = (
        QdrantClient(url=server_url, timeout=30)
        if server_url
        else QdrantClient(":memory:", force_disable_check_same_thread=True)
    )
    name = "rag_scale_" + uuid4().hex
    with ExitStack() as resources:
        resources.callback(client.close)
        # Acquire ownership by creating a new collection. Never adopt or drop
        # an existing collection if creation fails.
        if not client.create_collection(
            name,
            vectors_config=models.VectorParams(
                size=DIMENSION, distance=models.Distance.COSINE
            ),
        ):
            raise RuntimeError("Could not create the benchmark collection.")
        resources.callback(client.delete_collection, name)
        with local_runtime(store=VectorStore(client, name, DIMENSION)) as rt:
            yield rt


def build_corpus(rt, count):
    """One revocable chunk, then balanced access groups of up to 20 chunks/doc."""
    for company in ("acme", "globex"):
        identities(rt, company)
    groups = (
        ("acme", "public"),
        ("acme", "internal"),
        ("acme", "confidential"),
        ("globex", "public"),
    )
    docs = max(4, ceil((count - 1) / 20))
    size, remainder = divmod(count - 1, docs)
    visible = set()
    with rt.sessions.begin() as session:
        for index in range(docs + 1):
            company, level = (
                groups[(index - 1) % len(groups)] if index else ("acme", "confidential")
            )
            doc = Document(
                id=stable_id("scale", f"doc/{index}"),
                tenant_id=stable_id(company, "tenant"),
                owner_user_id=stable_id(company, "user/admin"),
                name=f"report-{index}.txt",
                storage_key=f"scale/{index}",
                content_type="text/plain",
                classification=level,
            )
            session.add(doc)
            session.flush()
            chunks = []
            for part in range(size + (index <= remainder) if index else 1):
                topic = QUERIES[(index + part) % len(QUERIES)]
                content = f"{topic} region {index} batch {part}" if index else SENTINEL
                cid = stable_id("scale", f"chunk/{index}/{part}")
                chunks.append(
                    DocumentChunk(
                        id=cid,
                        document_id=doc.id,
                        tenant_id=doc.tenant_id,
                        chunk_index=part,
                        qdrant_point_id=cid,
                        chunk_text=content,
                        content_hash=sha256(content.encode()).hexdigest(),
                        token_count=len(content.split()),
                    )
                )
            session.add_all(chunks)
            session.flush()
            rt.store.upsert_document(doc, chunks, rt.encoder)
            if company == "acme" and level in {"public", "internal"}:
                visible.add(doc.id)
    if rt.store.client.count(rt.store.collection, exact=True).count != count:
        raise RuntimeError("Indexed corpus size mismatch.")
    return visible, docs + 1


def measure(rt, headers, visible, samples):
    times = defaultdict(list)

    def timed(label, call):
        @wraps(call)
        def measured(*args, **kwargs):
            start = perf_counter_ns()
            value = call(*args, **kwargs)
            times[label].append((perf_counter_ns() - start) / 1e6)
            return value

        return measured

    raw = timed("unfiltered_search_ms", rt.store.client.query_points)
    post = timed("full_request_ms", rt.api.post)
    with ExitStack() as patches:
        for module, name, label in (
            (retrieval, "list_accessible_documents", "sql_allowlist_ms"),
            (rt.store, "search", "filtered_search_ms"),
            (retrieval, "verify_hits", "second_check_ms"),
        ):
            patches.enter_context(
                patch.object(module, name, timed(label, getattr(module, name)))
            )
        for i in range(samples + len(QUERIES)):
            if i == len(QUERIES):
                times.clear()  # discard one warmup of every query
            query = QUERIES[i % len(QUERIES)]
            vector = rt.encoder.embed(query)
            for step in ("raw", "full") if i % 2 else ("full", "raw"):
                if step == "raw":
                    points = raw(
                        rt.store.collection,
                        query=vector,
                        limit=TOP_K,
                        with_payload=False,
                    ).points
                    if len(points) != TOP_K:
                        raise RuntimeError("Missing raw search results.")
                else:
                    res = post(
                        "/retrieval/search",
                        headers=headers,
                        json={"query": query, "top_k": TOP_K},
                    )
                    res.raise_for_status()
                    hits = res.json()
                    if not hits or any(
                        hit["document_id"] not in visible for hit in hits
                    ):
                        raise RuntimeError(
                            "Full request failed its visibility control."
                        )
    if len(times) != 5 or any(len(t) != samples for t in times.values()):
        raise RuntimeError("Incomplete stage timing.")
    return {label: percentiles(values) for label, values in times.items()}


def revocation(rt, headers, visible):
    target = stable_id("scale", "doc/0")
    grant = dict(
        tenant_id=stable_id("acme", "tenant"),
        document_id=target,
        user_id=stable_id("acme", "user/employee"),
    )

    def first():
        response = rt.api.post(
            "/retrieval/search", headers=headers, json={"query": SENTINEL, "top_k": 1}
        )
        received = perf_counter_ns()
        response.raise_for_status()
        (hit,) = response.json()
        return hit, received

    with rt.sessions() as session:
        change_read_grant(session, rt.store, **grant, grant=True)
        if first()[0]["document_id"] != target:
            raise RuntimeError("Granted document did not rank first.")
        start = perf_counter_ns()
        change_read_grant(session, rt.store, **grant, grant=False)
        hit, received = first()
        if hit["document_id"] not in visible or SENTINEL in hit["chunk_text"]:
            raise RuntimeError("First post-revocation request failed.")
    return round((received - start) / 1e6, 3)


def run(chunks=5000, samples=100, server_url=None):
    if chunks < 5 or samples < 1:
        raise ValueError("At least 5 chunks and 1 sample are required.")
    with scale_runtime(server_url) as rt:
        visible, documents = build_corpus(rt, chunks)
        login = rt.api.post("/auth/login", json=credentials(rt, "acme", "employee"))
        login.raise_for_status()
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        info = rt.store.client.get_collection(rt.store.collection)
        return {
            "vector_backend": (
                f"Qdrant server {rt.store.client.info().version} (HTTP)"
                if server_url
                else "Qdrant local (in-memory)"
            ),
            "sql_backend": "temporary SQLite file",
            "http_backend": "FastAPI TestClient",
            "documents": documents,
            "chunks": chunks,
            "visible_documents": len(visible),
            "indexed_vectors_at_start": info.indexed_vectors_count,
            "samples_per_stage": samples,
            **measure(rt, headers, visible, samples),
            "revoke_to_first_blocked_response_ms": revocation(rt, headers, visible),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunks", type=int, default=5000)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--qdrant-url", help="Qdrant HTTP URL (default: local memory)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    if args.chunks < 5 or args.samples < 1:
        parser.error("At least 5 chunks and 1 sample are required.")
    result = run(args.chunks, args.samples, args.qdrant_url)
    print(json.dumps(result, indent=2) if args.format == "json" else markdown(result))


if __name__ == "__main__":
    main()
