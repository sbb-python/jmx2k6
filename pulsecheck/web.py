import asyncio
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from opentelemetry.trace import SpanKind, Status, StatusCode
from sqlalchemy import delete, func, select, text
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
from .database import get_session, upgrade_sqlite_oauth_schema, upgrade_sqlite_run_environment_schema
from .dispatcher import dispatch_outbox
from .jmx_converter import JMeterConversionError, convert_jmeter_to_k6
from .credential_vault import CredentialVaultError, delete_keyring_credentials, store_credentials
from .models import (
    Base,
    EngineConfiguration,
    EnvironmentProfile,
    Microservice,
    OAuthProfile,
    OutboxMessage,
    RunRecord,
    ScenarioDefinition,
    ServiceBaseUrl,
    ServiceEndpoint,
)
from .plan_builder import build_plan_exports
from .run_lifecycle import (
    recover_periodically,
    request_cancellation,
    try_recover_interrupted_runs,
)
from .playwright_integration import (
    PlaywrightIntegrationError,
    RecordingSession,
    build_api_script,
    start_browser_recording,
)
from .schemas import (
    AppConfigResponse,
    CreateRunRequest,
    EngineConfigurationRequest,
    EngineConfigurationResponse,
    EnvironmentProfileListResponse,
    EnvironmentProfileRequest,
    EnvironmentProfileResponse,
    JMeterConversionRequest,
    JMeterConversionResponse,
    MicroserviceListResponse,
    MicroserviceRequest,
    MicroserviceResponse,
    OAuthProfileListResponse,
    OAuthProfileRequest,
    OAuthProfileResponse,
    PlanExportRequest,
    PlanExportResponse,
    PlaywrightApiScriptRequest,
    PlaywrightApiScriptResponse,
    PlaywrightRecordingRequest,
    PlaywrightRecordingResponse,
    RunListResponse,
    RunResponse,
    ServiceBaseUrlResponse,
    ServiceEndpointRequest,
    ServiceEndpointResponse,
    TestCatalogResponse,
    TestFileResponse,
    TestLibraryPathRequest,
    TestLibraryPathResponse,
    TestSourceResponse,
)
from .scenario_plan import ScenarioPlanError, build_plan
from .scenario_schemas import ScenarioRequest, ScenarioResponse
from .telemetry import Telemetry, create_telemetry
from .test_catalog import (
    TestNotRunnableError,
    get_default_test,
    get_test,
    list_test_files,
    require_runnable_test,
)
from .target_policy import (
    LOCAL_TARGET_ORIGINS,
    TargetPolicyError,
    build_service_target_url,
    is_allowed_service_target_url,
    is_allowed_target_url,
    normalize_origin,
    validate_service_base_url,
    target_url_for_base_url,
)
from .worker import run_local_worker

logger = logging.getLogger(__name__)
_PACKAGE_DIR = Path(__file__).parent
_ADVISORY_LOCK_KEY = 9_013_661
_RUNNING_STATUSES = ("QUEUED", "RUNNING")
_ENGINE_CONFIG_ID = "default"


async def _lock_sqlite_writes(session: AsyncSession) -> None:
    if session.bind is not None and session.bind.dialect.name == "sqlite":
        await session.execute(text("BEGIN IMMEDIATE"))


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


def _validated_environment_target(
    base_url: str,
    allowed_target_origins: tuple[str, ...],
) -> str:
    try:
        target_url = target_url_for_base_url(base_url)
    except TargetPolicyError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    if not is_allowed_target_url(target_url, allowed_target_origins):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "The environment origin is not allow-listed. Configure "
                "PULSECHECK_ALLOWED_TARGETS before saving or running this profile."
            ),
        )
    return target_url


def _environment_profile_is_allowed(
    base_url: str,
    allowed_target_origins: tuple[str, ...],
) -> bool:
    try:
        target_url = target_url_for_base_url(base_url)
    except TargetPolicyError:
        return False
    return is_allowed_target_url(target_url, allowed_target_origins)


def _environment_requires_confirmation(base_url: str) -> bool:
    try:
        origin = normalize_origin(base_url)
    except TargetPolicyError:
        return True
    return origin not in LOCAL_TARGET_ORIGINS


def _validated_service_base_url(
    base_url: str,
    allowed_target_origins: tuple[str, ...],
) -> str:
    try:
        normalized = validate_service_base_url(base_url)
    except TargetPolicyError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    if not is_allowed_service_target_url(normalized, allowed_target_origins):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "The service origin is not allow-listed. Configure "
                "PULSECHECK_ALLOWED_TARGETS before saving this base URL."
            ),
        )
    return normalized


def _validate_oauth_token_url(
    token_url: str,
    allowed_target_origins: tuple[str, ...],
) -> str:
    normalized = _validated_service_base_url(
        token_url,
        allowed_target_origins,
    )
    parsed = urlsplit(normalized)
    if parsed.scheme != "https" and parsed.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="OAuth token URLs must use HTTPS except on loopback.",
        )
    return normalized


