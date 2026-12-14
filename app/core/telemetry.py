"""Fixed-cardinality, content-free request events and minute histograms."""

import asyncio
import json
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from uuid import uuid4

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.services.capacity import disks

log = logging.getLogger("uvicorn.telemetry")
BUCKETS = (1, 2, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000)
PREFIX = "rag:ops:v1:"
LOGIN_ROUTES = ("/auth/login", "/auth/demo/login", "/auth/sso/finish")


@dataclass
class Trace:
    request_id: str = field(default_factory=lambda: str(uuid4()))
    stages: dict[str, float] = field(default_factory=dict)
    failed: bool = False


_current: ContextVar[Trace | None] = ContextVar("trace", default=None)


def request_id():
    trace = _current.get()
    return trace.request_id if trace else str(uuid4())


def failed():
    trace = _current.get()
    if trace:
        trace.failed = True


@contextmanager
def stage(label):
    trace = _current.get()
    start = time.perf_counter()
    try:
        yield
    finally:
        if trace:
            trace.stages[label] = round(
                trace.stages.get(label, 0) + (time.perf_counter() - start) * 1000, 3
            )


@lru_cache(maxsize=1)
def metrics_backend(url):
    return Redis.from_url(
        url,
        socket_timeout=0.3,
        socket_connect_timeout=0.3,
        decode_responses=True,
        retry=Retry(NoBackoff(), 0),
    )


def record(trace, route, status):
    client = metrics_backend(get_settings().redis_url)
    key = PREFIX + str(int(time.time() // 60))
    with client.pipeline() as pipe:
        pipe.hincrby(key, "requests")
        if status >= 400 or trace.failed:
            pipe.hincrby(key, "errors")
            if route in LOGIN_ROUTES and status in (401, 403, 429):
                pipe.hincrby(key, "denied")
        for name, value in trace.stages.items():
            bound = next((b for b in BUCKETS if value <= b), "overflow")
            pipe.hincrby(key, f"{name}:{bound}")
        pipe.expire(key, 900)
        pipe.execute()


def worker_heartbeat(settings):
    from app.services.extraction import extract_text

    try:
        ready = extract_text(b"x", "text/plain") == "x"
    except Exception:
        ready = False
    payload = {"file_services_up": ready, "disks": list(disks(settings))}
    metrics_backend(settings.redis_url).set(
        PREFIX + "worker", json.dumps(payload), ex=180
    )


class RequestTelemetry:
    """ASGI wrapper includes streamed responses. Never log raw URLs or headers."""

    def __init__(self, app):
        self.app = app
        # Queue on the event loop, before taking a SQL connection or a worker
        # thread. Keep headroom for audit, auth, and non-search operations.
        self.searches = asyncio.Semaphore(get_settings().search_concurrency)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        trace = Trace()
        token = _current.set(trace)
        status = 500
        started = False

        async def tracked(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = trace.request_id
            await send(message)

        try:
            with stage("http"):
                if scope["path"] in ("/retrieval/search", "/rag/query"):
                    with stage("queue"):
                        await self.searches.acquire()
                    try:
                        await self.app(scope, receive, tracked)
                    finally:
                        self.searches.release()
                else:
                    await self.app(scope, receive, tracked)
        except Exception:
            # Never propagate raw exception text or request data to server logs.
            trace.failed = True
            if started:
                raise RuntimeError("Response stream interrupted.") from None
            await JSONResponse({"detail": "Request failed."}, status_code=500)(
                scope, receive, tracked
            )
        finally:
            _current.reset(token)
            route = getattr(scope.get("route"), "path", "unmatched")
            # The IP limiter can return before routing. Only allow fixed login paths.
            if route == "unmatched" and scope["path"].rstrip("/") in LOGIN_ROUTES:
                route = scope["path"].rstrip("/")
            log.info(
                json.dumps(
                    dict(
                        event="request",
                        request_id=trace.request_id,
                        route=route,
                        status=status,
                        failed=trace.failed or status >= 400,
                        latency_ms=trace.stages,
                    )
                )
            )
            if get_settings().monitoring_enabled:
                try:
                    await run_in_threadpool(record, trace, route, status)
                except Exception:
                    log.warning(
                        json.dumps(
                            dict(
                                event="metrics_unavailable", request_id=trace.request_id
                            )
                        )
                    )
