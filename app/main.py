"""FastAPI app factory.

Keep this file small. Routes live in app/api/. Pipeline runs in
app/generation/.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import events
from app.api import queue_routes, routes
from app.config import get_settings
from app.queue.poller import get_poller
from app.queue.worker import get_worker


def _configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    _configure_logging()
    log = logging.getLogger(__name__)
    log.info("resume-factory starting")
    events.set_loop(asyncio.get_running_loop())
    worker = get_worker()
    poller = get_poller()
    await worker.start()
    await poller.start()
    try:
        yield
    finally:
        await worker.stop()
        await poller.stop()
        log.info("resume-factory shutting down")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Resume Factory",
        description="Personal resume + cover letter + application question generator.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(routes.router)
    app.include_router(queue_routes.router)
    return app


app = create_app()
