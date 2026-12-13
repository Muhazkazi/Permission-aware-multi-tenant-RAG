"""Company policy, fresh authorization per outbound attempt and usage persistence."""

from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.tokens import AccessTokenClaims
from app.db.models import AIUsage, Document, Tenant
from app.db.models.document import DocumentStatus
from app.services.auth_service import resolve_authenticated_principal
from app.services.document_service import _document_access_condition
from app.services.llm import HttpProvider, Usage, grounded_answer


@contextmanager
def permitted_attempt(db: Session, claims: AccessTokenClaims, hits):
    # Retrieval already committed. Serialize each outbound attempt with changes
    # to the company policy and permissions, releasing the lock during backoff.
    with db.begin():
        if db.get_bind().dialect.name == "sqlite":
            db.execute(
                update(Tenant)
                .where(Tenant.id == claims.tenant_id)
                .values(updated_at=Tenant.updated_at)
            )
        allowed = db.scalar(
            select(Tenant.allow_external_ai)
            .where(Tenant.id == claims.tenant_id, Tenant.is_active.is_(True))
            .with_for_update(read=True)
        )
        if not allowed or datetime.now(timezone.utc) >= claims.expires_at:
            raise PermissionError
        db.expire_all()
        caller = resolve_authenticated_principal(db, claims)
        submitted = {h.document_id for h in hits}
        current = set(
            db.scalars(
                select(Document.id).where(
                    Document.tenant_id == caller.tenant_id,
                    Document.status == DocumentStatus.READY,
                    Document.id.in_(submitted),
                    _document_access_condition(caller),
                )
            )
        )
        if current != submitted:
            raise PermissionError
        yield


def generate_answer(db, claims, request_id, provider, question, hits):
    usage = Usage()
    outcome = "error"
    try:
        result = grounded_answer(
            provider,
            question,
            hits,
            usage=usage,
            authorize=lambda: permitted_attempt(db, claims, hits),
        )
        outcome = "answered" if result[1] else "refused"
        return result
    finally:
        with db.begin():
            db.add(
                AIUsage(
                    id=request_id,
                    tenant_id=claims.tenant_id,
                    user_id=claims.subject,
                    model=provider.model,
                    external=isinstance(provider, HttpProvider),
                    outcome=outcome,
                    attempts=usage.attempts,
                    prompt_tokens=usage.prompt_tokens,
                    completion_tokens=usage.completion_tokens,
                    estimated=usage.estimated,
                )
            )
