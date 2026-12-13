"""Private monitor, redaction, fixed labels, dashboard and alert regressions."""

import asyncio
import json
import logging
import time
from datetime import timedelta
from unittest.mock import MagicMock, Mock
from uuid import UUID

import pytest
from fakeredis import FakeRedis

from app.core import telemetry
from app.core.config import Settings, get_settings
from app.db.models import Document, SecurityAlert
from app.services.auth_sessions import now
from scripts import load_test, monitor
from tests.test_retrieval import authorized as authorized
from tests.test_retrieval import upload


def test_correlation_redaction_and_metrics(authorized, monkeypatch, caplog):
    client = FakeRedis(decode_responses=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "monitoring_enabled", True)
    monkeypatch.setattr(telemetry, "metrics_backend", lambda url: client)
    caplog.set_level(logging.INFO, logger=telemetry.log.name)
    marker = "private-probe-value"
    upload(authorized, marker)
    reply = authorized.post(
        "/rag/query?foo=" + marker,
        json={"query": marker},
        headers={"X-Request-ID": marker},
    )
    assert reply.status_code == 200
    rid = reply.headers["X-Request-ID"]
    assert UUID(rid) and rid == reply.json()["request_id"]
    assert authorized.get("/" + marker).status_code == 404
    records = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == telemetry.log.name
    ]
    assert marker not in str(records) and authorized.headers[
        "Authorization"
    ] not in str(records)
    record = next(r for r in records if r["request_id"] == rid)
    assert record["route"] == "/rag/query"
    assert {
        "jwt",
        "identity",
        "admission",
        "scope",
        "embedding",
        "ranking",
        "verification",
        "audit",
        "generation",
        "http",
    } <= record["latency_ms"].keys()
    report = monitor.traffic(client)
    assert report["errors"] == 1 and report["requests"] == 3
    assert "verification_p95_ms" in report
    monkeypatch.setattr(telemetry, "record", Mock(side_effect=TimeoutError(marker)))
    assert authorized.get("/health").status_code == 200
    assert all(
        marker not in r.getMessage()
        for r in caplog.records
        if r.name == telemetry.log.name
    )


def test_concurrency_and_sanitized_failure(monkeypatch, caplog):
    monkeypatch.setattr(get_settings(), "search_concurrency", 2)
    monkeypatch.setattr(get_settings(), "monitoring_enabled", False)
    caplog.set_level(logging.INFO, logger=telemetry.log.name)
    active = peak = 0
    identifiers = set()

    async def handler(scope, receive, send):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        identifiers.add(telemetry.request_id())
        await asyncio.sleep(0)
        active -= 1
        raise ValueError("private failure detail")

    async def run():
        app = telemetry.RequestTelemetry(handler)
        responses = []

        async def send(message):
            responses.append(message)

        scope = {"type": "http", "path": "/retrieval/search"}
        await asyncio.gather(*(app(scope.copy(), None, send) for _ in range(6)))
        assert sum(r.get("status") == 500 for r in responses) == 6
        assert "private failure detail" not in str(responses)

    asyncio.run(run())
    assert len(identifiers) == 6 and peak == 2
    assert "private failure detail" not in caplog.text


def test_login_denial_before_route_resolution(client, monkeypatch):
    from fastapi import HTTPException

    backend = FakeRedis(decode_responses=True)
    monkeypatch.setattr(get_settings(), "monitoring_enabled", True)
    monkeypatch.setattr(telemetry, "metrics_backend", lambda url: backend)
    monkeypatch.setattr(
        "app.services.auth_limits.charge", Mock(side_effect=HTTPException(429))
    )
    assert client.post("/auth/login").status_code == 429
    assert monitor.traffic(backend)["denied"] == 1


def test_detector_and_dashboard(authorized, sessions, credentials, tmp_path):
    did = upload(authorized)
    uid = authorized.get("/auth/me").json()["user_id"]
    with sessions.begin() as db:
        doc = db.get(Document, did)
        doc.acl_sync_pending = True
        doc.updated_at = now() - timedelta(hours=1)
        db.add(
            SecurityAlert(
                tenant_id=credentials["tenant_id"],
                user_id=uid,
                request_id=did,
                reason="access_denied",
                point_id=did,
            )
        )
    with sessions() as db:
        metrics = monitor.database(db, get_settings())
    assert metrics["pending_acl"] == 1 and metrics["drops"] == 1
    assert (
        metrics["used_bytes"] > 0
        and metrics["quota_documents"] == metrics["ready"] == 1
    )
    metrics.update(denied=30, disk_ok=False)
    alarms = monitor.evaluate(metrics, get_settings())
    assert alarms == set(monitor.ALARMS) - {"test"}
    monitor.publish(tmp_path, metrics, alarms)
    assert json.loads((tmp_path / "metrics.json").read_text())["metrics"] == metrics
    html = (tmp_path / "index.html").read_text(encoding="utf8")
    assert "HTTP" in html and "pending acl" in html and uid not in html


def test_service_heartbeat_backup_and_notifications(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None,
        backup_status_path=tmp_path / "report.json",
        smtp_host="mailpit",
        upload_dir=tmp_path / "uploads",
    )
    client = FakeRedis(decode_responses=True)
    monkeypatch.setattr(telemetry, "metrics_backend", lambda url: client)
    monkeypatch.setattr("app.services.extraction.extract_text", lambda *args: "x")
    telemetry.worker_heartbeat(settings)
    data = monitor.traffic(client)
    assert data["worker_up"] and data["file_services_up"] and data["disks"]
    data.update(api_up=True, redis_up=True, mysql_up=True, qdrant_up=True, disk_ok=True)
    for ok, age, expected in [
        (True, 10, set()),
        (False, 12, {"backup"}),
        (True, 999999, {"backup"}),
    ]:
        settings.backup_status_path.write_text(
            json.dumps({"ok": ok, "last_success_unix": time.time() - age})
        )
        data["backup_age_seconds"] = monitor.backup_age(settings.backup_status_path)
        assert monitor.evaluate(data, settings) == expected
    for invalid in ("invalid", True, "x", -1, time.time() + 600, 10**500):
        settings.backup_status_path.write_text(
            json.dumps({"ok": True, "last_success_unix": invalid})
        )
        assert monitor.backup_age(settings.backup_status_path) is None
    smtp = Mock()

    context = MagicMock()
    context.__enter__.return_value = smtp
    monkeypatch.setattr(monitor.smtplib, "SMTP", lambda *a, **kw: context)
    monitor.notify(settings, {"test"})
    email = smtp.send_message.call_args.args[0]
    assert (
        email["To"] == settings.alert_recipient
        and "Test notification" in email.get_content()
    )


def test_benchmark_rejects_unsafe_target_and_leaks():
    with pytest.raises(ValueError):
        load_test.guard(Settings(_env_file=None), False)
    with pytest.raises(RuntimeError):
        load_test.validate([{"document_id": "foreign"}], {"allowed"}, 1)
    with pytest.raises(RuntimeError):
        load_test.validate([], {"allowed"}, 1)
