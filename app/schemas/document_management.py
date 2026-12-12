"""Only safe metadata and explicit read grants cross the management boundary."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.core.classification import Classification
from app.db.models.document import DocumentStatus
from app.schemas.documents import DocumentResponse
from app.schemas.management import Input

RecipientKind = Literal["users", "roles"]


class RenameDocument(Input):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=255)


class Confirmation(Input):
    confirm: StrictBool = False


class AccessChange(Confirmation):
    model_config = ConfigDict(str_strip_whitespace=True)
    request_approval: StrictBool = False
    reason: str | None = Field(default=None, min_length=1, max_length=500)


class ClassificationChange(AccessChange):
    classification: Classification


class AdminDocument(DocumentResponse):
    owner_user_id: str
    can_read: bool
    sync_pending: bool


class BrowseDocuments(Input):
    model_config = ConfigDict(str_strip_whitespace=True)
    search: str = Field(default="", max_length=255)
    classification: Classification | None = None
    status: Literal["queued", "processing", "ready", "failed"] | None = None
    sort: Literal["name", "classification", "owner", "status", "updated"] = "updated"
    direction: Literal["asc", "desc"] = "desc"
    limit: int = Field(default=10, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class DocumentRow(DocumentResponse):
    owner: str
    can_manage: bool
    can_read: bool


class DocumentPage(BaseModel):
    items: list[DocumentRow]
    total: int
    can_upload: bool
    max_upload_bytes: int


class RecipientSearch(Input):
    kind: RecipientKind
    search: str = Field(default="", max_length=255)


class Recipient(BaseModel):
    id: str
    label: str


class ProposedChange(Input):
    kind: Literal["users", "roles", "classification", "delete", "approval"]
    value: str = Field(max_length=36)
    revoke: StrictBool = False


class AccessImpact(BaseModel):
    gained: int
    lost: int
    requirement: Literal["confirm", "reason", "approval"]
    version: str


class PendingApproval(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    requester_id: str
    kind: Literal["users", "roles", "classification"]
    value: str
    expires_at: datetime
    can_approve: bool
    requester: str
    label: str


class ChangeResult(BaseModel):
    document_id: str
    sync_pending: bool
    approval_id: str | None = None


class LifecycleView(BaseModel):
    document_id: str
    status: DocumentStatus
    cleanup_pending: bool


class GrantView(BaseModel):
    document_id: str
    classification: Classification
    user_ids: list[str]
    role_ids: list[str]
    users: list[Recipient]
    roles: list[Recipient]
    pending_approvals: list[PendingApproval]
    sync_pending: bool
