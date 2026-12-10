import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config.settings import get_settings
from app.errors import AppError
from app.routers import (
    activity,
    companies,
    debates,
    explain,
    forecasts,
    health,
    market,
    portfolio,
    research,
    risk,
    shield,
    shock,
    watchlist,
)
from app.schemas import ApiErrorEnvelope, ErrorDetail

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("signaldesk.api")


def _request_id_from(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict | None = None,
) -> JSONResponse:
    rid = _request_id_from(request)
    body = ApiErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            details=details or {},
            request_id=rid,
        )
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Cron-Secret"],
    )

    @app.middleware("http")
    async def request_id_and_logging_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = rid
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            logger.exception(
                "request_id=%s method=%s path=%s status=500 latency_ms=%d",
                rid,
                request.method,
                request.url.path,
                elapsed_ms,
            )
            raise
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = rid
        logger.info(
            "request_id=%s method=%s path=%s status=%d latency_ms=%d",
            rid,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "Request validation failed.",
            {"errors": exc.errors()},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        code_map = {
            401: "UNAUTHENTICATED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "LIMIT_VIOLATION",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMITED",
            503: "UPSTREAM_UNAVAILABLE",
        }
        code = code_map.get(exc.status_code, "INTERNAL")
        msg = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _error_response(request, exc.status_code, code, msg)

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error request_id=%s: %s", _request_id_from(request), exc)
        return _error_response(request, 500, "INTERNAL", "An internal server error occurred.")

    app.include_router(health.router)
    app.include_router(market.router)
    app.include_router(companies.router)
    app.include_router(watchlist.router)
    app.include_router(forecasts.router)
    app.include_router(portfolio.router)
    app.include_router(risk.router)
    app.include_router(activity.router)
    app.include_router(research.router)
    app.include_router(debates.router)
    app.include_router(shield.router)
    app.include_router(shock.router)
    app.include_router(explain.router)

    return app


app = create_app()
