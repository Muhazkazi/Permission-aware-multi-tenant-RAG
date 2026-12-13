"""Optional keyword ranking over the exact same visible points as dense search."""

from collections import defaultdict

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.principal import AuthenticatedPrincipal
from app.db.models import Document, DocumentChunk
from app.db.models.document import DocumentStatus
from app.schemas.retrieval import SearchHit, SearchRequest
from app.services.document_service import ReadyDocument, _document_access_condition
from app.services.llm import terms
from app.services.vector_store import VectorStore


def hybrid_candidates(
    db: Session,
    store: VectorStore,
    principal: AuthenticatedPrincipal,
    documents: list[ReadyDocument],
    vector: list[float],
    request: SearchRequest,
) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    scope = store.search_scope(principal, documents)
    if scope is None:
        return [], []
    limit = request.top_k * 2
    dense = [(str(p.id), p.score) for p in store.dense(scope, vector, limit)]
    words = sorted(terms(request.query), key=lambda s: (-len(s), s))[:12]
    if not words:
        return dense, []

    # Score in SQL, never transfer text for ranking. Include the SQL grant
    # predicate as well as the scoped Qdrant IDs in each bounded page.
    score = sum(
        case((DocumentChunk.chunk_text.icontains(w, autoescape=True), 1), else_=0)
        for w in words
    ).label("matches")
    stmt = (
        select(DocumentChunk.qdrant_point_id, score)
        .join(DocumentChunk.document)
        .where(
            DocumentChunk.tenant_id == principal.tenant_id,
            Document.tenant_id == principal.tenant_id,
            Document.id.in_([doc.id for doc in documents]),
            Document.status == DocumentStatus.READY,
            _document_access_condition(principal),
        )
        .order_by(score.desc(), DocumentChunk.qdrant_point_id)
        .limit(limit)
    )
    keyword = []
    offset = None
    while True:
        page, offset = store.client.scroll(
            store.collection,
            scroll_filter=scope,
            limit=256,
            offset=offset,
            with_payload=False,
            with_vectors=False,
        )
        ids = [str(point.id) for point in page]
        if ids:
            rows = db.execute(stmt.where(DocumentChunk.qdrant_point_id.in_(ids)))
            keyword.extend((pid, n / len(words)) for pid, n in rows if n)
            keyword.sort(key=lambda pair: (-pair[1], pair[0]))
            del keyword[limit:]
        if offset is None:
            return dense, keyword


def fuse(branches: list[list[SearchHit]], limit: int) -> list[SearchHit]:
    """Reciprocal rank fusion accepts only independently verified hits."""
    scores = defaultdict(float)
    hits = {}
    for branch in branches:
        for rank, hit in enumerate(branch, 1):
            hits[hit.chunk_id] = hit
            scores[hit.chunk_id] += 1 / (60 + rank)
    return [
        hits[cid].model_copy(update={"score": scores[cid]})
        for cid in sorted(hits, key=scores.get, reverse=True)[:limit]
    ]
