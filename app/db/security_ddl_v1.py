"""Append-only protections shared with migration 0011."""

from app.db.audit_triggers_v1 import audit_triggers


def security_triggers(dialect: str):
    for statement in audit_triggers(dialect).values():
        yield statement.replace("retrieval_audit_logs", "security_alerts").replace(
            "retrieval_audit", "security_alert"
        ).replace("retrieval audit log", "security alert")
