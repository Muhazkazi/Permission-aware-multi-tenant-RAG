"""Disposable Playwright API with real sessions, grants, retrieval and auditing."""

import os
from threading import Event, Thread
from unittest.mock import Mock
from uuid import uuid4

import uvicorn
from sqlalchemy import select

from app.core.config import get_settings
from app.core.passwords import hash_password
from app.db.models import (
    DocumentPermission,
    Role,
    SecurityAlert,
    Tenant,
    User,
    UserRole,
)
from app.integrations.mail import get_mailer
from app.main import app
from app.services.document_jobs import run_once
from scripts.demo_runtime import local_runtime
from scripts.seed_demo import prepare


def seed(rt, slug, password):
    with rt.sessions.begin() as db:
        tenant = Tenant(name="Acme Studio " + slug, slug=slug)
        for name in ("hr", "employee", "admin"):
            user = User(
                tenant=tenant,
                email=f"{name}@example.test",
                password_hash=hash_password(password),
            )
            db.add(UserRole(user=user, role=Role(tenant=tenant, name=name)))

    login = rt.api.post(
        "/auth/login",
        json={
            "company_slug": slug,
            "email": "hr@example.test",
            "password": password,
        },
    )
    login.raise_for_status()
    upload = rt.api.post(
        "/documents/upload",
        content=b"The annual leave allowance is 24 working days.",
        headers={
            "Authorization": "Bearer " + login.json()["access_token"],
            "Content-Type": "text/plain",
            "X-Filename": "Leave policy.txt",
            "X-Classification": "confidential",
        },
    )
    upload.raise_for_status()
    assert run_once(rt.sessions, get_settings(), rt.store, rt.encoder)
    if slug.startswith("office-"):
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        rt.api.post(
            "/rag/query",
            headers=headers,
            json={"query": "What is the annual leave allowance?"},
        ).raise_for_status()
        rt.api.post(
            "/auth/login",
            json={
                "company_slug": slug,
                "email": "unknown@example.test",
                "password": password,
            },
        )
        with rt.sessions.begin() as db:
            hr = db.scalar(
                select(Role).where(Role.tenant_id == tenant.id, Role.name == "hr")
            )
            db.add(
                DocumentPermission(
                    tenant_id=tenant.id,
                    role_id=hr.id,
                    document_id=upload.json()["document_id"],
                )
            )
            db.add(
                SecurityAlert(
                    tenant_id=tenant.id,
                    user_id=hr.user_roles[0].user_id,
                    request_id=str(uuid4()),
                    reason="access_denied",
                    point_id=str(uuid4()),
                )
            )
    if slug.startswith("library-"):
        for i, name in enumerate(
            (
                "Benefits guide",
                "Remote work policy",
                "Travel expenses",
                "Office locations",
                "Onboarding checklist",
                "Holiday calendar",
                "Conference rooms",
                "Learning budget",
                "Brand guidelines",
                "Laptop setup",
                "Time off requests",
            )
        ):
            response = rt.api.post(
                "/documents/upload",
                content=b"Company handbook.",
                headers={
                    "Authorization": "Bearer " + login.json()["access_token"],
                    "Content-Type": "text/plain",
                    "X-Filename": name + ".txt",
                    "X-Classification": ("public", "internal", "confidential")[i % 3],
                },
            )
            response.raise_for_status()
            assert run_once(rt.sessions, get_settings(), rt.store, rt.encoder)


def work(rt, stop):
    while not stop.wait(0.4):
        run_once(rt.sessions, get_settings(), rt.store, rt.encoder)


if __name__ == "__main__":
    with local_runtime() as runtime:
        runtime.key = os.environ["DEMO_PASSWORD_KEY"]
        prepare(runtime, seed=True)
        app.dependency_overrides[get_mailer] = lambda: Mock()
        for width in (1440, 390):
            for theme in ("light", "dark"):
                for prefix in ("studio", "library", "office"):
                    seed(
                        runtime,
                        f"{prefix}-{width}-{theme}",
                        os.environ["ASK_TEST_PASSWORD"],
                    )
        stop = Event()
        worker = Thread(target=work, args=(runtime, stop), daemon=True)
        worker.start()
        try:
            uvicorn.run(app, host="127.0.0.1", port=8011, access_log=False)
        finally:
            stop.set()
            worker.join()
