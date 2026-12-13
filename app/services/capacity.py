"""Filesystem headroom for originals and the MySQL volume."""

import json
import logging
import os
import shutil
import time

from sqlalchemy import func, select

from app.db.models import Reservation
from app.services.auth_sessions import now


def disks(settings):
    root = settings.upload_dir
    while not root.exists():
        if root == root.parent:
            raise OSError
        root = root.parent
    stats = os.statvfs(root) if hasattr(os, "statvfs") else None
    yield {
        "device": "originals",
        "free": shutil.disk_usage(root).free,
        "inodes": stats.f_favail if stats and stats.f_files else None,
    }
    if settings.db_capacity_path:
        stamp, free, inodes, tables, logs = map(
            int, settings.db_capacity_path.read_text().split()
        )
        if not 0 <= time.time() - stamp <= 60:
            raise ValueError("Stale database capacity.")
        yield {
            "device": "mysql",
            "free": free,
            "inodes": inodes,
            "tablespace_bytes": tables,
            "binlog_bytes": logs,
        }


def available(settings, reserved, slots):
    try:
        return all(
            disk["free"] >= settings.storage_headroom_bytes + reserved
            and (
                disk["inodes"] is None
                or disk["inodes"] >= settings.storage_headroom_inodes + slots + 2
            )
            for disk in disks(settings)
        )
    except (OSError, ValueError):
        return False


def monitor(sessions, settings, previous):
    """Emit content-free device measurements and short-term depletion alerts."""
    with sessions() as db:
        oldest, reserved = db.execute(
            select(func.min(Reservation.created), func.sum(Reservation.charge)).where(
                Reservation.state.in_(("receiving", "queued", "processing"))
            )
        ).one()
    age = int((now() - oldest).total_seconds()) if oldest else 0
    for disk in disks(settings):
        key = disk["device"]
        sample = time.monotonic()
        before, last = previous.get(key, (sample, disk))
        previous[key] = sample, disk.copy()
        level = logging.INFO
        for field, threshold in (
            ("free", settings.storage_headroom_bytes + int(reserved or 0)),
            ("inodes", settings.storage_headroom_inodes),
        ):
            value = disk[field]
            if value is None:
                continue
            loss = last[field] - value
            seconds = int(value * (sample - before) / loss) if loss > 0 else None
            disk[field + "_seconds_to_full"] = seconds
            if value <= threshold or seconds is not None and seconds <= 86400:
                level = logging.ERROR
            elif value <= 2 * threshold or seconds is not None and seconds <= 604800:
                level = max(level, logging.WARNING)
        for field in ("tablespace_bytes", "binlog_bytes"):
            if field in disk:
                disk[field + "_growth"] = disk[field] - last[field]
        if age > 300:
            level = max(level, logging.WARNING)
        logging.getLogger("capacity").log(
            level,
            json.dumps(
                {"event": "storage_capacity", "oldest_reservation_seconds": age, **disk}
            ),
        )
