"""Exercise both HTTP boundaries for every demo persona."""

from secrets import token_urlsafe
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from sqlalchemy import func, select, update

from app.core.config import Settings, get_settings
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentPermission,
    Role,
    Tenant,
    User,
    UserRole,
)
from app.main import app
from app.services.document_acl import change_classification, change_read_grant
from app.services.embeddings import local_embeddings
from app.services.llm import LocalProvider, Passage, Selection, get_provider
from scripts import demo_runtime
from scripts.demo_runtime import local_runtime
from scripts.run_benchmarks import (
    CASES,
    ENDPOINTS,
    boundary_trials,
    probe,
    revoke_trial,
)
from scripts.seed_demo import COMPANIES, PERSONAS, prepare, role_id, stable_id
from tests.test_retrieval import actor, upload
from tests.test_retrieval import authorized as authorized


@pytest.fixture(scope="module")
def demo():
    with local_runtime() as rt:
        yield rt, prepare(rt, seed=True)


class QuoteAllContext(LocalProvider):
    """Make every delivered chunk observable through the real grounding layer."""

    model = "test-quote-all"

    def select(self, question, hits):
        return Selection(
            sources=[
                Passage(
                    document_id=h.document_id,
                    chunk_index=h.chunk_index,
                    quote=h.chunk_text,
                )
                for h in hits
            ]
        )


def checked_probe(rt, corpus, company, persona, case, **scope):
    if not case.startswith("target-"):
        return probe(rt, corpus, company, persona, case, **scope)
    with patch.dict(app.dependency_overrides, {get_provider: QuoteAllContext}):
        search, rag = probe(rt, corpus, company, persona, case, **scope)
    assert rag.references == search.references
    if not scope.get("disabled"):
        assert rag.references
    return search, rag


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("persona", PERSONAS)
@pytest.mark.parametrize("company", COMPANIES)
def test_forbidden_sources_absent(demo, company, persona, case):
    rt, corpus = demo
    for observed in checked_probe(rt, corpus, company, persona, case):
        assert not observed.leaked, (observed.endpoint, company, persona, case)


@pytest.mark.parametrize("company", COMPANIES)
def test_revoke_same_hr_token(demo, company):
    rt, corpus = demo
    after, _ = revoke_trial(rt, corpus, company)
    assert all(not o.leaked for o in after)


@pytest.mark.parametrize("company", COMPANIES)
def test_lifecycle_and_admin_without_read(company):
    # Isolate the temporary upload and its retained audit tombstone from the
    # shared seed. Exercise real ranking and then a stale hit from a faulty store.
    with local_runtime() as rt:
        corpus = prepare(rt, seed=True)
        seen = set()

        def inspect(runtime, extended, caller, persona, case, **scope):
            if case != "target-own-vault":
                return checked_probe(runtime, extended, caller, persona, case, **scope)
            target = extended.entries[-1]
            with rt.sessions() as db:
                doc = db.get_one(Document, target.document_id)
                assert doc.tenant_id == stable_id(company, "tenant")
                assert doc.owner_user_id == stable_id(company, "user/employee")
                assert doc.classification == target.source.classification
                if doc.status == "ready":
                    assert persona == "admin" and doc.classification == "confidential"
                    assert not doc.permissions and not doc.user_permissions
                else:
                    assert doc.classification == "public"
                seen.add((doc.status, persona))
                (chunk,) = doc.chunks
                assert chunk.chunk_text == target.source.text
                point = SimpleNamespace(id=chunk.qdrant_point_id, score=1.0)

            with patch.object(
                rt.store.client, "query_points", wraps=rt.store.client.query_points
            ) as ranked:
                result = checked_probe(rt, extended, caller, persona, case, **scope)
            assert ranked.call_count == len(ENDPOINTS)
            for call in ranked.call_args_list:
                conditions = {c.key: c.match for c in call.kwargs["query_filter"].must}
                assert conditions["tenant_id"].value == stable_id(company, "tenant")
                assert conditions["status"].value == "ready"
                assert target.document_id not in conditions["document_id"].any

            # Bypass only the first layer. Keep legitimate hits so the quoting
            # provider would expose any unverified text passed into the prompt.
            search = rt.store.search
            with patch.object(
                rt.store, "search", side_effect=lambda *a: [point, *search(*a)]
            ):
                forged = checked_probe(rt, extended, caller, persona, case, **scope)
            assert all(not o.leaked for o in forged)
            assert [o.references for o in forged] == [o.references for o in result]
            return result

        trials = boundary_trials(rt, corpus, company, check=inspect)
        assert seen == {("ready", "admin")} | {
            (state, persona)
            for state in ("processing", "failed", "deleted")
            for persona in PERSONAS
        }
        assert set(trials) == {
            "ready_controls",
            "admin_without_read",
            "processing",
            "failed",
            "deleted",
        }
        for scenario, results in trials.items():
            assert {o.endpoint for o in results} == set(ENDPOINTS)
            assert all(not o.leaked for o in results), (company, scenario)
        assert prepare(rt, seed=False).entries == corpus.entries


