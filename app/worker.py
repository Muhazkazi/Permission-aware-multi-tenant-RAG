"""Process queued document uploads and retry pending cleanup jobs."""

import argparse
import logging
from time import monotonic, sleep

from app.core.config import get_settings
from app.core.telemetry import worker_heartbeat
from app.db.session import get_session_factory
from app.services.capacity import monitor
from app.services.document_jobs import run_once
from app.services.embeddings import get_embeddings
from app.services.quota import reclaim_expired
from app.services.vector_store import get_vector_store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="Attempt one due job and exit"
    )
    args = parser.parse_args()
    settings = get_settings()
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("capacity").setLevel(logging.INFO)
    previous = {}
    next_check = 0.0
    while True:
        if monotonic() >= next_check:
            next_check = monotonic() + 30
            try:
                reclaim_expired(get_session_factory(), settings)
                monitor(get_session_factory(), settings, previous)
                if settings.monitoring_enabled:
                    worker_heartbeat(settings)
            except Exception:
                logging.error("upload_maintenance_failed")
                if args.once:
                    raise SystemExit(1) from None
        try:
            worked = run_once(
                get_session_factory(),
                settings,
                get_vector_store(),
                get_embeddings(),
            )
        except Exception:
            logging.error("document_worker_poll_failed")
            if args.once:
                raise SystemExit(1) from None
            worked = False
        if args.once:
            return
        if not worked:
            sleep(1)


if __name__ == "__main__":
    main()
