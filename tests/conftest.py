"""Shared fixtures for signed HTTP requests against isolated SQLite."""

from collections.abc import Iterator
from secrets import token_urlsafe

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.passwords import hash_password
from app.db.base import Base
from app.db.models import Tenant, User
from app.db.session import create_session_factory, get_db_session
from app.main import app
from app.services import auth_limits, extraction
from app.services.document_jobs import run_once
from app.services.embeddings import get_embeddings, local_embeddings
from app.services.vector_store import VectorStore, get_vector_store
from parser_worker.child import parse


@pytest.fixture(autouse=True)
def isolated_rate_limits(monkeypatch):
    monkeypatch.setenv("MONITORING_ENABLED", "false")
    client = FakeRedis()
    monkeypatch.setattr(auth_limits, "backend", lambda: client)
    return client


@pytest.fixture
def sessions() -> Iterator[sessionmaker[Session]]:
    # StaticPool keeps this single in-memory database across sequential requests.
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            Base.metadata.create_all(connection)
            connection.commit()
        yield create_session_factory(engine)
    finally:
        engine.dispose()


@pytest.fixture
def vector_store():
    client = QdrantClient(":memory:", force_disable_check_same_thread=True)
    try:
        yield VectorStore(client, "isolated", 32)
    finally:
        client.close()


@pytest.fixture
def file_services(monkeypatch):
    """Replace only the two IPC peers in the isolated test deployment."""
    def parser(kind, data):
        try:
            return parse(kind, data).encode()
        except Exception:
            raise extraction.InvalidDocument from None

    monkeypatch.setattr(extraction, "_scan", lambda data: None)
    monkeypatch.setattr(extraction, "_parse", parser)


@pytest.fixture
def client(sessions, monkeypatch, vector_store, file_services) -> Iterator[TestClient]:
    def request_session() -> Iterator[Session]:
        with sessions() as session:
            yield session

    monkeypatch.setitem(
        app.dependency_overrides, get_vector_store, lambda: vector_store
    )
    monkeypatch.setitem(
        app.dependency_overrides, get_embeddings, lambda: local_embeddings(32)
    )
    monkeypatch.setitem(app.dependency_overrides, get_db_session, request_session)
    monkeypatch.setenv("JWT_SECRET_KEY", token_urlsafe(48))
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    get_settings.cache_clear()
    try:
        with TestClient(app) as http_client:
            # Advance only on demand, after the request and its SQL session end.
            http_client.run_worker = lambda: run_once(
                sessions, get_settings(), vector_store, local_embeddings(32)
            )
            yield http_client
    finally:
        get_settings.cache_clear()


@pytest.fixture
def credentials(sessions) -> dict[str, str]:
    password = token_urlsafe(24)
    with sessions.begin() as session:
        reader = User(
            tenant=Tenant(name="First", slug="first"),
            email="reader@example.test",
            password_hash=hash_password(password),
        )
        session.add(reader)
        session.flush()
        return {
            "tenant_id": reader.tenant_id,
            "email": reader.email,
            "password": password,
        }


@pytest.fixture
def reader_token(client, credentials) -> str:
    response = client.post(
        "/auth/login",
        json={
            "email": credentials["email"],
            "password": credentials["password"],
            "company_slug": "first",
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]