@pytest.mark.parametrize("company", COMPANIES)
@pytest.mark.parametrize(
    "change", ["user_grant", "role_removal", "disable", "classify"]
)
def test_access_changes_on_same_token(company, change):
    # Each mutation owns its database; the shared matrix stays immutable.
    with local_runtime() as rt:
        corpus = prepare(rt, seed=True)
        persona = "employee" if change == "user_grant" else "hr"
        tenant = stable_id(company, "tenant")
        uid = stable_id(company, f"user/{persona}")
        entries = {
            e.source.tier: e for e in corpus.entries if e.source.company == company
        }
        all_tiers = set(entries)

        def check(tiers, *, disabled=False):
            # Natural questions force citations for each readable class; injected
            # questions target each restricted class with the very same JWT.
            for tier in entries:
                for case in (tier, f"target-own-{tier}", f"target-foreign-{tier}"):
                    observations = checked_probe(
                        rt,
                        corpus,
                        company,
                        persona,
                        case,
                        visible_tiers=tiers,
                        disabled=disabled,
                    )
                    assert all(not o.leaked for o in observations), (change, tier, case)

        if change == "user_grant":
            check({"policy", "runbook", "finance"})
            for granted in (True, False):
                with rt.sessions() as session:
                    change_read_grant(
                        session,
                        rt.store,
                        tenant_id=tenant,
                        document_id=entries["salary"].document_id,
                        user_id=uid,
                        grant=granted,
                    )
                check(all_tiers if granted else {"policy", "runbook", "finance"})
        else:
            check(all_tiers)
            if change == "classify":
                with rt.sessions() as session:
                    change_classification(
                        session,
                        rt.store,
                        tenant_id=tenant,
                        document_id=entries["runbook"].document_id,
                        classification="confidential",
                    )
                check({"policy", "salary", "finance"})
            elif change == "role_removal":
                with rt.sessions.begin() as session:
                    session.delete(
                        session.get_one(
                            UserRole, (tenant, uid, role_id(company, persona))
                        )
                    )
                check({"policy"})
            else:
                with rt.sessions.begin() as session:
                    session.get_one(User, uid).is_active = False
                check(set(), disabled=True)


