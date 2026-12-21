import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator
from uuid import uuid4

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response
import uvicorn

from .config import Settings, get_settings
from .database import get_session
from .dispatcher import dispatch_outbox
from .models import Base, OutboxMessage, RunRecord
from .schemas import (
    AppConfigResponse,
    CreateRunRequest,
    RunListResponse,
    RunResponse,
)
from .worker import run_local_worker

logger = logging.getLogger(__name__)
_PACKAGE_DIR = Path(__file__).parent
_ADVISORY_LOCK_KEY = 9_013_661
_RUNNING_STATUSES = ("QUEUED", "RUNNING")


def create_app(
    settings: Settings | None = None,
    *,
    queue_pool: Any = None,
    create_schema: bool = False,
) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        engine = create_async_engine(config.database_url, pool_pre_ping=True)
        app.state.engine = engine
        app.state.session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        uses_arq = config.redis_url is not None or queue_pool is not None
        owns_queue_pool = uses_arq and queue_pool is None
        app.state.uses_arq = uses_arq
        try:
            if owns_queue_pool:
                if config.redis_url is None:
                    raise RuntimeError("REDIS_URL is required when using the ARQ queue.")
                app.state.queue_pool = await create_pool(
                    RedisSettings.from_dsn(config.redis_url)
                )
            elif uses_arq:
                app.state.queue_pool = queue_pool
            if create_schema or config.database_url.startswith("sqlite+"):
                async with engine.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)
            if uses_arq:
                app.state.background_task = asyncio.create_task(
                    dispatch_outbox(
                        app.state.session_factory,
                        app.state.queue_pool,
                    ),
                    name="pulsecheck-outbox-dispatcher",
                )
            else:
                app.state.background_task = asyncio.create_task(
                    run_local_worker(app.state.session_factory),
                    name="pulsecheck-local-worker",
                )
            yield
        finally:
            if hasattr(app.state, "background_task"):
                app.state.background_task.cancel()
                try:
                    await app.state.background_task
                except asyncio.CancelledError:
                    pass
            if owns_queue_pool and hasattr(app.state, "queue_pool"):
                await app.state.queue_pool.aclose()
            await engine.dispose()

    app = FastAPI(
        title="PulseCheck",
        description="Local-only performance test orchestration API.",
        version="0.3.0",
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"],
    )
    app.mount(
        "/static",
        StaticFiles(directory=_PACKAGE_DIR / "static"),
        name="static",
    )
    templates = Jinja2Templates(directory=_PACKAGE_DIR / "templates")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "UP"}

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index(request: Request) -> Response:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={},
        )

    @app.get("/api/v1/config", response_model=AppConfigResponse)
    async def read_config() -> AppConfigResponse:
        return AppConfigResponse(
            mode="LOCAL",
            scenario_id="local-health-check",
            scenario_name="Local API health check",
            target_description="GET 127.0.0.1:8080/health",
            tools=["k6", "jmeter"],
            max_virtual_users=3,
            max_duration_seconds=30,
            max_pending_runs=config.max_pending_runs,
            notice=(
                "Local-only target. Maximum 3 virtual users and 30 seconds; "
                "one run is executed at a time."
            ),
        )

    @app.get("/api/v1/runs", response_model=RunListResponse)
    async def list_runs(
        session: AsyncSession = Depends(get_session),
    ) -> RunListResponse:
        result = await session.scalars(
            select(RunRecord)
            .order_by(RunRecord.created_at.desc())
            .limit(50)
        )
        return RunListResponse(runs=list(result.all()))

    @app.get("/api/v1/runs/{run_id}", response_model=RunResponse)
    async def get_run(
        run_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> RunRecord:
        run = await session.get(RunRecord, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return run

    @app.post(
        "/api/v1/runs",
        response_model=RunResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def create_run(
        payload: CreateRunRequest,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> RunRecord:
        run = RunRecord(
            id=str(uuid4()),
            tool=payload.tool,
            scenario_id="local-health-check",
            status="QUEUED",
            virtual_users=payload.virtual_users,
            duration_seconds=payload.duration_seconds,
            created_at=datetime.now(timezone.utc),
        )
        async with session.begin():
            if session.bind is not None and session.bind.dialect.name == "postgresql":
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": _ADVISORY_LOCK_KEY},
                )
            queued_count = await session.scalar(
                select(func.count())
                .select_from(RunRecord)
                .where(RunRecord.status.in_(_RUNNING_STATUSES))
            )
            if (queued_count or 0) >= config.max_pending_runs:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="The run queue is full. Wait for a queued run to finish.",
                )
            session.add(run)
            if request.app.state.uses_arq:
                session.add(
                    OutboxMessage(
                        run_id=run.id,
                        created_at=run.created_at,
                        attempts=0,
                    )
                )
            await session.flush()

        return run

    return app


app = create_app()


async def _check_database(settings: Settings) -> None:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


def main() -> int:
    settings = get_settings()
    try:
        asyncio.run(_check_database(settings))
    except SQLAlchemyError as error:
        raise RuntimeError(
            "Cannot connect to the configured database. Verify DATABASE_URL; "
            "see README.md."
        ) from error
    uvicorn.run(
        "pulsecheck.web:app",
        host="127.0.0.1",
        port=8080,
        reload=False,
        workers=1,
    )
    return 0
