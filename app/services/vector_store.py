"""Qdrant stores vectors and authorization snapshots. Content stays in SQL."""

from collections.abc import Callable
from functools import lru_cache
from threading import Lock

from qdrant_client import QdrantClient
from qdrant_client import models as m
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.core.config import get_settings
from app.core.principal import AuthenticatedPrincipal
from app.db.models import Document, DocumentChunk, VectorIndex
from app.db.models.document import DocumentStatus
from app.services import minilm
from app.services.document_service import ReadyDocument
from app.services.embeddings import Embeddings, semantic_embeddings


def equals(key: str, value: str) -> m.FieldCondition:
    return m.FieldCondition(key=key, match=m.MatchValue(value=value))


def document_filter(tenant_id: str, document_id: str) -> m.Filter:
    if not tenant_id.strip() or not document_id.strip():
        raise ValueError("A tenant and document are required.")
    return m.Filter(
        must=[equals("tenant_id", tenant_id), equals("document_id", document_id)]
    )


def acl_payload(doc: Document) -> dict:
    users = {
        grant.user_id
        for grant in doc.user_permissions
        if grant.tenant_id == doc.tenant_id and grant.permission == "read"
    }
    if doc.classification == Classification.CONFIDENTIAL:
        users.add(doc.owner_user_id)
    return {
        "allowed_roles": sorted(
            {
                p.role_id
                for p in doc.permissions
                if p.tenant_id == doc.tenant_id and p.permission == "read"
            }
        ),
        "allowed_users": sorted(users),
        "user_acl_version": 2,
        "classification": Classification(doc.classification).value,
    }


