"""Phase 11 disposable, synthetic MySQL / Qdrant HTTP load and ACL size probes."""

import argparse
import asyncio
import json
import logging
import time
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from functools import wraps
from hashlib import sha256
from threading import Thread, local
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import httpx
import uvicorn
from qdrant_client import models as m
from sqlalchemy import func, insert, select
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.tokens import create_access_token
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentUserPermission,
    LoginSession,
    SecurityAlert,
    Tenant,
    User,
)
from app.db.session import get_session_factory
from app.services import retrieval
from app.services.auth_sessions import now
from app.services.document_acl import change_read_grant
from app.services.embeddings import get_embeddings
from app.services.vector_store import get_vector_store
from scripts.run_benchmarks import percentiles

SIZES = (1, 10, 100, 500, 1000, 5000, 10000)
TOPICS = ("inventory forecast", "stock review", "regional logistics", "supply plan")
TARGET = "quasar vermilion ledger"


def key(*parts):
    return str(uuid5(NAMESPACE_URL, "rag_load/" + "/".join(map(str, parts))))


def guard(settings, wide):
    name = "rag_load_wide" if wide else "rag_load"
    url = make_url(settings.database_url or "sqlite://")
    if not (
        settings.app_env == "loadtest"
        and url.get_backend_name() == "mysql"
        and url.database == name
        and url.host == "mysql"
        and settings.qdrant_collection_name == name + "_chunks"
        and settings.qdrant_url == "http://qdrant:6333"
        and settings.embedding_provider == "local"
        and settings.embedding_dimension == 384
        and not settings.hybrid_search
    ):
        raise ValueError("Use the isolated load-test Compose project.")


def seed(sessions, store, wide):
    with sessions() as db:
        if db.scalar(select(Tenant.id).limit(1)) or store.client.collection_exists(
            store.collection
        ):
            raise ValueError("Refusing to seed a nonempty target.")
    store.ensure_collection()
    users = len(SIZES) + 1 if wide else 50
    documents = 10000 if wide else 1000
    encoder = get_embeddings()
    for t in range(1 if wide else 10):
        tid = key(t)
        owner = key(t, "user", users - 1)
        with sessions.begin() as db:
            db.execute(insert(Tenant), [dict(id=tid, slug=tid, name=tid)])
            db.execute(
                insert(User),
                [
                    dict(
                        id=key(t, "user", i),
                        tenant_id=tid,
                        email=f"user{i}@example.test",
                        password_hash="unused",
                    )
                    for i in range(users)
                ],
            )
            db.execute(
                insert(LoginSession),
                [
                    dict(
                        id=key(t, "session", i),
                        tenant_id=tid,
                        user_id=key(t, "user", i),
                        csrf_hash="0" * 64,
                        expires_at=now() + timedelta(hours=12),
                    )
                    for i in range(users)
                ],
            )
        for start in range(0, documents, 100):
            docs, grants, chunks, points = [], [], [], []
            for d in range(start, start + 100):
                did = key(t, "doc", d)
                level = "confidential" if wide or d >= 800 else "public"
                docs.append(
                    dict(
                        id=did,
                        tenant_id=tid,
                        owner_user_id=owner,
                        classification=level,
                        storage_key=f"scale/{d}",
                        name=f"{d}.txt",
                    )
                )
                readers = [owner]
                if wide:
                    for i, limit in enumerate(SIZES):
                        if d < limit:
                            uid = key(t, "user", i)
                            readers.append(uid)
                            grants.append(
                                dict(
                                    tenant_id=tid,
                                    document_id=did,
                                    user_id=uid,
                                    permission="read",
                                )
                            )
                for part in range(1 if wide else 10):
                    cid = key(t, d, part)
                    content = (
                        TARGET
                        if d == 999 and not wide
                        else f"{TOPICS[(d + part) % 4]} area {d} lot {part}"
                    )
                    chunks.append(
                        dict(
                            id=cid,
                            tenant_id=tid,
                            document_id=did,
                            chunk_index=part,
                            qdrant_point_id=cid,
                            chunk_text=content,
                            token_count=len(content.split()),
                            content_hash=sha256(content.encode()).hexdigest(),
                        )
                    )
                    points.append(
                        m.PointStruct(
                            id=cid,
                            vector=encoder.embed(content),
                            payload={
                                "status": "ready",
                                "tenant_id": tid,
                                "document_id": did,
                                "chunk_id": cid,
                                "chunk_index": part,
                                "classification": level,
                                "user_acl_version": 2,
                                "allowed_users": readers,
                                "allowed_roles": [],
                            },
                        )
                    )
            with sessions.begin() as db:
                db.execute(insert(Document), docs)
                if grants:
                    db.execute(insert(DocumentUserPermission), grants)
                db.execute(insert(DocumentChunk), chunks)
            store.client.upsert(store.collection, points, wait=True)
        print("Seeded company", t + 1, flush=True)


def token(t, i):
    return create_access_token(
        user_id=key(t, "user", i), tenant_id=key(t), session_id=key(t, "session", i)
    )


def validate(hits, allowed, count):
    if len(hits) != count or any(h["document_id"] not in allowed for h in hits):
        raise RuntimeError("Missing or forbidden retrieval result.")


