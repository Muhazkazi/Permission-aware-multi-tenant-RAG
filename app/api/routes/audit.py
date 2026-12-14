"""Document retrieval history and audited CSV downloads."""

import csv
import io
import unicodedata
from datetime import date, datetime, time, timedelta
from itertools import islice
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, case, func, select

from app.api.routes.management import DB, Admin
from app.core.config import get_settings
from app.db.models import (
    Document,
    DocumentChunk,
    RetainedQuery,
    RetrievalAuditLog,
    User,
)
from app.services.auth_sessions import now
from app.services.management import admin_transaction

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditEntry(BaseModel):
    timestamp: datetime
    request_id: str
    user_id: str
    person: str
    action: str
    outcome: str
    chunk_ids: list[str]
    model: str | None
    query_text: str | None


def window(
    session: DB,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    start: date | None = None,
    end: date | None = None,
) -> tuple[datetime, datetime]:
    if start is None and end is None:
        now = session.scalar(select(func.current_timestamp()))
        return now - timedelta(days=days), now
    if not start or not end or start > end or start.year < 1000:
        raise HTTPException(422, "Choose a valid start and end date.")
    return datetime.combine(start, time.min), datetime.combine(end, time.max)


Window = Annotated[tuple[datetime, datetime], Depends(window)]


def entries(session, tenant, document_id, period):
    document_id = session.scalar(
        select(Document.id).where(
            Document.id == document_id, Document.tenant_id == tenant
        )
    )
    if document_id is None:
        raise HTTPException(404, "Document not found.")
    # Older entries identify chunks only. Never select chunk content.
    legacy_ids = set(
        session.scalars(
            select(DocumentChunk.id).where(
                DocumentChunk.document_id == document_id,
                DocumentChunk.tenant_id == tenant,
            )
        )
    )
    rows = (
        select(
            RetrievalAuditLog,
            User.email,
            case(
                (
                    RetrievalAuditLog.created_at
                    >= now() - timedelta(days=get_settings().query_retention_days),
                    func.coalesce(RetainedQuery.content, RetrievalAuditLog.query_text),
                )
            ),
        )
        .outerjoin(
            RetainedQuery,
            and_(
                RetainedQuery.request_id == RetrievalAuditLog.id,
                RetainedQuery.tenant_id == RetrievalAuditLog.tenant_id,
                RetainedQuery.user_id == RetrievalAuditLog.user_id,
            ),
        )
        .join(RetrievalAuditLog.user)
        .where(
            RetrievalAuditLog.tenant_id == tenant,
            User.tenant_id == tenant,
            RetrievalAuditLog.created_at.between(*period),
        )
        .order_by(RetrievalAuditLog.created_at.desc(), RetrievalAuditLog.id.desc())
    )
    for row, email, content in session.execute(rows.execution_options(yield_per=256)):
        details = row.details_json or {}
        if "documents" in details:
            chunks = details["documents"].get(document_id, [])
        else:
            chunks = [cid for cid in row.retrieved_chunk_ids if cid in legacy_ids]
        if chunks:
            yield AuditEntry(
                timestamp=row.created_at,
                request_id=row.id,
                user_id=row.user_id,
                person=email,
                action=details.get("action", "retrieval.search"),
                outcome=row.outcome,
                chunk_ids=chunks,
                model=details.get("model"),
                query_text=content,
            )


@router.get("/documents/{document_id}")
def document_access(
    document_id: str,
    principal: Admin,
    session: DB,
    period: Window,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[AuditEntry]:
    rows = entries(session, principal.tenant_id, document_id, period)
    return list(islice(rows, offset, offset + limit))


def spreadsheet_cell(value: str) -> str:
    # Treat leading controls, whitespace and invisible format characters as
    # ignorable when checking for formulas, including full-width variants.
    for char in unicodedata.normalize("NFKC", value):
        if char in "=+-@\t\r\n":
            return "'" + value
        if not char.isspace() and unicodedata.category(char) not in {"Cc", "Cf"}:
            break
    return value


@router.get("/documents/{document_id}/export.csv", response_class=Response)
def export_document_activity(
    document_id: str, principal: Admin, session: DB, period: Window
) -> Response:
    # Bound memory, never silently truncate, and commit the audit before sending bytes.
    with admin_transaction(session, principal) as scope:
        output = io.StringIO(newline="")
        writer = csv.writer(output, quoting=csv.QUOTE_ALL)
        writer.writerow(
            ["Time (UTC)", "Person", "Action", "Outcome", "Query", "Request ID"]
        )
        for row in entries(session, scope.tenant.id, document_id, period):
            writer.writerow(
                map(
                    spreadsheet_cell,
                    [
                        row.timestamp.isoformat(),
                        row.person,
                        row.action,
                        row.outcome,
                        row.query_text or "",
                        row.request_id,
                    ],
                )
            )
            if output.tell() > 16_000_000:
                raise HTTPException(413, "Choose a shorter date range.")
        scope.record("audit.document_export", document_id)
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="document-activity.csv"'},
    )