def _oauth_profile_response(profile: OAuthProfile) -> OAuthProfileResponse:
    return OAuthProfileResponse(
        id=profile.id,
        name=profile.name,
        token_url=profile.token_url,
        grant_type=profile.grant_type,
        credential_store=(
            "keyring" if profile.credentials_encrypted.startswith("keyring:") else "encrypted"
        ),
        client_auth_method=profile.client_auth_method,
        scopes=profile.scopes,
        has_credentials=bool(profile.credentials_encrypted),
    )


def _oauth_credentials_payload(
    payload: OAuthProfileRequest,
    *,
    required: bool,
) -> dict[str, str] | None:
    secret_values = {
        field: (
            value.get_secret_value()
            if value is not None
            else None
        )
        for field in ("client_id", "client_secret", "username", "password")
        if (value := getattr(payload, field)) is not None
    }
    if not secret_values:
        if required:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Credentials are required for the selected OAuth grant."
                ),
            )
        return None
    required_fields = (
        {"client_id", "client_secret", "username", "password"}
        if payload.grant_type == "password"
        else {"client_id", "client_secret"}
    )
    if (
        set(secret_values) != required_fields
        or any(not value or len(value) > 4096 for value in secret_values.values())
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Provide the non-empty credentials required for the selected grant "
                "when creating or replacing credentials."
            ),
        )
    return secret_values


def _store_oauth_credentials(credentials: dict[str, str], storage: str) -> str:
    try:
        return store_credentials(credentials, storage)
    except CredentialVaultError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error


def _cleanup_oauth_keyring(reference: str | None) -> None:
    if reference is None:
        return
    try:
        delete_keyring_credentials(reference)
    except CredentialVaultError:
        logger.exception("Could not remove an obsolete OAuth keyring entry.")


