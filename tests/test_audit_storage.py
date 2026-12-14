import logging
from hashlib import sha256

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError

from app.db.models import RetainedQuery, RetrievalAuditLog
from app.db.session import create_database_engine
from tests.test_retrieval import authorized as authorized


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("interface", ["orm", "sql"])
def test_audit_is_append_only(authorized, sessions, operation, interface):
    question = "Private audit question?"
    response = authorized.post("/retrieval/search", json={"query": question})
    assert response.status_code == 200 and response.json() == []
    with sessions() as session:
        row_id = session.scalars(select(RetrievalAuditLog.id)).one()

    with pytest.raises(DBAPIError, match="append-only"), sessions.begin() as session:
        if interface == "orm":
            row = session.get_one(RetrievalAuditLog, row_id)
            if operation == "update":
                row.query_text = "different"
            else:
                session.delete(row)
            session.flush()
        else:
            statement = (
                "UPDATE retrieval_audit_logs SET query_text = NULL WHERE id = :id"
                if operation == "update"
                else "DELETE FROM retrieval_audit_logs WHERE id = :id"
            )
            session.execute(text(statement), {"id": row_id})

    with sessions() as session:
        row = session.get_one(RetrievalAuditLog, row_id)
        assert row.query_text is None
        assert session.get_one(RetainedQuery, row_id).content == question
        assert row.query_hash == sha256(question.encode()).hexdigest()


def test_audit_migration_preserves_history_and_blocks_sqlite_replace():
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "20261130_0006"
    )
    assert revision.down_revision == "20261130_0005"
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        sql = connection.exec_driver_sql
        sql("PRAGMA recursive_triggers=OFF")
        sql("CREATE TABLE retrieval_audit_logs (id TEXT PRIMARY KEY, query_hash TEXT)")
        sql("INSERT INTO retrieval_audit_logs VALUES ('old', 'old-hash')")
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.upgrade()
        assert sql("SELECT query_text FROM retrieval_audit_logs").scalar_one() is None
        sql("INSERT INTO retrieval_audit_logs VALUES ('new', 'new-hash', 'question')")
        for mutation in [
            "UPDATE retrieval_audit_logs SET query_text = NULL",
            "DELETE FROM retrieval_audit_logs",
            "INSERT OR REPLACE INTO retrieval_audit_logs(id) VALUES ('old')",
            "INSERT OR REPLACE INTO retrieval_audit_logs(rowid,id) VALUES (1,'other')",
        ]:
            with pytest.raises(DBAPIError, match="append-only"):
                sql(mutation)
        assert (
            sql(
                "SELECT query_hash FROM retrieval_audit_logs WHERE id='old'"
            ).scalar_one()
            == "old-hash"
        )
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.downgrade()
        assert "query_text" not in {
            c["name"] for c in inspect(connection).get_columns("retrieval_audit_logs")
        }
        assert sql("SELECT count(*) FROM retrieval_audit_logs").scalar_one() == 2
        assert not sql("SELECT name FROM sqlite_schema WHERE type='trigger'").all()
    engine.dispose()


def test_query_text_is_redacted_from_engine_logs(caplog):
    engine = create_database_engine("sqlite://")
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine")
    question = "sensitive diagnostic canary"
    try:
        with engine.begin() as connection:
            assert (
                connection.scalar(text("SELECT :question"), {"question": question})
                == question
            )
        assert "SELECT ?" in caplog.text
        assert question not in caplog.text
    finally:
        engine.dispose()
