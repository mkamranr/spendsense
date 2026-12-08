from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

import asyncio
from contextlib import asynccontextmanager

from app.api.v1 import ai, analytics, phase6, auth, cards, categories, categorization, currencies, statements, transactions, users
from app.categorization.merchants import sync_builtin_merchants
from app.core.config import get_settings
from app.core.database import SessionLocal, engine, system_session
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, log

settings = get_settings()
configure_logging(settings.log_level)



async def _maintenance_loop(minutes: int) -> None:
    from app.services.retention_service import run_maintenance

    def once() -> None:
        with system_session() as db:
            run_maintenance(db)

    await asyncio.sleep(30)  # let startup finish first
    while True:
        try:
            await asyncio.to_thread(once)
        except Exception:  # noqa: BLE001 - housekeeping must never take the API down
            log.exception("maintenance.failed")
        await asyncio.sleep(minutes * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    with system_session() as db:
        sync_builtin_merchants(db)
    task = None
    if settings.maintenance_interval_minutes > 0 and settings.environment != "test":
        task = asyncio.create_task(_maintenance_loop(settings.maintenance_interval_minutes))
    yield
    if task:
        task.cancel()


app = FastAPI(
    lifespan=lifespan,
    title=f"{settings.app_name} API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
register_exception_handlers(app)


@app.middleware("http")
async def _no_store(request, call_next):  # noqa: ANN001, ANN201
    """Financial data must not linger in browser or proxy caches."""
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response

if settings.environment == "development":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

api = APIRouter(prefix="/api/v1")
for module in (auth, users, currencies, cards, categories, statements, transactions, analytics, ai):
    api.include_router(module.router)
for router in (categorization.rules, categorization.merchants, categorization.categorization, phase6.recurring,
               phase6.notifications, phase6.reports, phase6.assistant_router, phase6.merchant_analytics):
    api.include_router(router)
app.include_router(api)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}
