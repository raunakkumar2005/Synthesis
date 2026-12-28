"""Application entry point: python -m uvicorn server.main:app --port 8000"""
from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api import analyses, auth, documents, projects, reviews, routes, sharing
from .api.security import OriginCheck
from .config import PROJECT_DIR, Settings
from .services import Services

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = app.state.services = Services(settings)
        services.store.fail_interrupted()
        services.analyses.fail_interrupted()
        # Warm up in a daemon thread so the API is available immediately and
        # shutdown does not wait for the model.
        threading.Thread(target=services.reranker.load, name="reranker-load", daemon=True).start()
        services.reviews.start_schedule()
        yield
        await services.close()

    app = FastAPI(title="Synthesis Research API", version="2.0.0", lifespan=lifespan)
    app.add_middleware(OriginCheck, allowed=frozenset(settings.cors_origins))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for module in (auth, documents, routes, projects, analyses, reviews, sharing):
        app.include_router(module.router)
    # Serve the built frontend, if present. Must come after the API routes.
    dist = PROJECT_DIR / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="site")
    return app


app = create_app()
