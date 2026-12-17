import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import init_db
from .deps import get_hindsight
from .routers import feedback, health, incidents, investigate, memory
from .services.hindsight_service import HindsightError

log = logging.getLogger("faultmemento")


def create_app(check_hindsight: bool = True) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app):
        _startup()
        yield

    app = FastAPI(title="FaultMemento API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for r in (health, incidents, investigate, feedback, memory):
        app.include_router(r.router, prefix="/api")

    def _startup() -> None:
        init_db()
        if not check_hindsight:
            return
        hs = get_hindsight()
        if not hs.configured:
            log.warning("Hindsight not configured; Memory ON will report 'unavailable'.")
            return

        def _check() -> None:  # in the background so a slow/unreachable Hindsight never blocks startup
            try:
                created = hs.ensure_bank()
                log.warning("Hindsight bank %s %s", hs.bank_id, "created" if created else "exists")
            except HindsightError as e:
                log.warning("Hindsight unavailable at startup: %s", e)

        threading.Thread(target=_check, daemon=True).start()

    return app


app = create_app()
