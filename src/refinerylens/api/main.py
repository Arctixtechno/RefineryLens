"""FastAPI application factory.

Run locally with ``uvicorn refinerylens.api.main:app --reload``.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from refinerylens.api import schemas as s
from refinerylens.api.config import Settings
from refinerylens.api.engine import EngineBackend, get_engine
from refinerylens.api.routes import router
from refinerylens.api.service import BadInput, NotFound, Service

VERSION = "0.1.0"


def create_app(engine: EngineBackend | None = None, settings: Settings | None = None) -> FastAPI:
    app = FastAPI(
        title="RefineryLens API",
        version=VERSION,
        description=(
            "What a crude oil is worth to each US refinery, and where every barrel should go. "
            "Authenticate with the `X-API-Key` header. " + s.DISCLAIMER
        ),
    )
    app.state.settings = settings or Settings.from_env()
    app.state.service = Service(engine or get_engine())

    if app.state.settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(app.state.settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["X-API-Key", "Content-Type"],
        )

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(BadInput)
    async def _bad_input(_: Request, exc: BadInput) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/health", response_model=s.Health, tags=["meta"])
    def health() -> s.Health:
        return s.Health(
            engine=app.state.service.engine.name,
            auth=app.state.settings.auth_mode,
            version=VERSION,
        )

    app.include_router(router)
    return app


app = create_app()
