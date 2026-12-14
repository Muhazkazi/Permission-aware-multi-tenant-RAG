"""Authenticated ACL-filtered search, with SQL content hydration and auditing."""

import json
import logging
from hashlib import sha256
from uuid import UUID

from sqlalchemy.orm import Session

from app.core import telemetry
from app.core.config import get_settings
from app.core.principal import AuthenticatedPrincipal
from app.db.models import RetainedQuery, RetrievalAuditLog, SecurityAlert
from app.schemas.retrieval import SearchHit, SearchRequest
from app.services.document_service import search_page
from app.services.embeddings import Embeddings
from app.services.hybrid import fuse, hybrid_candidates
from app.services.retrieval_verification import verify_hits
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)
PAGE_SIZE = 2048


class RetrievalError(RuntimeError):
    """Retrieval or its audit could not be completed."""


def _log_point_id(point_id: str) -> str:
    # Qdrant IDs are UUIDs or unsigned integers. Fingerprint unexpected input
    # so a faulty vector backend cannot inject arbitrary text into the alert.
    if len(point_id) <= 20 and point_id.isascii() and point_id.isdecimal():
        return point_id
    try:
        return str(UUID(point_id))
    except ValueError:
        return "sha256:" + sha256(point_id.encode()).hexdigest()


def retrieve(
    request: SearchRequest,
    principal: AuthenticatedPrincipal,
    session: Session,
    store: VectorStore,
    encoder: Embeddings,
    *,
    action: str = "retrieval.search",
    model: str | None = None,
) -> tuple[str, list[SearchHit]]:
    # Keep only scalar identity across rollback, which expires ORM instances.
    tenant_id, user_id = principal.tenant_id, principal.user.id
    roles = {role.id for role in principal.roles}
    drops = []
    request_id = telemetry.request_id()
    details = {"action": action, "model": model, "dropped_count": 0}
    audit_fields = {
        "id": request_id,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "details_json": details,
        "query_hash": sha256(request.query.encode()).hexdigest(),
    }

    def log_error(event: str, **fields) -> None:
        logger.error(
            json.dumps(
                {
                    "event": event,
                    "request_id": request_id,
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    **fields,
                }
            )
        )

    def report_drop(reason: str, point_id: str, chunk_id: str | None) -> None:
        drops.append((reason, _log_point_id(point_id), chunk_id))
        details["dropped_count"] += 1
        log_error(
            "retrieval_hit_dropped",
            reason=reason,
            point_id=_log_point_id(point_id),
            chunk_id=chunk_id,
        )

    def persist_evidence():
        # Flush the parent first. The expiring copy and all evidence share
        # the same mandatory commit, including on the error path.
        session.flush()
        session.add(
            RetainedQuery(
                request_id=request_id,
                tenant_id=tenant_id,
                user_id=user_id,
                content=request.query,
            )
        )
        session.add_all(
            SecurityAlert(
                tenant_id=tenant_id,
                user_id=user_id,
                request_id=request_id,
                reason=reason,
                point_id=point_id,
                chunk_id=chunk_id,
            )
            for reason, point_id, chunk_id in drops
        )

    stage = "search"
    try:
        with telemetry.stage("embedding"):
            store = store.active(session)
            encoder = store.encoder(encoder)
            query = encoder.embed(request.query)
        hybrid = get_settings().hybrid_search
        dense, keyword = [], []
        cursor = None
        while True:
            with telemetry.stage("scope"):
                documents, cursor = search_page(session, principal, cursor, PAGE_SIZE)
            if not documents:
                break
            with telemetry.stage("ranking"):
                if hybrid:
                    vectors, words = hybrid_candidates(
                        session, store, principal, documents, query, request
                    )
                    dense.extend(vectors)
                    keyword.extend(words)
                else:
                    dense.extend(
                        (str(point.id), point.score)
                        for point in store.search(
                            principal, documents, query, request.top_k
                        )
                    )
            if cursor is None:
                break

        # Keep all page winners for the independent check. Even a forged point
        # below the global cutoff must trigger a drop and a durable alert.
        ranked = list(dict(dense + keyword).items())
        stage = "verification"
        # End the read-only auth/allowlist snapshot, including on REPEATABLE READ.
        with telemetry.stage("verification"):
            session.rollback()
            session.begin()
            verified = verify_hits(
                session, tenant_id, user_id, roles, ranked, report_drop
            )

            def winners(branch, limit):
                ordered = sorted(branch, key=lambda pair: pair[1], reverse=True)
                return [verified[pid] for pid, _ in ordered if pid in verified][:limit]

            if hybrid:
                hits = fuse(
                    [winners(branch, request.top_k * 2) for branch in (dense, keyword)],
                    request.top_k,
                )
            else:
                hits = winners(dense, request.top_k)
        stage = "audit"
        with telemetry.stage("audit"):
            details["documents"] = {
                doc_id: [h.chunk_id for h in hits if h.document_id == doc_id]
                for doc_id in {h.document_id for h in hits}
            }
            session.add(
                RetrievalAuditLog(
                    **audit_fields,
                    outcome="success" if hits else "no_results",
                    retrieved_chunk_ids=[h.chunk_id for h in hits],
                )
            )
            persist_evidence()
            session.commit()
        return request_id, hits
    except Exception as error:
        log_error("retrieval_failed", reason=stage, error_type=type(error).__name__)
        try:
            session.rollback()
            details.pop("documents", None)
            session.add(
                RetrievalAuditLog(
                    **audit_fields, outcome="error", retrieved_chunk_ids=[]
                )
            )
            persist_evidence()
            session.commit()
        except Exception as audit_error:
            log_error(
                "retrieval_failed",
                reason="error_audit",
                error_type=type(audit_error).__name__,
            )
            # The request dependency closes the failed session on exit.
        raise RetrievalError from None
