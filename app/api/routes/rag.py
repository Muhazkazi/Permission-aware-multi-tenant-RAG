from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_tenant_principal, get_verified_claims
from app.core.principal import AuthenticatedPrincipal
from app.core.telemetry import failed, stage
from app.core.tokens import AccessTokenClaims
from app.db.session import get_db_session
from app.schemas.rag import Citation, RagRequest, RagResponse
from app.services.embeddings import Embeddings, get_embeddings
from app.services.generation import generate_answer
from app.services.llm import HttpProvider, LocalProvider, Provider, get_provider
from app.services.quota import charge_query
from app.services.retrieval import RetrievalError, retrieve
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/query", response_model=RagResponse, response_model_exclude_none=True)
def query(
    request: RagRequest,
    response: Response,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_tenant_principal)],
    claims: Annotated[AccessTokenClaims, Depends(get_verified_claims)],
    session: Annotated[Session, Depends(get_db_session)],
    store: Annotated[VectorStore, Depends(get_vector_store)],
    encoder: Annotated[Embeddings, Depends(get_embeddings)],
    provider: Annotated[Provider | HttpProvider, Depends(get_provider)],
    accept: Annotated[str, Header()] = "application/json",
) -> RagResponse | StreamingResponse:
    """Accept application/x-ndjson for progress after audited retrieval."""
    start = perf_counter()
    with stage("admission"):
        charge_query(session, principal.tenant_id)
    if isinstance(provider, HttpProvider) and not principal.tenant.allow_external_ai:
        provider = LocalProvider()
    try:
        request_id, hits = retrieve(
            request,
            principal,
            session,
            store,
            encoder,
            action="rag.query",
            model=provider.model,
        )
    except RetrievalError:
        raise HTTPException(503, "Search is unavailable.") from None
    ready = perf_counter()

    def generate() -> RagResponse:
        try:
            with stage("generation"):
                answer, used, passages = generate_answer(
                    session, claims, request_id, provider, request.query, hits
                )
        except Exception:
            failed()
            raise HTTPException(503, "Answer generation is unavailable.") from None
        end = perf_counter()
        return RagResponse(
            request_id=request_id,
            answer=answer,
            passages=passages,
            model=provider.model,
            citations=[
                Citation(
                    document_id=h.document_id,
                    filename=h.document_name,
                    classification=h.classification,
                    chunk_id=h.chunk_id,
                    chunk_index=h.chunk_index,
                    score=h.score,
                )
                for h in used
            ],
            latency_ms=(end - start) * 1000,
            retrieval_ms=(ready - start) * 1000,
            generation_ms=(end - ready) * 1000,
        )

    def stream():
        yield '{"stage":"generating"}\n'
        try:
            yield generate().model_dump_json(exclude_none=True) + "\n"
        except HTTPException:
            # Headers have already been sent. Never expose provider errors.
            yield '{"error":"generation_failed"}\n'

    headers = {"Cache-Control": "no-store", "Vary": "Accept"}
    if accept == "application/x-ndjson" and hits:
        return StreamingResponse(stream(), media_type=accept, headers=headers)
    response.headers.update(headers)
    return generate()
