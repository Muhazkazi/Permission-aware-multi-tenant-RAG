"""Immutable admin audit DDL shared by metadata creation and revision 0007."""

from app.db.audit_triggers_v1 import audit_triggers


def admin_audit_triggers(dialect: str) -> dict[str, str]:
    # Both audit tables use the same immutable primary-key and row protections.
    return {
        name.replace("retrieval_audit", "admin_audit"): sql.replace(
            "retrieval_audit", "admin_audit"
        ).replace("retrieval audit", "admin audit")
        for name, sql in audit_triggers(dialect).items()
    }
