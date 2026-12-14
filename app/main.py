"""FastAPI application entry point."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes.administration import router as administration_router
from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.browser_sessions import router as sessions_router
from app.api.routes.document_management import router as document_management_router
from app.api.routes.documents import router as documents_router
from app.api.routes.feedback import router as feedback_router
from app.api.routes.management import invites
from app.api.routes.management import router as management_router
from app.api.routes.rag import router as rag_router
from app.api.routes.retrieval import router as retrieval_router
from app.api.routes.sso import router as sso_router
from app.api.routes.upload import router as upload_router
from app.core.config import get_settings
from app.core.demo import COMPANIES, PRESETS
from app.core.telemetry import RequestTelemetry
from app.services import auth_limits
from app.services.management import ManagementError

# Access loggers include raw URLs and query strings. Use route templates only.
logging.getLogger("uvicorn.access").disabled = True
settings = get_settings()

app = FastAPI(title=settings.app_name, version=settings.app_version)
app.include_router(auth_router)
app.include_router(sessions_router)
app.include_router(sso_router)
app.include_router(audit_router)
app.include_router(rag_router)
app.include_router(retrieval_router)
app.include_router(upload_router)
app.include_router(documents_router)
app.include_router(document_management_router)
app.include_router(management_router)
app.include_router(administration_router)
app.include_router(invites)
app.include_router(feedback_router)
if settings.demo_mode:
    from app.api.routes.demo import router as demo_router

    app.include_router(demo_router)


@app.middleware("http")
async def auth_rate_limit(request: Request, call_next):
    from starlette.concurrency import run_in_threadpool

    group = auth_limits.GROUPS.get(request.url.path.rstrip("/"))
    origin = request.headers.get("origin")
    if (
        request.method == "POST"
        and (
            group
            or request.url.path
            in {"/auth/logout", "/auth/refresh", "/auth/logout-everywhere"}
        )
        and origin
        and origin != get_settings().public_origin
    ):
        return JSONResponse({"detail": "Cross-origin request denied."}, status_code=403)
    if group and request.method == "POST":
        try:
            await run_in_threadpool(
                auth_limits.charge,
                group,
                "ip",
                auth_limits.client_ip(request),
                auth_limits.IP_LIMIT,
            )
        except HTTPException as exc:
            return JSONResponse(
                {"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers
            )
    response = await call_next(request)
    if request.url.path.startswith(
        ("/auth/", "/admin/", "/audit/", "/feedback", "/health")
    ):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(RequestTelemetry)


@app.exception_handler(ManagementError)
async def management_error(_request: Request, error: ManagementError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": str(error)})


# Only static labels and messages may enter validation responses. Pydantic
# errors can include the entire request body, even for a missing field.
_PUBLIC_FIELDS = {
    "tenant_id",
    "email",
    "password",
    "name",
    "content_type",
    "document_id",
}
_VALIDATION_MESSAGES = {
    "missing": "Field required.",
    "json_invalid": "Invalid JSON.",
    "string_type": "Expected a string.",
    "string_too_short": "String is too short.",
    "string_too_long": "String is too long.",
    "too_short": "Value is too short.",
    "too_long": "Value is too long.",
}


@app.exception_handler(RequestValidationError)
async def validation_error(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = []
    for error in exc.errors():
        location = error.get("loc", ())
        source = (
            location[0] if location and location[0] in {"body", "path"} else "request"
        )
        loc = [source]
        if len(location) > 1 and location[1] in _PUBLIC_FIELDS:
            loc.append(location[1])
        kind = error["type"]
        if kind not in _VALIDATION_MESSAGES:
            kind = "invalid"
        details.append(
            {
                "loc": loc,
                "type": kind,
                "msg": _VALIDATION_MESSAGES.get(kind, "Invalid value."),
            }
        )
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/health")
def health_check() -> dict:
    """Return a lightweight signal that the API is available."""

    result = {"status": "ok", "environment": settings.app_env}
    if settings.demo_mode and settings.demo_password_key:
        result["demo_personas"] = {
            name: f"{COMPANIES[company]} · "
            + ("HR" if persona == "hr" else persona.title())
            for name, (company, persona) in PRESETS.items()
        }
    return result
