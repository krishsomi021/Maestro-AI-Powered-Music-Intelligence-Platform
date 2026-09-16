import logging

import redis.asyncio
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.db.async_session import engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

# Forward-note for Session 3: root_path="/api" (planned for the FastAPI app) does
# NOT change the paths the app actually serves — it only rewrites paths in the
# OpenAPI schema and generated links. Kubelet probes (Session 4) must still target
# /health and /health/ready directly, never /api/health.


async def _check_postgres() -> None:
    """SELECT 1 on the shared app.db.async_session engine. Uses its own connection,
    not the per-test rolled-back transaction from conftest.py — fine here since this
    is a read-only check with no writes to isolate."""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def _check_redis() -> None:
    client = redis.asyncio.from_url(settings.celery_broker_url, decode_responses=True)
    try:
        await client.ping()
    finally:
        await client.aclose()


@router.get("")
async def liveness():
    """Liveness: 200 if the process is up. Deliberately does NOT touch Postgres or
    Redis — a DB blip must not trigger a restart storm that cannot fix a DB blip."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness():
    """Readiness: checks Postgres and Redis reachability. 503 if either is down,
    naming which dependency failed."""
    try:
        await _check_postgres()
    except Exception as exc:
        logger.warning("readiness check failed: postgres unreachable: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "error": f"postgres unreachable: {exc}"},
        )

    try:
        await _check_redis()
    except Exception as exc:
        logger.warning("readiness check failed: redis unreachable: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "error": f"redis unreachable: {exc}"},
        )

    return {"status": "ready"}