@contextmanager
def server(store, timings):
    from app.main import app

    # The route is synchronous. Accumulate page timings on its worker thread
    # and record exactly one observation per stage per completed request.
    totals = local()

    def timed(label, call):
        @wraps(call)
        def wrapped(*args, **kwargs):
            start = time.perf_counter()
            value = call(*args, **kwargs)
            if not hasattr(totals, "request"):
                totals.request = defaultdict(float)
            totals.request[label] += (time.perf_counter() - start) * 1000
            if label == "verification":
                for stage, duration in totals.request.items():
                    timings[stage].append(duration)
                del totals.request
            return value

        return wrapped

    with ExitStack() as stack:
        for obj, attr, label in (
            (
                retrieval,
                "search_page"
                if hasattr(retrieval, "search_page")
                else "list_accessible_documents",
                "sql",
            ),
            (store, "search", "vector"),
            (retrieval, "verify_hits", "verification"),
        ):
            stack.enter_context(
                patch.object(obj, attr, timed(label, getattr(obj, attr)))
            )
        http = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=8111, access_log=False, log_level="warning"
            )
        )
        thread = Thread(target=http.run, daemon=True)
        thread.start()
        while not http.started:
            if not thread.is_alive():
                raise RuntimeError("HTTP server failed.")
            time.sleep(0.02)
        try:
            yield
        finally:
            http.should_exit = True
            thread.join(10)


async def request(api, bearer, query, limit=5):
    return await api.post(
        "/retrieval/search",
        headers={"Authorization": "Bearer " + bearer},
        json={"query": query, "top_k": limit},
    )


async def revoke(api, sessions, store, allowed, bearer):
    target = key(0, "doc", 999)
    with sessions() as db:

        def grant(value):
            change_read_grant(
                db,
                store,
                tenant_id=key(0),
                document_id=target,
                user_id=key(0, "user", 0),
                grant=value,
            )

        grant(True)
        try:
            validate(
                (await request(api, bearer, TARGET, 1)).raise_for_status().json(),
                {target},
                1,
            )
        finally:
            start = time.perf_counter()
            grant(False)
        result = await request(api, bearer, TARGET, 1)
        duration = (time.perf_counter() - start) * 1000
        validate(result.raise_for_status().json(), allowed, 1)
        return round(duration, 3)


async def measure(api, sessions, store, timings, wide, samples):
    tokens = (
        [token(i % 10, i // 10) for i in range(500)]
        if not wide
        else [token(0, i) for i in range(len(SIZES))]
    )
    public = [{key(t, "doc", i) for i in range(800)} for t in range(10)]
    owned = [
        ids | {key(t, "doc", i) for i in range(800, 1000)}
        for t, ids in enumerate(public)
    ]
    for index, level in enumerate(SIZES if wide else (1, 10, 50)):
        clients = 1 if wide else level
        scope = {key(0, "doc", d) for d in range(level)} if wide else None
        latencies = []
        errors = []

        async def once(i):
            user = index if wide else i % 500
            allowed = scope if wide else (owned if user >= 490 else public)[user % 10]
            start = time.perf_counter()
            try:
                result = await request(api, tokens[user], TOPICS[i % 4])
            except httpx.HTTPError:
                errors.append(0)
                return
            finally:
                latencies.append((time.perf_counter() - start) * 1000)
            if result.status_code != 200:
                errors.append(result.status_code)
                return
            validate(result.json(), allowed, min(5, level) if wide else 5)

        await asyncio.gather(*(once(i) for i in range(max(4, clients))))
        if errors:
            raise RuntimeError("Warmup failed.")
        timings.clear()
        latencies.clear()

        async def lane(start):
            for i in range(start, samples, clients):
                await once(i)

        await asyncio.gather(*(lane(i) for i in range(clients)))
        row = {
            "concurrency": clients,
            "samples": len(latencies),
            "errors": len(errors),
            "http_ms": percentiles(latencies),
            "stages_ms": {
                label: percentiles(values) for label, values in timings.items()
            },
        }
        if wide:
            row["allowed"] = level
        else:
            row["revoke_ms"] = await revoke(api, sessions, store, public[0], tokens[0])
        with sessions() as db:
            if db.scalar(select(SecurityAlert.id).limit(1)):
                raise RuntimeError("Security violation during benchmark.")
        print(json.dumps(row), flush=True)
        if errors:
            raise RuntimeError("HTTP failures during load test.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()
    guard(get_settings(), args.wide)
    sessions = get_session_factory()
    store = get_vector_store()
    if args.seed:
        seed(sessions, store, args.wide)
        return
    samples = args.samples or (20 if args.wide else 500)
    if samples < (1 if args.wide else 50):
        parser.error("Insufficient requests for the concurrency level.")
    with sessions() as db:
        counts = [
            db.scalar(select(func.count()).select_from(table))
            for table in (Tenant, User, Document, DocumentChunk)
        ]
    if counts != ([1, 8, 10000, 10000] if args.wide else [10, 500, 10000, 100000]):
        raise RuntimeError("Unexpected SQL corpus.")
    if store.client.count(store.collection, exact=True).count != counts[-1]:
        raise RuntimeError("Unexpected Qdrant corpus.")
    print(
        json.dumps(
            {
                "counts": counts,
                "indexed": store.client.get_collection(
                    store.collection
                ).indexed_vectors_count,
            }
        ),
        flush=True,
    )
    timings = defaultdict(list)

    async def run():
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8111",
            trust_env=False,
            timeout=60,
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=50),
        ) as api:
            await measure(api, sessions, store, timings, args.wide, samples)

    with server(store, timings):
        asyncio.run(run())


if __name__ == "__main__":
    logging.getLogger("uvicorn.telemetry").disabled = True
    logging.getLogger("uvicorn.access").disabled = True
    main()
