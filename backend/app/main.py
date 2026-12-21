from contextlib import asynccontextmanager
import logging
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.collectors.registry import seed_sources
from app.config import BACKEND_DIR, settings
from app.database import SessionLocal, init_db
from app.services.sync import run_sync

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


async def _scheduled_sync() -> None:
    db = SessionLocal()
    try:
        res = await run_sync(db)
        logger.info(
            "Scheduled sync done: fetched=%d created=%d dedup=%d",
            res.total_fetched,
            res.total_created,
            res.total_deduplicated,
        )
    except Exception:
        logger.exception("Scheduled sync failed")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_sources(db)

    scheduler: AsyncIOScheduler | None = None
    if settings.auto_sync_minutes > 0:
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            _scheduled_sync,
            trigger="interval",
            minutes=settings.auto_sync_minutes,
            id="periodic_sync",
            replace_existing=True,
        )
        scheduler.start()
        logger.info("APScheduler started (every %d min)", settings.auto_sync_minutes)

    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(title="Job Radar API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

DIST_DIR = (BACKEND_DIR.parent / "frontend" / "dist").resolve()
if DIST_DIR.is_dir():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return {"detail": "Not Found"}
        candidate = (DIST_DIR / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(DIST_DIR)):
            return FileResponse(candidate)
        return FileResponse(DIST_DIR / "index.html")
