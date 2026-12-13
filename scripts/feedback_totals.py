"""Operator-only global counts. Never select free text or company identifiers."""

import argparse
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Feedback
from app.db.session import get_session_factory


def totals(db: Session) -> dict:
    result = {"total": db.scalar(select(func.count()).select_from(Feedback))}
    for column in (Feedback.kind, Feedback.vote, Feedback.reason, Feedback.status):
        result[column.name] = dict(
            db.execute(
                select(column, func.count()).where(column.is_not(None)).group_by(column)
            ).all()
        )
    return result


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    with get_session_factory()() as db:
        print(json.dumps(totals(db), sort_keys=True))


if __name__ == "__main__":
    main()