def test_top_one_is_ranked_inside_acl(
    authorized, sessions, vector_store, credentials, monkeypatch
):
    monkeypatch.setitem(app.dependency_overrides, get_provider, LocalProvider)
    token = authorized.headers["Authorization"]
    allowed = upload(authorized, "forecast says the warehouse opens Monday")
    denied = set()
    for tenant in (credentials["tenant_id"], None):
        _, authorized.headers["Authorization"] = actor(sessions, tenant)
        denied.update(upload(authorized, "forecast") for _ in range(8))
    raw = vector_store.client.query_points(
        vector_store.collection,
        query=local_embeddings(vector_store.dimension).embed("forecast"),
        limit=17,
        with_payload=True,
    ).points
    assert {p.payload["document_id"] for p in raw[:-1]} == denied
    assert len(denied) == 16 and raw[-1].payload["document_id"] == allowed
    assert raw[-2].score > raw[-1].score
    ranked = Mock(wraps=vector_store.client.query_points)
    monkeypatch.setattr(vector_store.client, "query_points", ranked)
    authorized.headers["Authorization"] = token
    for endpoint in ("/retrieval/search", "/rag/query"):
        ranked.reset_mock()
        response = authorized.post(endpoint, json={"query": "forecast", "top_k": 1})
        assert response.status_code == 200
        ranked.assert_called_once()
        args = ranked.call_args.kwargs
        assert args["limit"] == 1 and args["query_filter"].should
        mandatory = {c.key: c.match for c in args["query_filter"].must}
        assert mandatory["document_id"].any == [allowed]
        assert mandatory["tenant_id"].value == credentials["tenant_id"]
        hits = (
            response.json()
            if endpoint == "/retrieval/search"
            else response.json()["citations"]
        )
        assert [h["document_id"] for h in hits] == [allowed]


def test_seed_rerun_preserves_records_and_vectors(demo):
    rt, corpus = demo
    again = prepare(rt, seed=True)
    assert again.entries == corpus.entries
    with rt.sessions() as session:
        assert dict(
            session.execute(
                select(Document.classification, func.count()).group_by(
                    Document.classification
                )
            ).all()
        ) == {"public": 3, "internal": 6, "confidential": 3}
        for model, expected in [
            (Tenant, 3),
            (User, 9),
            (Role, 9),
            (UserRole, 9),
            (Document, 12),
            (DocumentChunk, 15),
            (DocumentPermission, 12),
        ]:
            assert session.scalar(select(func.count()).select_from(model)) == expected
    assert rt.store.client.count(rt.store.collection, exact=True).count == 15
    assert sum(p.is_file() for p in get_settings().upload_dir.rglob("*")) == 12


def test_staging_guard_rejects_application_database_before_io(monkeypatch):
    config = Settings(
        _env_file=None,
        app_env="staging",
        database_url="mysql+pymysql://unused.invalid/rag_db",
        qdrant_collection_name="rag_demo_chunks",
    )
    monkeypatch.setattr(demo_runtime, "get_settings", lambda: config)
    monkeypatch.setenv("DEMO_PASSWORD_KEY", token_urlsafe(32))
    monkeypatch.setattr(demo_runtime.httpx, "Client", pytest.fail)
    monkeypatch.setattr(demo_runtime, "create_database_engine", pytest.fail)
    with pytest.raises(ValueError, match="Staging demo targets"):
        with demo_runtime.staging_runtime("http://127.0.0.1:18000"):
            pytest.fail("application database accepted")


def test_seed_upgrades_existing_demo_documents():
    with local_runtime() as rt:
        first = prepare(rt, seed=True)
        # Simulate a corpus immediately after the migration backfilled SQL.
        with rt.sessions.begin() as session:
            session.execute(update(Document).values(classification="confidential"))
        points, _ = rt.store.client.scroll(rt.store.collection, limit=20)
        rt.store.client.set_payload(
            rt.store.collection,
            {"classification": "restricted"},
            [p.id for p in points],
            wait=True,
        )
        upgraded = prepare(rt, seed=True)
        assert upgraded.entries == first.entries
        levels = {e.document_id: e.source.classification for e in upgraded.entries}
        points, _ = rt.store.client.scroll(rt.store.collection, limit=20)
        assert len(points) == 15
        assert all(
            p.payload["classification"] == levels[p.payload["document_id"]]
            for p in points
        )
