"""Trigger definitions shared by create_all and revision 20261130_0006.

Keep this version immutable. Change installed triggers in a new revision.
"""


def audit_triggers(dialect: str) -> dict[str, str]:
    table = "retrieval_audit_logs"
    message = "retrieval audit log is append-only"
    if dialect == "mysql":
        reject = f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{message}'"
    elif dialect == "sqlite":
        reject = f"BEGIN SELECT RAISE(ABORT, '{message}'); END"
    else:
        raise ValueError(f"Unsupported audit trigger dialect: {dialect}")

    triggers = {}
    for action in ("UPDATE", "DELETE"):
        name = f"trg_retrieval_audit_no_{action.lower()}"
        triggers[name] = (
            f"CREATE TRIGGER {name} BEFORE {action} ON {table} FOR EACH ROW {reject}"
        )
    if dialect == "sqlite":
        # REPLACE can implicitly delete rows without firing DELETE triggers
        # when recursive_triggers is off. Guard both unique keys before insert.
        name = "trg_retrieval_audit_no_replace"
        triggers[name] = (
            f"CREATE TRIGGER {name} BEFORE INSERT ON {table} FOR EACH ROW "
            f"WHEN EXISTS (SELECT 1 FROM {table} "
            "WHERE id = NEW.id OR rowid = NEW.rowid) "
            f"{reject}"
        )
    return triggers
