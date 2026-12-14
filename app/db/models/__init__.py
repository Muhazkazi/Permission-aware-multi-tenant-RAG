"""Central import path for all ORM models.

Import this module before inspecting ``Base.metadata`` so Alembic can discover
every mapped table.
"""

from app.db.models.ai_usage import AIUsage
from app.db.models.audit_log import RetrievalAuditLog
from app.db.models.document import Document
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_permission import DocumentPermission
from app.db.models.document_user_permission import DocumentUserPermission
from app.db.models.feedback import Feedback
from app.db.models.management import AdminAuditLog, DocumentApproval, Invitation
from app.db.models.quota import Counter, Reservation
from app.db.models.retained_query import RetainedQuery
from app.db.models.role import Role
from app.db.models.security import SecurityAlert
from app.db.models.session import LoginSession, RefreshCredential
from app.db.models.sso import SSOIdentity, SSOPolicy, SSOProvider
from app.db.models.tenant import Tenant
from app.db.models.user import User
from app.db.models.user_role import UserRole
from app.db.models.vector_index import VectorIndex

__all__ = [
    "SSOIdentity",
    "SSOPolicy",
    "SSOProvider",
    "Counter",
    "Reservation",
    "AIUsage",
    "AdminAuditLog",
    "Feedback",
    "Invitation",
    "LoginSession",
    "RefreshCredential",
    "Document",
    "DocumentApproval",
    "DocumentChunk",
    "DocumentPermission",
    "DocumentUserPermission",
    "RetrievalAuditLog",
    "RetainedQuery",
    "Role",
    "SecurityAlert",
    "Tenant",
    "User",
    "UserRole",
    "VectorIndex",
]
