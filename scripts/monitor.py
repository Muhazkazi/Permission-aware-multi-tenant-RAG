"""Private operator dashboards and content-free SMTP notifications."""

import argparse
import json
import logging
import smtplib
import ssl
import time
from collections import Counter
from datetime import timedelta
from email.message import EmailMessage
from html import escape
from math import ceil
from pathlib import Path

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.telemetry import BUCKETS, PREFIX, metrics_backend
from app.db.models import AdminAuditLog, Document, SecurityAlert
from app.db.models import Counter as Quota
from app.db.session import get_session_factory
from app.services.auth_sessions import now

WINDOW = 5
ALARMS = {
    "security": "Retrieval dropped a candidate. Review the private security audit.",
    "login": "Sign-in failures exceeded the five-minute threshold.",
    "acl": "Document access synchronization is overdue.",
    "backup": "Backup failed, is overdue or has no valid status.",
    "disk": "Storage is below the warning threshold or a disk sample is missing.",
    "mysql": "MySQL monitoring query failed.",
    "redis": "Redis or telemetry is unavailable.",
    "api": "API health check failed.",
    "worker": "Ingestion worker heartbeat expired.",
    "file_services": "ClamAV or the isolated parser failed the ingestion check.",
    "qdrant": "Qdrant readiness check failed.",
    "test": "Test notification. No operator action is required.",
}


def database(db, settings):
    current = now()
    since = current - timedelta(minutes=WINDOW)
    queue = dict(
        db.execute(
            select(Document.status, func.count()).group_by(Document.status)
        ).all()
    )
    pending, oldest = db.execute(
        select(func.count(), func.min(Document.updated_at)).where(
            Document.acl_sync_pending.is_(True)
        )
    ).one()
    metrics = {
        "ready": queue.get("ready", 0),
        "queued": queue.get("queued", 0),
        "processing": queue.get("processing", 0),
        "pending_acl": pending,
        "oldest_acl_seconds": int((current - oldest).total_seconds()) if oldest else 0,
        "drops": db.scalar(
            select(func.count(SecurityAlert.id)).where(
                SecurityAlert.created_at >= since
            )
        ),
        "login_failures": db.scalar(
            select(func.count(AdminAuditLog.id)).where(
                AdminAuditLog.action.in_(("login.denied", "login.factor_denied")),
                AdminAuditLog.created_at >= since,
            )
        ),
        "used_bytes": 0,
        "reserved_bytes": 0,
        "slots": 0,
        "documents": 0,
        "uploads_today": 0,
        "queries_today": 0,
        "peak_company_quota_percent": 0,
    }
    for q in db.scalars(select(Quota).where(Quota.tenant_id.is_not(None))):
        limits = settings.company_limits(q.tenant_id)
        uploads, queries = (q.uploads, q.queries) if q.day == current.date() else (0, 0)
        for field in ("used_bytes", "reserved_bytes", "slots", "documents"):
            metrics[field] += getattr(q, field)
        metrics["uploads_today"] += uploads
        metrics["queries_today"] += queries
        peak = max(
            (q.used_bytes + q.reserved_bytes) / limits.tenant_storage_bytes,
            q.documents / limits.tenant_document_limit,
            q.slots / limits.tenant_upload_slots,
            uploads / limits.tenant_daily_uploads,
            queries / limits.tenant_daily_queries,
        )
        metrics["peak_company_quota_percent"] = max(
            metrics["peak_company_quota_percent"], round(peak * 100, 1)
        )
    metrics["quota_documents"] = metrics.pop("documents")
    return metrics