async def _microservice_response(
    session: AsyncSession,
    service: Microservice,
    allowed_target_origins: tuple[str, ...],
) -> MicroserviceResponse:
    base_rows = await session.execute(
        select(ServiceBaseUrl, EnvironmentProfile)
        .join(EnvironmentProfile, EnvironmentProfile.id == ServiceBaseUrl.environment_id)
        .where(ServiceBaseUrl.service_id == service.id)
        .order_by(EnvironmentProfile.name)
    )
    base_urls = [
        ServiceBaseUrlResponse(
            environment_id=base_url.environment_id,
            environment_name=environment.name,
            base_url=base_url.base_url,
            allowed_to_run=is_allowed_service_target_url(
                base_url.base_url,
                allowed_target_origins,
            ),
            requires_confirmation=_environment_requires_confirmation(
                base_url.base_url
            ),
        )
        for base_url, environment in base_rows.all()
    ]
    endpoint_rows = await session.scalars(
        select(ServiceEndpoint)
        .where(ServiceEndpoint.service_id == service.id)
        .order_by(ServiceEndpoint.name)
    )
    endpoints = [
        ServiceEndpointResponse(
            id=endpoint.id,
            service_id=service.id,
            service_name=service.name,
            name=endpoint.name,
            path=endpoint.path,
            method=endpoint.method,
            request_body=(
                json.loads(endpoint.request_body)
                if endpoint.request_body is not None
                else None
            ),
            oauth_profile_id=endpoint.oauth_profile_id,
            effective_oauth_profile_id=(
                endpoint.oauth_profile_id or service.default_oauth_profile_id
            ),
        )
        for endpoint in endpoint_rows.all()
    ]
    return MicroserviceResponse(
        id=service.id,
        name=service.name,
        description=service.description,
        default_oauth_profile_id=service.default_oauth_profile_id,
        base_urls=base_urls,
        endpoints=endpoints,
    )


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
        app.state.allowed_target_origins = config.allowed_target_origins
        app.state.telemetry = create_telemetry()
        app.state.playwright_recordings = {}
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
                    if connection.dialect.name == "sqlite":
                        await connection.run_sync(
                            upgrade_sqlite_run_environment_schema
                        )
                        await connection.run_sync(upgrade_sqlite_oauth_schema)
            await try_recover_interrupted_runs(app.state.session_factory)
            app.state.recovery_task = asyncio.create_task(
                recover_periodically(app.state.session_factory),
                name="pulsecheck-run-recovery",
            )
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
                        config.allowed_target_origins,
                        app.state.telemetry,
                    ),
                    name="pulsecheck-local-worker",
                )
            yield
        finally:
            for task_name in ("recovery_task", "background_task"):
                task = getattr(app.state, task_name, None)
                if task is None:
                    continue
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            if owns_queue_pool and hasattr(app.state, "queue_pool"):
                await app.state.queue_pool.aclose()
            app.state.telemetry.shutdown()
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

    @app.middleware("http")
    async def instrument_http_requests(
        request: Request,
        call_next: Any,
    ) -> Response:
        telemetry: Telemetry | None = getattr(app.state, "telemetry", None)
        if telemetry is None:
            return await call_next(request)
        started = time.perf_counter()
        method = request.method
        with telemetry.tracer.start_as_current_span(
            f"HTTP {method}",
            kind=SpanKind.SERVER,
        ) as span:
            span.set_attribute("http.request.method", method)
            try:
                response = await call_next(request)
            except Exception as error:
                elapsed = time.perf_counter() - started
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR))
                telemetry.record_http_request(method, "unmatched", 500, elapsed)
                raise
            route = request.scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            span.update_name(f"{method} {route_path}")
            span.set_attribute("http.route", route_path)
            span.set_attribute("http.response.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            telemetry.record_http_request(
                method,
                route_path,
                response.status_code,
                time.perf_counter() - started,
            )
            return response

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
            target_description="GET /health on the selected allow-listed environment",
            tools=["k6", "jmeter"],
            max_virtual_users=config.max_virtual_users,
            max_duration_seconds=config.max_duration_seconds,
            max_pending_runs=config.max_pending_runs,
            notice=(
                "Local-only target. Maximum "
                f"{config.max_virtual_users} virtual users and "
                f"{config.max_duration_seconds} seconds; "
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
        return EnvironmentProfileListResponse(
            profiles=[
                EnvironmentProfileResponse(
                    id=profile.id,
                    name=profile.name,
                    base_url=profile.base_url,
                    description=profile.description,
                    allowed_to_run=_environment_profile_is_allowed(
                        profile.base_url,
                        config.allowed_target_origins,
                    ),
                    requires_confirmation=_environment_requires_confirmation(
                        profile.base_url
                    ),
                )
                for profile in profiles.all()
            ]
        )

    @app.post(
        "/api/v1/environments",
        response_model=EnvironmentProfileResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_environment_profile(
        payload: EnvironmentProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> EnvironmentProfileResponse:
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
                _validated_environment_target(
                    payload.base_url,
                    config.allowed_target_origins,
                )
                session.add(profile)
                await session.flush()
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An environment with this name already exists.",
            ) from error
        return EnvironmentProfileResponse(
            id=profile.id,
            name=profile.name,
            base_url=profile.base_url,
            description=profile.description,
            allowed_to_run=True,
            requires_confirmation=_environment_requires_confirmation(
                profile.base_url
            ),
        )

    @app.put(
        "/api/v1/environments/{profile_id}",
        response_model=EnvironmentProfileResponse,
    )
    async def update_environment_profile(
        profile_id: str,
        payload: EnvironmentProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> EnvironmentProfileResponse:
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
                _validated_environment_target(
                    payload.base_url,
                    config.allowed_target_origins,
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
        return EnvironmentProfileResponse(
            id=profile.id,
            name=profile.name,
            base_url=profile.base_url,
            description=profile.description,
            allowed_to_run=True,
            requires_confirmation=_environment_requires_confirmation(
                profile.base_url
            ),
        )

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
            await session.execute(
                delete(ServiceBaseUrl).where(
                    ServiceBaseUrl.environment_id == profile_id
                )
            )
            await session.delete(profile)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/api/v1/oauth-profiles",
        response_model=OAuthProfileListResponse,
    )
    async def list_oauth_profiles(
        session: AsyncSession = Depends(get_session),
    ) -> OAuthProfileListResponse:
        profiles = await session.scalars(
            select(OAuthProfile).order_by(func.lower(OAuthProfile.name))
        )
        return OAuthProfileListResponse(
            profiles=[
                _oauth_profile_response(profile)
                for profile in profiles.all()
            ]
        )

    @app.post(
        "/api/v1/oauth-profiles",
        response_model=OAuthProfileResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_oauth_profile(
        payload: OAuthProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> OAuthProfileResponse:
        token_url = _validate_oauth_token_url(
            payload.token_url,
            config.allowed_target_origins,
        )
        credentials = _oauth_credentials_payload(payload, required=True)
        if credentials is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="OAuth credentials are required.",
            )
        profile = OAuthProfile(
            id=str(uuid4()),
            name=payload.name,
            name_key=payload.name.casefold(),
            token_url=token_url,
            grant_type=payload.grant_type,
            client_auth_method=payload.client_auth_method,
            scopes=payload.scopes,
            credentials_encrypted="",
        )
        new_reference = None
        committed = False
        try:
            async with session.begin():
                duplicate = await session.scalar(
                    select(OAuthProfile.id).where(
                        OAuthProfile.name_key == profile.name_key
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An OAuth profile with this name already exists.",
                    )
                new_reference = _store_oauth_credentials(credentials, payload.credential_store)
                profile.credentials_encrypted = new_reference
                session.add(profile)
                await session.flush()
            committed = True
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An OAuth profile with this name already exists.",
            ) from error
        finally:
            if not committed:
                _cleanup_oauth_keyring(new_reference)
        return _oauth_profile_response(profile)

    @app.put(
        "/api/v1/oauth-profiles/{profile_id}",
        response_model=OAuthProfileResponse,
    )
    async def update_oauth_profile(
        profile_id: str,
        payload: OAuthProfileRequest,
        session: AsyncSession = Depends(get_session),
    ) -> OAuthProfileResponse:
        token_url = _validate_oauth_token_url(
            payload.token_url,
            config.allowed_target_origins,
        )
        credentials = _oauth_credentials_payload(payload, required=False)
        new_reference = None
        old_reference = None
        committed = False
        try:
            async with session.begin():
                await _lock_sqlite_writes(session)
                profile = await session.scalar(
                    select(OAuthProfile).where(OAuthProfile.id == profile_id).with_for_update()
                )
                if profile is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="OAuth profile not found.",
                    )
                duplicate = await session.scalar(
                    select(OAuthProfile.id).where(
                        OAuthProfile.name_key == payload.name.casefold(),
                        OAuthProfile.id != profile_id,
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An OAuth profile with this name already exists.",
                    )
                if profile.grant_type != payload.grant_type and credentials is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Provide new credentials when changing the OAuth grant type.",
                    )
                current_store = (
                    "keyring" if profile.credentials_encrypted.startswith("keyring:") else "encrypted"
                )
                if current_store != payload.credential_store and credentials is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Provide new credentials when changing the credential store.",
                    )
                if credentials is not None and current_store == "keyring":
                    active_run = await session.scalar(
                        select(RunRecord.id)
                        .where(RunRecord.oauth_profile_id == profile_id)
                        .where(RunRecord.status.in_(_RUNNING_STATUSES))
                        .limit(1)
                    )
                    if active_run is not None:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Wait for queued or active runs to finish before replacing keyring credentials.",
                        )
                profile.name = payload.name
                profile.name_key = payload.name.casefold()
                profile.token_url = token_url
                profile.grant_type = payload.grant_type
                profile.client_auth_method = payload.client_auth_method
                profile.scopes = payload.scopes
                if credentials is not None:
                    old_reference = profile.credentials_encrypted
                    new_reference = _store_oauth_credentials(credentials, payload.credential_store)
                    profile.credentials_encrypted = new_reference
                await session.flush()
            committed = True
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An OAuth profile with this name already exists.",
            ) from error
        finally:
            if not committed:
                _cleanup_oauth_keyring(new_reference)
        _cleanup_oauth_keyring(old_reference)
        return _oauth_profile_response(profile)

    @app.delete(
        "/api/v1/oauth-profiles/{profile_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_oauth_profile(
        profile_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        async with session.begin():
            await _lock_sqlite_writes(session)
            profile = await session.scalar(
                select(OAuthProfile).where(OAuthProfile.id == profile_id).with_for_update()
            )
            if profile is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="OAuth profile not found.",
                )
            service_usage = await session.scalar(
                select(Microservice.id)
                .where(Microservice.default_oauth_profile_id == profile_id)
                .limit(1)
            )
            endpoint_usage = await session.scalar(
                select(ServiceEndpoint.id)
                .where(ServiceEndpoint.oauth_profile_id == profile_id)
                .limit(1)
            )
            if service_usage is not None or endpoint_usage is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Remove this OAuth profile from services and endpoints before deleting it.",
                )
            if profile.credentials_encrypted.startswith("keyring:"):
                active_run = await session.scalar(
                    select(RunRecord.id)
                    .where(RunRecord.oauth_profile_id == profile_id)
                    .where(RunRecord.status.in_(_RUNNING_STATUSES))
                    .limit(1)
                )
                if active_run is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Wait for queued or active runs to finish before deleting keyring credentials.",
                    )
            credential_reference = profile.credentials_encrypted
            await session.delete(profile)
        _cleanup_oauth_keyring(credential_reference)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/v1/services", response_model=MicroserviceListResponse)
    async def list_microservices(
        session: AsyncSession = Depends(get_session),
    ) -> MicroserviceListResponse:
        services = await session.scalars(
            select(Microservice).order_by(func.lower(Microservice.name))
        )
        responses = []
        for service in services.all():
            responses.append(
                await _microservice_response(
                    session,
                    service,
                    config.allowed_target_origins,
                )
            )
        return MicroserviceListResponse(services=responses)

    @app.post(
        "/api/v1/services",
        response_model=MicroserviceResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_microservice(
        payload: MicroserviceRequest,
        session: AsyncSession = Depends(get_session),
    ) -> MicroserviceResponse:
        environment_ids = [base.environment_id for base in payload.base_urls]
        if len(environment_ids) != len(set(environment_ids)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A service can have only one base URL per environment.",
            )
        normalized_bases = [
            (
                base.environment_id,
                _validated_service_base_url(
                    base.base_url,
                    config.allowed_target_origins,
                ),
            )
            for base in payload.base_urls
        ]
        service = Microservice(
            id=str(uuid4()),
            name=payload.name,
            name_key=payload.name.casefold(),
            description=payload.description,
            default_oauth_profile_id=payload.default_oauth_profile_id,
        )
        try:
            async with session.begin():
                duplicate = await session.scalar(
                    select(Microservice.id).where(
                        Microservice.name_key == service.name_key
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="A microservice with this name already exists.",
                    )
                if service.default_oauth_profile_id is not None:
                    if await session.get(
                        OAuthProfile,
                        service.default_oauth_profile_id,
                    ) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Select an existing default OAuth profile.",
                        )
                for environment_id, _ in normalized_bases:
                    if await session.get(EnvironmentProfile, environment_id) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Each service base URL must reference an existing environment.",
                        )
                session.add(service)
                for environment_id, base_url in normalized_bases:
                    session.add(
                        ServiceBaseUrl(
                            id=str(uuid4()),
                            service_id=service.id,
                            environment_id=environment_id,
                            base_url=base_url,
                        )
                    )
                await session.flush()
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A microservice with this name or environment already exists.",
            ) from error
        return await _microservice_response(
            session,
            service,
            config.allowed_target_origins,
        )

    @app.put(
        "/api/v1/services/{service_id}",
        response_model=MicroserviceResponse,
    )
    async def update_microservice(
        service_id: str,
        payload: MicroserviceRequest,
        session: AsyncSession = Depends(get_session),
    ) -> MicroserviceResponse:
        environment_ids = [base.environment_id for base in payload.base_urls]
        if len(environment_ids) != len(set(environment_ids)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A service can have only one base URL per environment.",
            )
        normalized_bases = [
            (
                base.environment_id,
                _validated_service_base_url(
                    base.base_url,
                    config.allowed_target_origins,
                ),
            )
            for base in payload.base_urls
        ]
        try:
            async with session.begin():
                service = await session.get(Microservice, service_id)
                if service is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Microservice not found.",
                    )
                duplicate = await session.scalar(
                    select(Microservice.id).where(
                        Microservice.name_key == payload.name.casefold(),
                        Microservice.id != service_id,
                    )
                )
                if duplicate is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="A microservice with this name already exists.",
                    )
                if payload.default_oauth_profile_id is not None:
                    if await session.get(
                        OAuthProfile,
                        payload.default_oauth_profile_id,
                    ) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Select an existing default OAuth profile.",
                        )
                for environment_id, _ in normalized_bases:
                    if await session.get(EnvironmentProfile, environment_id) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Each service base URL must reference an existing environment.",
                        )
                service.name = payload.name
                service.name_key = payload.name.casefold()
                service.description = payload.description
                service.default_oauth_profile_id = payload.default_oauth_profile_id
                await session.execute(
                    delete(ServiceBaseUrl).where(
                        ServiceBaseUrl.service_id == service_id
                    )
                )
                for environment_id, base_url in normalized_bases:
                    session.add(
                        ServiceBaseUrl(
                            id=str(uuid4()),
                            service_id=service.id,
                            environment_id=environment_id,
                            base_url=base_url,
                        )
                    )
                await session.flush()
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A microservice with this name or environment already exists.",
            ) from error
        return await _microservice_response(
            session,
            service,
            config.allowed_target_origins,
        )

    @app.delete(
        "/api/v1/services/{service_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_microservice(
        service_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        async with session.begin():
            service = await session.get(Microservice, service_id)
            if service is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Microservice not found.",
                )
            await session.execute(
                delete(ServiceEndpoint).where(
                    ServiceEndpoint.service_id == service_id
                )
            )
            await session.execute(
                delete(ServiceBaseUrl).where(
                    ServiceBaseUrl.service_id == service_id
                )
            )
            await session.delete(service)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/services/{service_id}/endpoints",
        response_model=ServiceEndpointResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_service_endpoint(
        service_id: str,
        payload: ServiceEndpointRequest,
        session: AsyncSession = Depends(get_session),
    ) -> ServiceEndpointResponse:
        try:
            async with session.begin():
                service = await session.get(Microservice, service_id)
                if service is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Microservice not found.",
                    )
                if payload.oauth_profile_id is not None:
                    if await session.get(OAuthProfile, payload.oauth_profile_id) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Select an existing endpoint OAuth profile.",
                        )
                endpoint = ServiceEndpoint(
                    id=str(uuid4()),
                    service_id=service_id,
                    name=payload.name,
                    name_key=payload.name.casefold(),
                    path=payload.path,
                    method=payload.method,
                    request_body=(
                        json.dumps(
                            payload.request_body,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        if payload.request_body is not None
                        else None
                    ),
                    oauth_profile_id=payload.oauth_profile_id,
                )
                session.add(endpoint)
                await session.flush()
                response = ServiceEndpointResponse(
                    id=endpoint.id,
                    service_id=service.id,
                    service_name=service.name,
                    name=endpoint.name,
                    path=endpoint.path,
                    method=endpoint.method,
                    request_body=payload.request_body,
                    oauth_profile_id=endpoint.oauth_profile_id,
                    effective_oauth_profile_id=(
                        endpoint.oauth_profile_id or service.default_oauth_profile_id
                    ),
                )
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An endpoint with this name already exists for the service.",
            ) from error
        return response

    @app.put(
        "/api/v1/services/{service_id}/endpoints/{endpoint_id}",
        response_model=ServiceEndpointResponse,
    )
    async def update_service_endpoint(
        service_id: str,
        endpoint_id: str,
        payload: ServiceEndpointRequest,
        session: AsyncSession = Depends(get_session),
    ) -> ServiceEndpointResponse:
        try:
            async with session.begin():
                service = await session.get(Microservice, service_id)
                endpoint = await session.get(ServiceEndpoint, endpoint_id)
                if service is None or endpoint is None or endpoint.service_id != service_id:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Service endpoint not found.",
                    )
                if payload.oauth_profile_id is not None:
                    if await session.get(OAuthProfile, payload.oauth_profile_id) is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Select an existing endpoint OAuth profile.",
                        )
                endpoint.name = payload.name
                endpoint.name_key = payload.name.casefold()
                endpoint.path = payload.path
                endpoint.method = payload.method
                endpoint.request_body = (
                    json.dumps(
                        payload.request_body,
                        ensure_ascii=False,
                        separators=(",", ":"),
                        allow_nan=False,
                    )
                    if payload.request_body is not None
                    else None
                )
                endpoint.oauth_profile_id = payload.oauth_profile_id
                await session.flush()
                response = ServiceEndpointResponse(
                    id=endpoint.id,
                    service_id=service.id,
                    service_name=service.name,
                    name=endpoint.name,
                    path=endpoint.path,
                    method=endpoint.method,
                    request_body=payload.request_body,
                    oauth_profile_id=endpoint.oauth_profile_id,
                    effective_oauth_profile_id=(
                        endpoint.oauth_profile_id or service.default_oauth_profile_id
                    ),
                )
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An endpoint with this name already exists for the service.",
            ) from error
        return response

    @app.delete(
        "/api/v1/services/{service_id}/endpoints/{endpoint_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_service_endpoint(
        service_id: str,
        endpoint_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        async with session.begin():
            endpoint = await session.get(ServiceEndpoint, endpoint_id)
            if endpoint is None or endpoint.service_id != service_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Service endpoint not found.",
                )
            await session.delete(endpoint)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/v1/scenarios", response_model=list[ScenarioResponse])
    async def list_scenarios(
        session: AsyncSession = Depends(get_session),
    ) -> list[ScenarioResponse]:
        scenarios = await session.scalars(
            select(ScenarioDefinition).order_by(func.lower(ScenarioDefinition.name))
        )
        return [
            ScenarioResponse(id=scenario.id, **scenario.definition)
            for scenario in scenarios.all()
        ]

    async def save_scenario(
        payload: ScenarioRequest,
        session: AsyncSession,
        scenario_id: str | None = None,
    ) -> ScenarioResponse:
        try:
            async with session.begin():
                scenario = (
                    await session.get(ScenarioDefinition, scenario_id)
                    if scenario_id is not None else None
                )
                if scenario_id is not None and scenario is None:
                    raise HTTPException(status_code=404, detail="Scenario not found.")
                endpoint_ids = {step.endpoint_id for step in payload.steps}
                existing_ids = set(
                    (await session.scalars(
                        select(ServiceEndpoint.id).where(ServiceEndpoint.id.in_(endpoint_ids))
                    )).all()
                )
                if endpoint_ids != existing_ids:
                    raise HTTPException(
                        status_code=422,
                        detail="Every scenario step must reference an existing endpoint.",
                    )
                if scenario is None:
                    scenario = ScenarioDefinition(id=str(uuid4()))
                    session.add(scenario)
                scenario.name = payload.name
                scenario.name_key = payload.name.casefold()
                scenario.definition = payload.model_dump(mode="json")
                await session.flush()
                response = ScenarioResponse(id=scenario.id, **scenario.definition)
        except IntegrityError as error:
            raise HTTPException(
                status_code=409, detail="A scenario with this name already exists."
            ) from error
        return response

    @app.post("/api/v1/scenarios", response_model=ScenarioResponse, status_code=201)
    async def create_scenario(
        payload: ScenarioRequest,
        session: AsyncSession = Depends(get_session),
    ) -> ScenarioResponse:
        return await save_scenario(payload, session)

    @app.put("/api/v1/scenarios/{scenario_id}", response_model=ScenarioResponse)
    async def update_scenario(
        scenario_id: str,
        payload: ScenarioRequest,
        session: AsyncSession = Depends(get_session),
    ) -> ScenarioResponse:
        return await save_scenario(payload, session, scenario_id)

    @app.delete("/api/v1/scenarios/{scenario_id}", status_code=204)
    async def delete_scenario(
        scenario_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        async with session.begin():
            scenario = await session.get(ScenarioDefinition, scenario_id)
            if scenario is None:
                raise HTTPException(status_code=404, detail="Scenario not found.")
            await session.delete(scenario)
        return Response(status_code=204)

    @app.post("/api/v1/plans/export", response_model=PlanExportResponse)
    async def export_plan(payload: PlanExportRequest) -> PlanExportResponse:
        if (
            payload.virtual_users > config.max_virtual_users
            or payload.duration_seconds > config.max_duration_seconds
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "The plan exceeds the configured run ceiling of "
                    f"{config.max_virtual_users} virtual users and "
                    f"{config.max_duration_seconds} seconds."
                ),
            )
        return build_plan_exports(payload)

    @app.post(
        "/api/v1/playwright/api-script",
        response_model=PlaywrightApiScriptResponse,
    )
    async def create_playwright_api_script(
        payload: PlaywrightApiScriptRequest,
    ) -> PlaywrightApiScriptResponse:
        if not is_allowed_service_target_url(
            payload.target_url,
            config.allowed_target_origins,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "The API script target must use an allow-listed service origin "
                    "and a safe path without query or fragment."
                ),
            )
        endpoint_name = Path(urlsplit(payload.target_url).path).name or "request"
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", endpoint_name).strip("-_")
        return PlaywrightApiScriptResponse(
            file_name=f"playwright-{safe_name or 'request'}.py",
            source=build_api_script(
                payload.target_url,
                payload.http_method,
                payload.request_body,
            ),
        )

    @app.post(
        "/api/v1/playwright/recordings",
        response_model=PlaywrightRecordingResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def start_playwright_recording(
        payload: PlaywrightRecordingRequest,
        request: Request,
    ) -> PlaywrightRecordingResponse:
        if not is_allowed_service_target_url(
            payload.target_url,
            config.allowed_target_origins,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "The recording target must use an allow-listed service origin "
                    "and a safe path without query or fragment."
                ),
            )
        active_sessions = request.app.state.playwright_recordings.values()
        if any(recording.status == "RUNNING" for recording in active_sessions):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A Playwright recording is already running.",
            )
        try:
            recording = start_browser_recording(
                payload.name,
                payload.target_url,
                config.playwright_recordings_dir,
            )
        except PlaywrightIntegrationError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from error
        request.app.state.playwright_recordings[recording.recording_id] = recording
        return PlaywrightRecordingResponse(**recording.response())

    @app.get(
        "/api/v1/playwright/recordings/{recording_id}",
        response_model=PlaywrightRecordingResponse,
    )
    async def read_playwright_recording(
        recording_id: str,
        request: Request,
    ) -> PlaywrightRecordingResponse:
        recording: RecordingSession | None = (
            request.app.state.playwright_recordings.get(recording_id)
        )
        if recording is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The Playwright recording session was not found.",
            )
        try:
            return PlaywrightRecordingResponse(**recording.response())
        except PlaywrightIntegrationError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from error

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

    @app.post(
        "/api/v1/tests/convert-to-k6",
        response_model=JMeterConversionResponse,
    )
    async def convert_test_to_k6(
        payload: JMeterConversionRequest,
        request: Request,
    ) -> JMeterConversionResponse:
        try:
            test = get_test(payload.test_id, request.app.state.test_dirs["jmeter"])
        except TestNotRunnableError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(error),
            ) from error
        except OSError as error:
            logger.exception("Could not read the configured JMeter test library.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The configured JMeter test library is unavailable.",
            ) from error
        if test.tool != "jmeter":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Select a JMeter .jmx plan to convert.",
            )
        if not test.previewable:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="This JMeter plan is too large to convert.",
            )
        try:
            source = test.file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The selected JMeter plan is not valid UTF-8 text.",
            ) from error
        except OSError as error:
            logger.exception("Could not read JMeter plan %s.", test.path)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The selected JMeter plan could not be read.",
            ) from error
        try:
            conversion = convert_jmeter_to_k6(source)
        except JMeterConversionError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        return JMeterConversionResponse(
            file_name=f"{Path(test.path).stem}-k6.js",
            source=conversion.source,
            warnings=conversion.warnings,
            converted_samplers=conversion.converted_samplers,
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

    @app.post("/api/v1/runs/{run_id}/cancel", response_model=RunResponse)
    async def cancel_run(
        run_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> RunRecord:
        async with session.begin():
            await _lock_sqlite_writes(session)
            await request_cancellation(session, run_id)
            run = await session.get(RunRecord, run_id)
            if run is None:
                raise HTTPException(status_code=404, detail="Run not found.")
            if run.status in {"COMPLETED", "FAILED"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The run has already finished.",
                )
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
        if (
            payload.virtual_users > config.max_virtual_users
            or payload.duration_seconds > config.max_duration_seconds
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "The run exceeds the configured ceiling of "
                    f"{config.max_virtual_users} virtual users and "
                    f"{config.max_duration_seconds} seconds."
                ),
            )
        try:
            test = None
            if payload.saved_scenario_id is None:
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

        async with session.begin():
            await _lock_sqlite_writes(session)
            environment_name = "Local machine"
            target_url = "http://127.0.0.1:8080/health"
            endpoint_name = "Local health check"
            http_method = "GET"
            request_body = None
            oauth_profile_id = None
            scenario_plan = None
            if payload.saved_scenario_id is not None:
                try:
                    scenario_plan = await build_plan(
                        session,
                        payload.saved_scenario_id,
                        payload.environment_id,
                        config.allowed_target_origins,
                    )
                except ScenarioPlanError as error:
                    raise HTTPException(status_code=error.status_code, detail=str(error)) from error
                profile = await session.get(EnvironmentProfile, payload.environment_id)
                if profile is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Select an existing environment profile.",
                    )
                environment_name = profile.name
                target_url = scenario_plan["steps"][0]["url"]
                endpoint_name = scenario_plan["name"]
                http_method = scenario_plan["steps"][0]["method"]
                if (
                    any(step["method"] != "GET" for step in scenario_plan["steps"])
                    and not payload.confirm_non_get
                ):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Explicit confirmation is required for non-GET service requests.",
                    )
            elif payload.environment_id is not None:
                profile = await session.get(
                    EnvironmentProfile,
                    payload.environment_id,
                )
                if profile is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Select an existing environment profile.",
                    )
                target_url = _validated_environment_target(
                    profile.base_url,
                    config.allowed_target_origins,
                )
                environment_name = profile.name
            if payload.endpoint_id is not None:
                if payload.environment_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Select an environment before running a service endpoint.",
                    )
                endpoint = await session.get(
                    ServiceEndpoint,
                    payload.endpoint_id,
                )
                if endpoint is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Select an existing service endpoint.",
                    )
                service = await session.get(Microservice, endpoint.service_id)
                base_url = await session.scalar(
                    select(ServiceBaseUrl.base_url).where(
                        ServiceBaseUrl.service_id == endpoint.service_id,
                        ServiceBaseUrl.environment_id == payload.environment_id,
                    )
                )
                if service is None or base_url is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="The selected service has no base URL for this environment.",
                    )
                try:
                    target_url = build_service_target_url(base_url, endpoint.path)
                except TargetPolicyError as error:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="The selected service endpoint has an invalid target URL.",
                    ) from error
                if not is_allowed_service_target_url(
                    target_url,
                    config.allowed_target_origins,
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="The selected service endpoint origin is not allow-listed.",
                    )
                endpoint_name = endpoint.name
                http_method = endpoint.method
                request_body = endpoint.request_body
                oauth_profile_id = (
                    endpoint.oauth_profile_id or service.default_oauth_profile_id
                )
                if oauth_profile_id is not None:
                    oauth_profile = await session.scalar(
                        select(OAuthProfile.id)
                        .where(OAuthProfile.id == oauth_profile_id)
                        .with_for_update()
                    )
                    if oauth_profile is None:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="The selected OAuth profile is no longer available.",
                        )
                if http_method != "GET" and not payload.confirm_non_get:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Explicit confirmation is required for non-GET service requests.",
                    )
            run = RunRecord(
                id=str(uuid4()),
                tool=payload.tool,
                scenario_id=test.id if test else "saved-scenario",
                scenario_plan=scenario_plan,
                environment_id=payload.environment_id,
                environment_name=environment_name,
                target_url=target_url,
                endpoint_id=payload.endpoint_id,
                endpoint_name=endpoint_name,
                http_method=http_method,
                request_body=request_body,
                oauth_profile_id=oauth_profile_id,
                status="QUEUED",
                virtual_users=payload.virtual_users,
                duration_seconds=payload.duration_seconds,
                thresholds=payload.thresholds.model_dump(exclude_none=True) if payload.thresholds else None,
                load_profile=payload.load_profile.model_dump() if payload.load_profile else None,
                created_at=datetime.now(timezone.utc),
            )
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
