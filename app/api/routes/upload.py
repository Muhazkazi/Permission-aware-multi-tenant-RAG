"""Authenticated raw-body upload. Bound the stream before processing it."""

import asyncio
from pathlib import PureWindowsPath
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_tenant_principal
from app.core.classification import Classification
from app.core.config import Settings, get_settings
from app.core.principal import AuthenticatedPrincipal
from app.core.telemetry import request_id, stage
from app.core.upload_events import correlation_id, upload_event
from app.db.session import get_db_session
from app.schemas.documents import DocumentResponse
from app.services import quota
from app.services.extraction import DOCX
from app.services.upload import queue_upload


class UploadRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def traced(request: Request):
            identifier = UUID(request_id()).hex
            token = correlation_id.set(identifier)
            try:
                response = await handle(request)
                response.headers["X-Correlation-ID"] = identifier
                upload_event("request", "completed", response.status_code)
                return response
            except HTTPException as error:
                error.headers = {
                    **(error.headers or {}),
                    "X-Correlation-ID": identifier,
                }
                upload_event("request", "rejected", error.status_code)
                raise
            except RequestValidationError:
                upload_event("validation", "rejected", 422)
                raise
            except Exception:
                upload_event("request", "failed")
                raise HTTPException(
                    500,
                    "Could not store the document.",
                    headers={"X-Correlation-ID": identifier},
                ) from None
            finally:
                correlation_id.reset(token)

        return traced


router = APIRouter(prefix="/documents", tags=["documents"], route_class=UploadRoute)
_MEDIA = {".txt": "text/plain", ".pdf": "application/pdf", ".docx": DOCX}


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in _MEDIA.values()
            },
        }
    },
)
async def upload_document(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_tenant_principal)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_filename: Annotated[str, Header(min_length=1, max_length=3060)],
    x_filename_encoding: Annotated[Literal["utf-8"] | None, Header()] = None,
    x_classification: Annotated[Classification, Header()] = Classification.CONFIDENTIAL,
) -> DocumentResponse:
    if x_filename_encoding:
        try:
            x_filename = unquote(x_filename, errors="strict")
        except UnicodeDecodeError:
            raise HTTPException(422, "Invalid filename.") from None
    filename = PureWindowsPath(x_filename)
    if (
        len(x_filename) > 255
        or filename.name != x_filename
        or ":" in x_filename
        or not x_filename.isprintable()
        or x_filename != x_filename.strip()
    ):
        raise HTTPException(422, "Invalid filename.")
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != _MEDIA.get(filename.suffix.lower()):
        raise HTTPException(415, "Expected a matching DOCX, PDF or TXT file type.")
    tid = principal.tenant_id
    operation = str(UUID(correlation_id.get()))

    def admit():
        # End the authentication read snapshot before locking counters.
        if session.in_transaction():
            session.get_transaction().commit()
        with session.begin():
            quota.reserve(session, tid, operation, settings)

    def heartbeat():
        with session.begin():
            item = quota.locked(session, tid, operation)
            quota.check(item, 1, "receiving")
            item.expires = quota.now() + quota.LEASE

    def cancel(untouched):
        with Session(session.get_bind()) as cleanup, cleanup.begin():
            quota.abandon(cleanup, tid, operation, settings, untouched=untouched)

    try:
        with stage("admission"):
            await run_in_threadpool(admit)
    except Exception:
        upload_event("admission", "rejected")
        raise
    untouched = True
    last = monotonic()
    try:
        upload_event("admission", "accepted")
        data = bytearray()
        try:
            async with asyncio.timeout(60):
                async for part in request.stream():
                    if len(data) + len(part) > settings.max_upload_bytes:
                        raise HTTPException(413, "Upload exceeds the size limit.")
                    data.extend(part)
                    if monotonic() - last > 20:
                        await run_in_threadpool(heartbeat)
                        last = monotonic()
        except TimeoutError:
            raise HTTPException(408, "Upload timed out.") from None
        if not data:
            raise HTTPException(422, "Empty file.")
        try:
            untouched = False
            return await run_in_threadpool(
                queue_upload,
                session,
                principal,
                settings,
                x_filename,
                media,
                bytes(data),
                x_classification,
            )
        except Exception:
            raise HTTPException(500, "Could not store the document.") from None
    except BaseException:
        try:
            await run_in_threadpool(cancel, untouched)
        except Exception:
            upload_event("cleanup", "failed")
        raise