def traffic(client):
    minute = int(time.time() // 60)
    with client.pipeline(transaction=False) as pipe:
        for offset in range(WINDOW):
            pipe.hgetall(PREFIX + str(minute - offset))
        pipe.get(PREFIX + "worker")
        *buckets, alive = pipe.execute()
    worker = json.loads(alive) if alive else {}
    counts = Counter()
    for bucket in buckets:
        counts.update({k: int(v) for k, v in bucket.items()})
    metrics = {
        "requests": counts["requests"],
        "errors": counts["errors"],
        "denied": counts["denied"],
        "worker_up": bool(alive),
        "file_services_up": worker.get("file_services_up", False),
        "disks": worker.get("disks", []),
    }
    for stage in (
        "http",
        "queue",
        "jwt",
        "identity",
        "admission",
        "scope",
        "embedding",
        "ranking",
        "verification",
        "audit",
        "generation",
    ):
        histogram = [(b, counts[f"{stage}:{b}"]) for b in (*BUCKETS, "overflow")]
        total = sum(n for _, n in histogram)
        if total:
            for p in (50, 95):
                left = ceil(total * p / 100)
                for bound, count in histogram:
                    left -= count
                    if left <= 0:
                        metrics[f"{stage}_p{p}_ms"] = bound
                        break
    return metrics


def backup_age(path):
    try:
        report = json.loads(path.read_text(encoding="utf8"))
        stamp = report["last_success_unix"]
        if type(stamp) not in (int, float) or not 0 < stamp <= time.time():
            return None
        age = time.time() - stamp
        if report["ok"] is True and 0 <= age:
            return int(age)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def evaluate(data, settings):
    alerts = set()
    if data.get("drops", 0):
        alerts.add("security")
    if (
        max(data.get("denied", 0), data.get("login_failures", 0))
        >= settings.login_alert_threshold
    ):
        alerts.add("login")
    if data.get("oldest_acl_seconds", 0) >= settings.acl_max_age_seconds:
        alerts.add("acl")
    age = data.get("backup_age_seconds")
    if age is None or age >= settings.backup_max_age_hours * 3600:
        alerts.add("backup")
    for service in ("api", "qdrant", "redis", "worker", "mysql", "file_services"):
        if not data.get(service + "_up"):
            alerts.add(service)
    if not data.get("disk_ok"):
        alerts.add("disk")
    return alerts


def snapshot(settings):
    data = {"backup_age_seconds": backup_age(settings.backup_status_path)}
    for service, url in (
        ("api", settings.monitor_api_url.rstrip("/") + "/health"),
        ("qdrant", settings.qdrant_url.rstrip("/") + "/readyz"),
    ):
        try:
            response = httpx.get(url, timeout=3, trust_env=False)
            data[service + "_up"] = response.is_success and (
                service != "api" or response.json().get("status") == "ok"
            )
        except Exception:
            data[service + "_up"] = False
    try:
        with get_session_factory()() as db:
            data.update(database(db, settings))
        data["mysql_up"] = True
    except Exception:
        data["mysql_up"] = False
    try:
        data.update(traffic(metrics_backend(settings.redis_url)))
        data["redis_up"] = True
    except Exception:
        data["redis_up"] = False
    try:
        samples = data.pop("disks", [])
        data["disk_ok"] = bool(samples)
        for disk in samples:
            name = disk["device"]
            data[name + "_free_bytes"] = disk["free"]
            data[name + "_free_inodes"] = disk["inodes"]
            if disk["free"] <= 2 * settings.storage_headroom_bytes + data.get(
                "reserved_bytes", 0
            ) or (
                disk["inodes"] is not None
                and disk["inodes"] <= 2 * settings.storage_headroom_inodes
            ):
                data["disk_ok"] = False
    except Exception:
        data["disk_ok"] = False
    return data


def notify(settings, alerts):
    message = EmailMessage()
    message["To"] = settings.alert_recipient
    message["From"] = settings.alert_sender
    message["Subject"] = "[RAG] " + ", ".join(sorted(alerts))
    message.set_content("\n".join(ALARMS[a] for a in sorted(alerts)))
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as smtp:
        if settings.smtp_host not in {"mailpit", "localhost", "127.0.0.1", "::1"}:
            smtp.starttls(context=ssl.create_default_context())
        smtp.send_message(message)


def dashboard(data, alerts):
    def panel(title, fields):
        rows = "".join(
            f"<dt>{escape(k.replace('_', ' '))}</dt>"
            f"<dd>{escape(str(data[k] if data[k] is not None else 'unknown'))}</dd>"
            for k in fields
            if k in data
        )
        return f"<section><h2>{title}</h2><dl>{rows}</dl></section>"

    health = panel(
        "Services & security",
        [k for k in data if k.endswith("_up")]
        + [
            "drops",
            "login_failures",
            "denied",
            "pending_acl",
            "oldest_acl_seconds",
            "backup_age_seconds",
        ],
    )
    use = panel(
        "Ingestion & capacity",
        [
            "queued",
            "processing",
            "ready",
            "quota_documents",
            "used_bytes",
            "reserved_bytes",
            "slots",
            "uploads_today",
            "queries_today",
            "peak_company_quota_percent",
            "disk_ok",
        ]
        + [k for k in data if "_free_" in k],
    )
    speed = panel(
        "HTTP & stages", ["requests", "errors"] + [k for k in data if k.endswith("_ms")]
    )
    warnings = "".join(f"<li>{ALARMS[a]}</li>" for a in sorted(alerts))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30"><title>RAG operations</title>
<style>body{{background:#10212a;color:#ebf6f6;font:16px system-ui;margin:4vw}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,315px),1fr));gap:20px;align-items:start}}
section{{background:#193341;padding:20px;border-radius:12px}}
h2{{font-size:20px;margin:0 0 18px}}
dl{{display:grid;grid-template-columns:1fr auto;gap:11px}}
dd{{margin:0;color:#9ee8cf;font:16px monospace;text-align:right}}
ul{{color:#ffcc96;line-height:1.7}}p{{color:#c1d1dc}}</style>
<h1>RAG operations</h1><p>{now():%Y-%m-%d %H:%M:%S} UTC<br>Refresh every 30s</p>
<p>HTTP counts and latency buckets cover five minute bins.
Percentiles show upper bounds in ms.
Security counts cover five minutes. Daily limits reset at midnight UTC.</p>
<ul>{warnings or "<li>No active alerts</li>"}</ul>
<main>{health}{use}{speed}</main></html>"""


def publish(root, data, alerts):
    root.mkdir(parents=True, exist_ok=True)
    for filename, content in (
        ("index.html", dashboard(data, alerts)),
        (
            "metrics.json",
            json.dumps(
                dict(metrics=data, alerts=sorted(alerts), timestamp=int(time.time()))
            ),
        ),
    ):
        tmp = root / (filename + ".tmp")
        tmp.write_text(content, encoding="utf8")
        tmp.replace(root / filename)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/reports"))
    parser.add_argument("--test-alert", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.test_alert:
        notify(settings, {"test"})
        return
    sent = {}
    while True:
        data = snapshot(settings)
        alerts = evaluate(data, settings)
        try:
            publish(args.output, data, alerts)
        except OSError:
            logging.error('{"event":"dashboard_write_failed"}')
            if args.once:
                raise SystemExit(1) from None
        stamp = time.monotonic()
        sent = {k: v for k, v in sent.items() if k in alerts}
        due = {a for a in alerts if a not in sent or stamp - sent[a] >= 900}
        if due:
            try:
                notify(settings, due)
                sent.update(dict.fromkeys(due, stamp))
            except Exception:
                logging.error('{"event":"notification_failed"}')
                if args.once:
                    raise SystemExit(1) from None
        if args.once:
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
