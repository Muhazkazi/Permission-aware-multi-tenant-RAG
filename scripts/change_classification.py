"""Set a tenant document's classification as a trusted database operator."""

import argparse

from app.core.classification import Classification
from app.db.session import get_session_factory
from app.services.document_acl import AclSyncPending, change_classification
from app.services.vector_store import get_vector_store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--document", required=True)
    parser.add_argument(
        "classification", type=Classification, choices=list(Classification)
    )
    args = parser.parse_args()
    try:
        with get_session_factory()() as session:
            change_classification(
                session,
                get_vector_store(),
                tenant_id=args.tenant,
                document_id=args.document,
                classification=args.classification,
            )
    except AclSyncPending as exc:
        parser.exit(1, f"{exc}\n")
    except Exception:
        parser.exit(1, "Operation failed; check scope and service availability.\n")


if __name__ == "__main__":
    main()
