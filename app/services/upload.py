"""Persist the private original and commit a durable, non-retrievable upload."""

import os
from contextlib import ExitStack
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.core.config import Settings
from app.core.principal import AuthenticatedPrincipal
from app.core.upload_events import correlation_id, upload_event
from app.db.models import AdminAuditLog, Document
from app.schemas.documents import DocumentResponse
from app.services import quota
from app.services.document_service import create_document_metadata
from app.services.private_storage import tenant_directory


def queue_upload(
    session: Session,
    principal: AuthenticatedPrincipal,
    settings: Settings,
    name: str,
    media_type: str,
    data: bytes,
    classification: Classification = Classification.CONFIDENTIAL,
) -> DocumentResponse:
    tenant_id = principal.tenant_id
    operation = str(UUID(correlation_id.get()))
    item = quota.locked(session, tenant_id, operation)
    quota.check(item, 1, "receiving")
    key = item.storage_key
    namespace, leaf = key.split("/")
    path = settings.upload_dir / key
    created_file = False
    committing = False
    handles = ExitStack()
    stage = "persistence"
    try:
        document = create_document_metadata(
            session,
            principal,
            name=name,
            content_type=media_type,
            storage_key=key,
            upload_id=operation,
            classification=classification,
        )
        session.add(
            AdminAuditLog(
                tenant_id=tenant_id,
                actor=principal.user.id,
                action="document.upload",
                target=document.id,
            )
        )
        response = DocumentResponse.from_document(document)

        stage = "storage"
        directory = handles.enter_context(
            tenant_directory(settings.upload_dir, namespace)
        )
        filename = path if directory is None else leaf
        fd = os.open(
            filename,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
            dir_fd=directory,
        )
        created_file = True
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        stage = "commit"
        quota.check(item, 1, "receiving")
        item.state = "queued"
        item.expires = None
        committing = True
        session.commit()
        return response
    except Exception:
        upload_event(stage, "failed")
        try:
            session.rollback()
        except Exception:
            upload_event("rollback", "failed")
            raise
        if created_file:
            # A lost acknowledgement can mean COMMIT actually succeeded. On
            # uncertainty keep the file. A locking read waits for the insert
            # to resolve on the same primary before deciding it is absent.
            try:
                persisted = (
                    committing
                    and session.scalar(
                        select(Document.id)
                        .where(
                            Document.tenant_id == tenant_id, Document.storage_key == key
                        )
                        .with_for_update()
                    )
                    is not None
                )
            except Exception:
                upload_event("reconciliation", "failed")
                raise
            if not persisted:
                try:
                    os.unlink(filename, dir_fd=directory)
                except FileNotFoundError:
                    pass
                except OSError:
                    upload_event("cleanup", "failed")
                    raise
        raise
    finally:
        handles.close()
