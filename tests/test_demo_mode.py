import os
import subprocess
import sys
from secrets import token_urlsafe
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import demo
from app.core.config import Settings, get_settings
from app.core.demo import stable_id
from app.db.models import Tenant, User
from app.db.session import get_db_session
from app.main import app
from scripts.seed_demo import identities


@pytest.mark.parametrize(
    "args,environment",
    [
        (["-c", "import app.main"], " PrOdUcTiOn "),
        (["-m", "app.worker", "--once"], "prod"),
    ],
)
def test_production_rejects_demo_before_startup(args, environment, monkeypatch):
    secret = token_urlsafe(48)
    for name, value in dict(
        APP_ENV=environment,
        JWT_SECRET_KEY=secret,
        MFA_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        PUBLIC_ORIGIN="https://app.example.test",
        DEMO_MODE="false",
    ).items():
        monkeypatch.setenv(name, value)
    assert not Settings().demo_mode
    result = subprocess.run(
        [sys.executable, *args],
        env={**os.environ, "DEMO_MODE": "true"},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode != 0
    assert "DEMO_MODE cannot be enabled in production" in result.stderr
    assert secret not in result.stderr


def test_no_demo_route_by_default(client):
    assert "demo_personas" not in client.get("/health").json()
    assert (
        client.post("/auth/demo/login", json={"preset": "acme-hr"}).status_code == 404
    )


def test_demo_limited_to_active_sample_personas(client, sessions, monkeypatch):
    key = token_urlsafe(32)
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_PASSWORD_KEY", key)
    get_settings.cache_clear()
    identities(SimpleNamespace(key=key, sessions=sessions), "acme")
    enabled = FastAPI()
    enabled.include_router(demo.router)
    enabled.dependency_overrides[get_db_session] = app.dependency_overrides[
        get_db_session
    ]
    with TestClient(enabled) as demo_client:

        def login(preset, **extra):
            return demo_client.post(
                "/auth/demo/login", json={"preset": preset, **extra}
            )

        assert login("unlisted").status_code == 401
        assert login("acme-hr", roles=["admin"]).status_code == 422
        result = login("acme-hr")
        assert result.status_code == 200
        client.headers["Authorization"] = "Bearer " + result.json()["access_token"]
        uid = stable_id("acme", "user/hr")
        assert client.get("/auth/me").json()["user_id"] == uid
        assert client.get("/admin/feedback").status_code == 403
        with sessions.begin() as db:
            db.get(User, uid).is_active = False
            db.get(Tenant, stable_id("acme", "tenant")).require_admin_mfa = True
        assert login("acme-hr").status_code == 401
        assert login("acme-admin").status_code == 401
        monkeypatch.setenv("DEMO_PASSWORD_KEY", token_urlsafe(32))
        get_settings.cache_clear()
        assert login("acme-employee").status_code == 401
