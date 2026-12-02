import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import engine
from app.api.v1.router import api_router


async def _seed_training_types(session: AsyncSession) -> None:
    """Seed reference training types if the table is empty."""
    from app.models.training_type import TrainingType
    count_result = await session.execute(select(func.count()).select_from(TrainingType))
    if count_result.scalar() == 0:
        session.add_all([
            TrainingType(code="biot",    name_ru="Безопасность и охрана труда",    name_short="БиОТ",    validity_years=1),
            TrainingType(code="ptm",     name_ru="Пожарно-технический минимум",     name_short="ПТМ",     validity_years=3),
            TrainingType(code="prombez", name_ru="Промышленная безопасность",        name_short="ПромБез", validity_years=1),
            TrainingType(code="elektro", name_ru="Электробезопасность",             name_short="ЭлБез",   validity_years=1),
            TrainingType(code="go",      name_ru="Гражданская оборона",             name_short="ГО",      validity_years=1, is_active=False),
        ])
        await session.commit()


async def _asbr_schedule_loop() -> None:
    """Ночная синхронизация сотрудников с ASBR (корпоративная установка).
    Проверка раз в 10 минут; запустит один воркер — второй упрётся в
    advisory-lock или увидит, что сегодня уже запускали."""
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.services.asbr.sync import maybe_run_scheduled
    factory = async_sessionmaker(engine, expire_on_commit=False)
    while True:
        await asyncio.sleep(600)
        try:
            await maybe_run_scheduled(factory)
        except Exception:  # noqa: BLE001 — цикл не должен умирать
            logging.getLogger(__name__).exception("ASBR scheduled sync failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup — schema is managed exclusively by Alembic now
    # (`alembic upgrade head`, run as a deploy step). The app no longer
    # creates/alters tables itself; see alembic/versions/0001_base_schema.py
    # for why that matters.
    async with AsyncSession(engine) as session:
        await _seed_training_types(session)
    task = asyncio.create_task(_asbr_schedule_loop()) if settings.asbr_enabled else None
    yield
    # Shutdown
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    await engine.dispose()


app = FastAPI(
    title="Ozen-Prom LMS API",
    description="LMS platform for occupational safety training",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routes
app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    return {"status": "ok", "version": "1.0.0"}
