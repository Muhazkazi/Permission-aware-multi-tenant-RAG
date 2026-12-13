"""Immutable usage records share the audit tables' primary key protections."""

from app.db.audit_triggers_v1 import audit_triggers


def usage_triggers(dialect: str) -> dict[str, str]:
    return {
        name.replace("retrieval_audit", "ai_usage"): sql.replace(
            "retrieval_audit", "ai_usage"
        ).replace("retrieval audit", "AI usage")
        for name, sql in audit_triggers(dialect).items()
    }
