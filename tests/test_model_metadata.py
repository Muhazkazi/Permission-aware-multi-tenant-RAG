"""Offline tests for ORM metadata and tenant-isolation constraints."""

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import configure_mappers

import app.db.models  # noqa: F401
from app.db.base import Base


def test_document_lifecycle_migration_preserves_existing_rows():
    revisions = ScriptDirectory.from_config(Config("alembic.ini"))
    revision = revisions.get_revision("20261212_0010")
    assert revision.down_revision == "20261212_0009"
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE documents (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO documents (id) VALUES (1)")
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.upgrade()
        assert connection.exec_driver_sql(
            "SELECT id, status, work_at, work_token FROM documents"
        ).one() == (1, "ready", None, None)
        for invalid in (None, "unknown"):
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "UPDATE documents SET status = ?", (invalid,)
                )
        connection.exec_driver_sql("UPDATE documents SET status = 'deleted'")
        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(RuntimeError, match="non-ready"):
                revision.module.downgrade()


def test_classification_migration_protects_existing_documents():
    revisions = ScriptDirectory.from_config(Config("alembic.ini"))
    revision = revisions.get_revision("20261130_0004")
    assert revision.down_revision == "20261125_0003"
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE documents (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO documents (id) VALUES (1)")
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.upgrade()
        assert (
            connection.exec_driver_sql(
                "SELECT classification FROM documents WHERE id = 1"
            ).scalar_one()
            == "confidential"
        )
        for invalid in (None, "PUBLIC", "unknown"):
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "UPDATE documents SET classification = ?", (invalid,)
                )


def _constraint_names(
    table_name: str, constraint_type: type[object]
) -> set[str | None]:
    """Return names for one kind of table constraint."""

    table = Base.metadata.tables[table_name]
    return {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, constraint_type)
    }


def _index_names(table_name: str) -> set[str | None]:
    """Return explicit index names for a mapped table."""

    return {index.name for index in Base.metadata.tables[table_name].indexes}


def test_all_application_models_are_registered_with_metadata() -> None:
    """The model package must register every application table for Alembic."""

    configure_mappers()

    assert set(Base.metadata.tables) == {
        "admin_audit_logs",
        "ai_usage_logs",
        "quota_counters",
        "upload_reservations",
        "security_alerts",
        "feedback",
        "sso_providers",
        "sso_identities",
        "sso_policies",
        "login_sessions",
        "refresh_credentials",
        "invitations",
        "document_approvals",
        "document_chunks",
        "document_permissions",
        "document_user_permissions",
        "documents",
        "retrieval_audit_logs",
        "retained_queries",
        "roles",
        "tenants",
        "user_roles",
        "users",
        "vector_index",
    }


def test_tenant_scoped_uniqueness_and_cross_tenant_foreign_keys_exist() -> None:
    """Database constraints must protect tenant boundaries without API logic."""

    assert {
        "uq_users_tenant_id_email",
        "uq_users_tenant_id_id",
    } <= _constraint_names("users", UniqueConstraint)
    assert {
        "uq_roles_tenant_id_name",
        "uq_roles_tenant_id_id",
    } <= _constraint_names("roles", UniqueConstraint)
    assert {
        "uq_documents_tenant_id_id",
        "uq_documents_tenant_storage_key",
    } <= _constraint_names("documents", UniqueConstraint)
    assert "uq_document_chunks_tenant_document_index" in _constraint_names(
        "document_chunks", UniqueConstraint
    )

    assert {
        "fk_user_roles_tenant_user",
        "fk_user_roles_tenant_role",
    } <= _constraint_names("user_roles", ForeignKeyConstraint)
    assert "fk_documents_tenant_owner" in _constraint_names(
        "documents", ForeignKeyConstraint
    )
    assert "fk_document_permissions_tenant_document" in _constraint_names(
        "document_permissions", ForeignKeyConstraint
    )
    assert "fk_document_permissions_tenant_role" in _constraint_names(
        "document_permissions", ForeignKeyConstraint
    )
    assert {
        "fk_document_user_permissions_tenant_document",
        "fk_document_user_permissions_tenant_user",
    } <= _constraint_names("document_user_permissions", ForeignKeyConstraint)
    assert "uq_document_user_permissions_tenant_document_user" in _constraint_names(
        "document_user_permissions", UniqueConstraint
    )
    assert "fk_document_chunks_tenant_document" in _constraint_names(
        "document_chunks", ForeignKeyConstraint
    )
    assert "fk_retrieval_audit_logs_tenant_user" in _constraint_names(
        "retrieval_audit_logs", ForeignKeyConstraint
    )


def test_membership_keys_match_the_migrated_uuid_width() -> None:
    columns = Base.metadata.tables["user_roles"].columns
    assert columns.user_id.type.length == columns.role_id.type.length == 36


def test_indexes_and_security_columns_are_present() -> None:
    """Likely tenant lookups and audit fields should be indexed and available."""

    assert "ix_documents_tenant_owner_user_id" in _index_names("documents")
    assert "ix_document_permissions_tenant_role_id" in _index_names(
        "document_permissions"
    )
    assert "ix_document_chunks_tenant_document_id" in _index_names("document_chunks")
    assert "ix_retrieval_audit_logs_tenant_created_at" in _index_names(
        "retrieval_audit_logs"
    )

    user_columns = Base.metadata.tables["users"].columns
    chunk_columns = Base.metadata.tables["document_chunks"].columns
    audit_columns = Base.metadata.tables["retrieval_audit_logs"].columns

    for table_name in {
        "ai_usage_logs",
        "quota_counters",
        "upload_reservations",
        "document_chunks",
        "document_permissions",
        "document_user_permissions",
        "documents",
        "retrieval_audit_logs",
        "retained_queries",
        "roles",
        "user_roles",
        "users",
    }:
        assert "tenant_id" in Base.metadata.tables[table_name].columns

    assert "password_hash" in user_columns
    assert "password" not in user_columns
    assert "embedding" not in chunk_columns
    assert {"query_hash", "outcome", "retrieved_chunk_ids"} <= set(audit_columns.keys())
    assert "ck_retrieval_audit_logs_outcome" in _constraint_names(
        "retrieval_audit_logs", CheckConstraint
    )
