from pydantic import BaseModel

from app.core.classification import Classification
from app.schemas.retrieval import SearchRequest


class RagRequest(SearchRequest):
    """Uses the same strict query and top_k contract as search."""


class Citation(BaseModel):
    document_id: str
    filename: str
    classification: Classification
    chunk_id: str
    chunk_index: int
    score: float


class CitedPassage(BaseModel):
    chunk_id: str
    quote: str
    claim: str | None = None


class RagResponse(BaseModel):
    request_id: str
    answer: str
    passages: list[CitedPassage]
    citations: list[Citation]
    model: str
    latency_ms: float
    retrieval_ms: float
    generation_ms: float
