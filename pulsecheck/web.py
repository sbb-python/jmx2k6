import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator, Literal
from uuid import uuid4

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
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
from .models import (
    Base,
    EngineConfiguration,
    EnvironmentProfile,
    OutboxMessage,
    RunRecord,
)
from .plan_builder import build_plan_exports
from .schemas import (
    AppConfigResponse,
    CreateRunRequest,
    EngineConfigurationRequest,
    EngineConfigurationResponse,
    EnvironmentProfileListResponse,
    EnvironmentProfileRequest,
    EnvironmentProfileResponse,
    PlanExportRequest,
    PlanExportResponse,
    RunListResponse,
    RunResponse,
    TestCatalogResponse,
    TestFileResponse,
    TestLibraryPathRequest,
    TestLibraryPathResponse,
    TestSourceResponse,
)
from .test_catalog import (
    TestNotRunnableError,
    get_default_test,
    get_test,
    list_test_files,
    require_runnable_test,
)
from .worker import run_local_worker

logger = logging.getLogger(__name__)
_PACKAGE_DIR = Path(__file__).parent
_ADVISORY_LOCK_KEY = 9_013_661
_RUNNING_STATUSES = ("QUEUED", "RUNNING")
_ENGINE_CONFIG_ID = "default"


def _validate_executable_path(
    path_value: str | None,
    engine: Literal["k6", "jmeter"],
) -> str | None:
    if path_value is None:
        return None

    path = Path(path_value).expanduser()
    allowed_names = {
        "k6": {"k6", "k6.exe"},
        "jmeter": {"jmeter", "jmeter.bat", "jmeter.cmd", "jmeter.exe", "jmeter.sh"},
    }
    expected_names = {
        "k6": "`k6` or `k6.exe`",
        "jmeter": (
            "a JMeter launcher (`jmeter`, `jmeter.bat`, `jmeter.cmd`, "
            "`jmeter.exe`, or `jmeter.sh`)"
        ),
    }
    if path.name.casefold() not in allowed_names[engine]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Choose {expected_names[engine]}.",
        )
    if not path.is_absolute():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter an absolute path to the executable.",
        )
    try:
        resolved_path = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The selected executable path does not exist.",
        ) from error
    if not resolved_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The selected executable path is not a file.",
        )
    return str(resolved_path)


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
        app.state.test_dirs = config.tests_directories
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
                    run_local_worker(
                        app.state.session_factory,
                        config.tests_directories,
                        lambda tool: app.state.test_dirs[tool],
                    ),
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

    @app.get(
        "/api/v1/engine-config",
        response_model=EngineConfigurationResponse,
    )
    async def read_engine_configuration(
        session: AsyncSession = Depends(get_session),
    ) -> EngineConfigurationResponse:
        configuration = await session.get(
            EngineConfiguration,
            _ENGINE_CONFIG_ID,
        )
        return EngineConfigurationResponse(
            k6_path=configuration.k6_path if configuration is not None else None,
            jmeter_path=(
                configuration.jmeter_path if configuration is not None else None
            ),
        )

    @app.put(
        "/api/v1/engine-config",
        response_model=EngineConfigurationResponse,
    )
    async def update_engine_configuration(
        payload: EngineConfigurationRequest,
        session: AsyncSession = Depends(get_session),
    ) -> EngineConfigurationResponse:
        k6_path = _validate_executable_path(payload.k6_path, "k6")
        jmeter_path = _validate_executable_path(payload.jmeter_path, "jmeter")
        async with session.begin():
            configuration = await session.get(
                EngineConfiguration,
                _ENGINE_CONFIG_ID,
            )
            if configuration is None:
                configuration = EngineConfiguration(id=_ENGINE_CONFIG_ID)
                session.add(configuration)
            configuration.k6_path = k6_path
            configuration.jmeter_path = jmeter_path
            await session.flush()
        return EngineConfigurationResponse(
            k6_path=k6_path,
            jmeter_path=jmeter_path,
        )

    @app.get(
        "/api/v1/environments",
        response_model=EnvironmentProfileListResponse,
    )
    async def list_environment_profiles(
        session: AsyncSession = Depends(get_session),
    ) -> EnvironmentProfileListResponse:
        profiles = await session.scalars(
            select(EnvironmentProfile).order_by(
                func.lower(EnvironmentProfile.name),
                EnvironmentProfile.id,
            )
        )
        return EnvironmentProfileListResponse(profiles=list(profiles.all()))

    @app.post(
        "/api/v1/environments",
        response_model=EnvironmentProfileResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_environment_profile(
        payload: EnvironmentProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> EnvironmentProfile:
        profile = EnvironmentProfile(
            id=str(uuid4()),
            name=payload.name,
            name_key=payload.name.casefold(),
            base_url=payload.base_url,
            description=payload.description,
        )
        try:
            async with session.begin():
                duplicate = await session.scalar(
                    select(EnvironmentProfile.id).where(
                        EnvironmentProfile.name_key == profile.name_key
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An environment with this name already exists.",
                    )
                session.add(profile)
                await session.flush()
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An environment with this name already exists.",
            ) from error
        return profile

    @app.put(
        "/api/v1/environments/{profile_id}",
        response_model=EnvironmentProfileResponse,
    )
    async def update_environment_profile(
        profile_id: str,
        payload: EnvironmentProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> EnvironmentProfile:
        try:
            async with session.begin():
                profile = await session.get(EnvironmentProfile, profile_id)
                if profile is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Environment profile not found.",
                    )
                name_key = payload.name.casefold()
                duplicate = await session.scalar(
                    select(EnvironmentProfile.id).where(
                        EnvironmentProfile.name_key == name_key,
                        EnvironmentProfile.id != profile_id,
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An environment with this name already exists.",
                    )
                profile.name = payload.name
                profile.name_key = name_key
                profile.base_url = payload.base_url
                profile.description = payload.description
                await session.flush()
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An environment with this name already exists.",
            ) from error
        return profile

    @app.delete(
        "/api/v1/environments/{profile_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_environment_profile(
        profile_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        async with session.begin():
            profile = await session.get(EnvironmentProfile, profile_id)
            if profile is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Environment profile not found.",
                )
            await session.delete(profile)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/v1/plans/export", response_model=PlanExportResponse)
    async def export_plan(payload: PlanExportRequest) -> PlanExportResponse:
        return build_plan_exports(payload)

    @app.get("/api/v1/tests", response_model=TestCatalogResponse)
    async def read_test_catalog(
        request: Request,
        tool: Literal["k6", "jmeter"] | None = None,
    ) -> TestCatalogResponse:
        selected_tools = [tool] if tool is not None else ["k6", "jmeter"]
        tests = []
        truncated = False
        try:
            for selected_tool in selected_tools:
                catalog, was_truncated = list_test_files(
                    request.app.state.test_dirs[selected_tool]
                )
                tests.extend(
                    test for test in catalog if test.tool == selected_tool
                )
                truncated = truncated or was_truncated
        except OSError as error:
            logger.exception("Could not read the configured test library.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The configured test library is unavailable.",
            ) from error
        if tool is not None:
            tests_dir = request.app.state.test_dirs[tool]
        elif (
            request.app.state.test_dirs["k6"]
            == request.app.state.test_dirs["jmeter"]
        ):
            tests_dir = request.app.state.test_dirs["k6"]
        else:
            tests_dir = config.tests_dir
        return TestCatalogResponse(
            directory=str(tests_dir.resolve()),
            tests=[
                TestFileResponse(
                    id=test.id,
                    tool=test.tool,
                    name=test.name,
                    path=test.path,
                    description=test.description,
                    runnable=test.runnable,
                    previewable=test.previewable,
                )
                for test in tests
            ],
            truncated=truncated,
        )

    @app.put(
        "/api/v1/tests/library",
        response_model=TestLibraryPathResponse,
    )
    async def update_test_library(
        payload: TestLibraryPathRequest,
        request: Request,
    ) -> TestLibraryPathResponse:
        if request.app.state.uses_arq:
            environment_variables = (
                "PULSECHECK_K6_TESTS_DIR and PULSECHECK_JMETER_TESTS_DIR"
                if payload.tool is None
                else (
                    "PULSECHECK_K6_TESTS_DIR"
                    if payload.tool == "k6"
                    else "PULSECHECK_JMETER_TESTS_DIR"
                )
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Configure {environment_variables} for the API and worker "
                    "when using an external worker."
                ),
            )
        try:
            tests_dir = Path(payload.path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Choose an existing folder on this machine.",
            ) from error
        if not tests_dir.is_dir():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The selected path is not a folder.",
            )
        selected_tools = (
            [payload.tool]
            if payload.tool is not None
            else ["k6", "jmeter"]
        )
        for selected_tool in selected_tools:
            request.app.state.test_dirs[selected_tool] = tests_dir
        return TestLibraryPathResponse(path=str(tests_dir), tool=payload.tool)

    @app.get("/api/v1/tests/{test_id}", response_model=TestSourceResponse)
    async def read_test_source(
        test_id: str,
        request: Request,
        tool: Literal["k6", "jmeter"] | None = None,
    ) -> TestSourceResponse:
        try:
            if tool is not None:
                test = get_test(test_id, request.app.state.test_dirs[tool])
            else:
                test = None
                for tests_dir in request.app.state.test_dirs.values():
                    try:
                        test = get_test(test_id, tests_dir)
                        break
                    except TestNotRunnableError:
                        continue
                if test is None:
                    raise TestNotRunnableError(
                        "The selected test was not found in the test library."
                    )
        except TestNotRunnableError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(error),
            ) from error
        except OSError as error:
            logger.exception("Could not read the configured test library.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The configured test library is unavailable.",
            ) from error
        if not test.previewable:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="This test file is too large to preview.",
            )
        try:
            source = test.file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The selected test is not valid UTF-8 text.",
            ) from error
        except OSError as error:
            logger.exception("Could not read test file %s.", test.path)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The selected test file could not be read.",
            ) from error
        return TestSourceResponse(
            id=test.id,
            tool=test.tool,
            name=test.name,
            path=test.path,
            description=test.description,
            runnable=test.runnable,
            previewable=test.previewable,
            source=source,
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
        try:
            test = (
                get_default_test(
                    payload.tool,
                    request.app.state.test_dirs[payload.tool],
                )
                if payload.test_id is None
                else require_runnable_test(
                    payload.test_id,
                    payload.tool,
                    request.app.state.test_dirs[payload.tool],
                )
            )
        except TestNotRunnableError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        except OSError as error:
            logger.exception("Could not read the configured test library.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The configured test library is unavailable.",
            ) from error

        run = RunRecord(
            id=str(uuid4()),
            tool=payload.tool,
            scenario_id=test.id,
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