class VectorStore:
    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        dimension: int,
        *,
        semantic: bool = False,
    ):
        self.client = client
        self.collection = collection
        self.dimension = dimension
        self.semantic = semantic
        self._lock = Lock()
        self._ready = False

    def active(self, db: Session, *, writing: bool = False) -> "VectorStore":
        """Pin one physical collection for the operation, even across a cutover."""
        stmt = select(VectorIndex).where(VectorIndex.id == 1)
        if writing:
            # A locking read sees the latest pointer even on MySQL REPEATABLE READ.
            stmt = stmt.with_for_update(read=True)
        state = db.scalar(stmt.execution_options(populate_existing=True))
        if state is None:
            return self
        if state.base != self.collection or state.revision != minilm.REVISION:
            raise ValueError("Vector index configuration mismatch.")
        return self._published(state.active) if state.active else self

    @lru_cache(maxsize=8)
    def _published(self, name: str) -> "VectorStore":
        return VectorStore(self.client, name, minilm.DIMENSION, semantic=True)

    def encoder(self, default: Embeddings) -> Embeddings:
        return semantic_embeddings() if self.semantic else default

    def ensure_collection(self) -> None:
        with self._lock:
            if self._ready:
                return
            if not self.client.collection_exists(self.collection):
                if self.semantic:
                    raise ValueError("Published vector collection missing.")
                try:
                    self.client.create_collection(
                        self.collection,
                        vectors_config=m.VectorParams(
                            size=self.dimension, distance=m.Distance.COSINE
                        ),
                    )
                except Exception:
                    if not self.client.collection_exists(self.collection):
                        raise
            info = self.client.get_collection(self.collection)
            params = info.config.params.vectors
            if not isinstance(params, m.VectorParams) or (
                params.size != self.dimension or params.distance != m.Distance.COSINE
            ):
                raise ValueError("Incompatible vector collection.")
            for key in (
                "tenant_id",
                "allowed_roles",
                "allowed_users",
                "document_id",
                "classification",
                "status",
            ):
                self.client.create_payload_index(
                    self.collection, key, m.PayloadSchemaType.KEYWORD, wait=True
                )
            self._ready = True

    def upsert_document(
        self,
        doc: Document,
        chunks: list[DocumentChunk],
        encoder: Embeddings,
        *,
        heartbeat: Callable[[], None] | None = None,
    ) -> None:
        if (
            not doc.tenant_id
            or not doc.tenant_id.strip()
            or not doc.id
            or not doc.id.strip()
        ):
            raise ValueError("Missing document scope.")
        if any(c.tenant_id != doc.tenant_id or c.document_id != doc.id for c in chunks):
            raise ValueError("Invalid chunk scope.")
        self.ensure_collection()
        acl = acl_payload(doc)
        for start in range(0, len(chunks), 64):
            points = [
                m.PointStruct(
                    id=c.qdrant_point_id,
                    vector=encoder.embed(c.chunk_text or ""),
                    payload={
                        **acl,
                        "status": doc.status,
                        "tenant_id": doc.tenant_id,
                        "document_id": doc.id,
                        "chunk_id": c.id,
                        "chunk_index": c.chunk_index,
                    },
                )
                for c in chunks[start : start + 64]
            ]
            self.client.upsert(self.collection, points, wait=True)
            if heartbeat:
                heartbeat()

    def publish_document(self, doc: Document) -> None:
        """Publish only after all batches succeeded. SQL must also commit ready."""
        self.client.set_payload(
            self.collection,
            {"status": DocumentStatus.READY.value},
            document_filter(doc.tenant_id, doc.id),
            wait=True,
        )

    def sync_document_acl(self, doc: Document) -> None:
        self.ensure_collection()
        self.client.set_payload(
            self.collection,
            acl_payload(doc),
            document_filter(doc.tenant_id, doc.id),
            wait=True,
        )

    def documents_with_role(self, tenant_id: str, role_id: str) -> set[str]:
        """Find stale role IDs in this tenant before deleting an unused SQL role."""
        documents = set()
        if not self.client.collection_exists(self.collection):
            return documents
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection,
                scroll_filter=m.Filter(
                    must=[
                        equals("tenant_id", tenant_id),
                        equals("allowed_roles", role_id),
                    ]
                ),
                offset=offset,
                limit=128,
                with_payload=["document_id"],
                with_vectors=False,
            )
            documents.update(point.payload["document_id"] for point in points)
            if offset is None:
                return documents

    def delete_document(self, tenant_id: str, document_id: str) -> None:
        if not self.client.collection_exists(self.collection):
            return
        self.client.delete(
            self.collection, document_filter(tenant_id, document_id), wait=True
        )

    def search(
        self,
        principal: AuthenticatedPrincipal,
        documents: list[Document | ReadyDocument],
        query: list[float],
        limit: int,
    ):
        scope = self.search_scope(principal, documents)
        return self.dense(scope, query, limit) if scope else []

    def search_scope(
        self,
        principal: AuthenticatedPrincipal,
        documents: list[Document | ReadyDocument],
    ) -> m.Filter | None:
        documents = [
            doc
            for doc in documents
            if doc.tenant_id == principal.tenant_id
            and doc.status == DocumentStatus.READY
        ]
        if not documents:
            return None
        self.ensure_collection()
        tenant = principal.tenant_id
        user_match = equals("allowed_users", principal.user.id)
        access = [
            m.Filter(
                must=[user_match, equals("classification", Classification.CONFIDENTIAL)]
            ),
            # Legacy internal payloads listed the owner regardless of grants.
            # Only accept an explicit user match from the newer payload format.
            m.Filter(
                must=[
                    user_match,
                    equals("classification", Classification.INTERNAL),
                    m.FieldCondition(
                        key="user_acl_version", match=m.MatchValue(value=2)
                    ),
                ]
            ),
            equals("classification", Classification.PUBLIC),
        ]
        if principal.roles:
            access.append(equals("classification", Classification.INTERNAL))
            access.append(
                m.FieldCondition(
                    key="allowed_roles",
                    match=m.MatchAny(any=[role.id for role in principal.roles]),
                )
            )
        # SQL authorizes the candidate documents. Repair missing grants in the
        # vector snapshot before querying so a newly granted reader sees them.
        # The document allowlist also excludes revoked grants and orphan points.
        candidates = [
            equals("tenant_id", tenant),
            m.FieldCondition(
                key="document_id", match=m.MatchAny(any=[doc.id for doc in documents])
            ),
        ]
        ready = equals("status", DocumentStatus.READY.value)
        # Upgrade legacy points lacking a status only for SQL-ready documents.
        # An explicitly non-ready point is never promoted by a read.
        missing = m.IsEmptyCondition(is_empty=m.PayloadField(key="status"))
        drift_filter = m.Filter(
            should=[missing, m.Filter(must=[ready], must_not=[m.Filter(should=access)])]
        )
        # Read identifiers only. A single stale ACL must not cause a write
        # and both grant lookups for every visible document in the page.
        repairs = set()
        offset = None
        while True:
            drift, offset = self.client.scroll(
                self.collection,
                scroll_filter=m.Filter(must=[*candidates, drift_filter]),
                offset=offset,
                limit=64,
                with_payload=["document_id"],
                with_vectors=False,
            )
            repairs.update(point.payload["document_id"] for point in drift)
            if offset is None:
                break
        if repairs:
            for doc in documents:
                if doc.id not in repairs:
                    continue
                selector = document_filter(tenant, doc.id)
                selector.must.append(drift_filter)
                source = doc.for_repair() if isinstance(doc, ReadyDocument) else doc
                self.client.set_payload(
                    self.collection,
                    {**acl_payload(source), "status": "ready"},
                    selector,
                    wait=True,
                )
        return m.Filter(must=[*candidates, ready], should=access)

    def dense(self, scope: m.Filter, query: list[float], limit: int):
        return self.client.query_points(
            self.collection,
            query=query,
            query_filter=scope,
            limit=limit,
            with_payload=False,
        ).points


@lru_cache
def get_vector_store() -> VectorStore:
    settings = get_settings()
    return VectorStore(
        QdrantClient(url=settings.qdrant_url, check_compatibility=False),
        settings.qdrant_collection_name,
        settings.embedding_dimension,
    )
