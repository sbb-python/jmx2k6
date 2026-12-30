import asyncio
import json
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from arq.connections import RedisSettings
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import get_settings
from .credential_vault import CredentialVaultError
from .k6_runner import K6RunError, MAX_DURATION_SECONDS, RunSettings, run_k6
from .jmeter_runner import JMeterRunError, run_jmeter
from .limits import DEFAULT_THINK_TIME_MS
from .models import EngineConfiguration, OAuthProfile, RunRecord
from .oauth import OAuthTokenError, acquire_oauth_token
from .process_tree import RunCancelled
from .run_lifecycle import (
    CANCELLED_MESSAGE,
    INTERRUPTED_MESSAGE,
    RunMonitor,
    finish_run,
    try_recover_interrupted_runs,
)
from .schemas import metrics_payload
from .reporting import evaluate_thresholds
from .telemetry import Telemetry, create_telemetry
from .test_catalog import (
    TestNotRunnableError,
    get_default_test,
    require_runnable_test,
)
from .target_policy import (
    LOCAL_TARGET_ORIGINS,
    is_allowed_service_target_url,
)

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    ctx["engine"] = engine
    ctx["session_factory"] = async_sessionmaker(engine, expire_on_commit=False)
    ctx["test_dirs"] = settings.tests_directories
    ctx["allowed_target_origins"] = settings.allowed_target_origins
    ctx["telemetry"] = create_telemetry()
    await try_recover_interrupted_runs(ctx["session_factory"])


async def _run_in_thread(
    monitor: RunMonitor,
    function: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    task = asyncio.ensure_future(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancelling the await does not stop the thread or its child process.
        monitor.stop_event.set()
        await asyncio.wait([task])
        if not task.cancelled():
            task.exception()
        raise


async def shutdown(ctx: dict[str, Any]) -> None:
    telemetry = ctx.get("telemetry")
    if telemetry is not None:
        telemetry.shutdown()
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()


async def execute_run(ctx: dict[str, Any], run_id: str) -> None:
    telemetry: Telemetry | None = ctx.get("telemetry")
    if telemetry is None:
        await _execute_run(ctx, run_id)
        return
    with telemetry.tracer.start_as_current_span(
        "pulsecheck.run.execute"
    ) as span:
        span.set_attribute("pulsecheck.run.id", run_id)
        await _execute_run(ctx, run_id)


async def _execute_run(ctx: dict[str, Any], run_id: str) -> None:
    session_factory = ctx["session_factory"]
    claim_id = str(uuid4())
    async with session_factory() as session:
        async with session.begin():
            now = datetime.now(timezone.utc)
            # A conditional update is atomic on SQLite, which ignores FOR UPDATE.
            claimed = await session.execute(
                update(RunRecord)
                .where(RunRecord.id == run_id, RunRecord.status == "QUEUED")
                .values(
                    status="RUNNING",
                    started_at=now,
                    heartbeat_at=now,
                    claim_id=claim_id,
                )
                .execution_options(synchronize_session=False)
            )
            if claimed.rowcount != 1:
                return
            run = await session.get(RunRecord, run_id)
            tool = run.tool
            thresholds = run.thresholds
            telemetry: Telemetry | None = ctx.get("telemetry")
            if telemetry is not None:
                trace.get_current_span().set_attribute("pulsecheck.engine", tool)
            test_id = run.scenario_id
            scenario_plan = run.scenario_plan
            load_profile = run.load_profile or {}
            settings = RunSettings(
                virtual_users=run.virtual_users,
                duration_seconds=run.duration_seconds,
                target_url=run.target_url,
                http_method=run.http_method,
                request_body=run.request_body,
                think_time_ms=load_profile.get("think_time_ms", DEFAULT_THINK_TIME_MS),
                stages=tuple(
                    (stage["duration_seconds"], stage["target_users"])
                    for stage in load_profile.get("stages", ())
                ),
            )
            oauth_profile_id = run.oauth_profile_id
            allowed_target_origins = ctx.get(
                "allowed_target_origins",
                LOCAL_TARGET_ORIGINS,
            )
            target_urls = [run.target_url]
            if scenario_plan is not None:
                target_urls = [step["url"] for step in scenario_plan["steps"]]
            if not all(
                is_allowed_service_target_url(url, allowed_target_origins)
                for url in target_urls
            ):
                run.status = "FAILED"
                run.error_message = (
                    "The stored target is no longer allow-listed; "
                    "the test was not started."
                )
                run.completed_at = datetime.now(timezone.utc)
                logger.warning(
                    "Performance run %s refused because its target is not allow-listed.",
                    run_id,
                )
                if telemetry is not None:
                    trace.get_current_span().set_status(
                        Status(StatusCode.ERROR, "Target is no longer allow-listed")
                    )
                    telemetry.record_run(
                        tool,
                        "FAILED",
                        settings.virtual_users,
                        settings.duration_seconds,
                    )
                return
            if settings.request_body is not None:
                try:
                    request_body = json.loads(settings.request_body)
                    json.dumps(request_body, allow_nan=False)
                except (TypeError, ValueError, RecursionError):
                    run.status = "FAILED"
                    run.error_message = "The stored request body is not valid JSON."
                    run.completed_at = datetime.now(timezone.utc)
                    if telemetry is not None:
                        trace.get_current_span().set_status(
                            Status(StatusCode.ERROR, "Stored request body is invalid")
                        )
                        telemetry.record_run(
                            tool,
                            "FAILED",
                            settings.virtual_users,
                            settings.duration_seconds,
                        )
                    return
                if (
                    not isinstance(request_body, (dict, list))
                    or len(settings.request_body.encode("utf-8")) > 65_536
                ):
                    run.status = "FAILED"
                    run.error_message = "The stored request body is invalid or too large."
                    run.completed_at = datetime.now(timezone.utc)
                    if telemetry is not None:
                        trace.get_current_span().set_status(
                            Status(StatusCode.ERROR, "Stored request body is invalid")
                        )
                        telemetry.record_run(
                            tool,
                            "FAILED",
                            settings.virtual_users,
                            settings.duration_seconds,
                        )
                    return
            oauth_profile_ids = list(dict.fromkeys(
                [step["oauth_profile_id"] for step in scenario_plan["steps"] if step["oauth_profile_id"]]
                if scenario_plan is not None
                else [oauth_profile_id] if oauth_profile_id is not None else []
            ))
            oauth_details = []
            for profile_id in oauth_profile_ids:
                oauth_profile = await session.get(OAuthProfile, profile_id)
                oauth_details.append(
                    (
                        oauth_profile.token_url,
                        oauth_profile.client_auth_method,
                        oauth_profile.scopes,
                        oauth_profile.credentials_encrypted,
                        oauth_profile.grant_type,
                    )
                    if oauth_profile is not None
                    else None
                )
            engine_configuration = await session.get(
                EngineConfiguration,
                "default",
            )
            executable_path = None
            if engine_configuration is not None:
                executable_path = (
                    engine_configuration.k6_path
                    if tool == "k6"
                    else engine_configuration.jmeter_path
                )

    monitor = RunMonitor(session_factory, run_id, claim_id)
    monitor_task = asyncio.create_task(monitor.watch())
    try:
        if scenario_plan is not None:
            script_path = None
        else:
            tests_dir_provider = ctx.get("test_dirs_provider")
            test_directory = (
                tests_dir_provider(tool)
                if tests_dir_provider is not None
                else (
                    ctx.get("test_dirs") or get_settings().tests_directories
                )[tool]
            )
            if test_id == "local-health-check":
                test = get_default_test(tool, test_directory)
            else:
                test = require_runnable_test(test_id, tool, test_directory)
            script_path = test.file_path
        access_tokens = []
        for details in oauth_details:
            if details is None:
                raise OAuthTokenError(
                    "The selected OAuth profile is no longer available."
                )
            access_tokens.append(
                await _run_in_thread(
                    monitor,
                    acquire_oauth_token,
                    *details[:4],
                    allowed_target_origins,
                    details[4],
                )
            )
        if scenario_plan is not None:
            settings = replace(
                settings,
                access_tokens=tuple(access_tokens),
                scenario={
                    **scenario_plan,
                    "steps": [
                        {
                            **step,
                            "token": oauth_profile_ids.index(step["oauth_profile_id"])
                            if step["oauth_profile_id"] else None,
                        }
                        for step in scenario_plan["steps"]
                    ],
                },
            )
        elif access_tokens:
            settings = replace(settings, access_token=access_tokens[0])
        metrics = await _run_in_thread(
            monitor,
            run_k6 if tool == "k6" else run_jmeter,
            settings,
            script_path,
            executable_path,
            cancel_event=monitor.stop_event,
        )
    except asyncio.CancelledError:
        await finish_run(
            session_factory, run_id, claim_id, "FAILED",
            error_message=INTERRUPTED_MESSAGE,
        )
        raise
    except RunCancelled:
        outcome = "CANCELLED" if monitor.cancel_requested else "FAILED"
        finished = await finish_run(
            session_factory, run_id, claim_id, outcome,
            error_message=(
                CANCELLED_MESSAGE if monitor.cancel_requested else INTERRUPTED_MESSAGE
            ),
        )
        telemetry = ctx.get("telemetry")
        if finished and telemetry is not None:
            telemetry.record_run(
                tool, outcome, settings.virtual_users, settings.duration_seconds,
            )
        return
    except (
        K6RunError,
        JMeterRunError,
        OAuthTokenError,
        CredentialVaultError,
        TestNotRunnableError,
    ) as error:
        if not await finish_run(
            session_factory, run_id, claim_id, "FAILED",
            error_message=str(error)[:4_000],
        ):
            return
        logger.warning("Performance run %s failed: %s", run_id, error)
        telemetry = ctx.get("telemetry")
        if telemetry is not None:
            trace.get_current_span().set_status(
                Status(StatusCode.ERROR, str(error)[:1_000])
            )
            telemetry.record_run(
                tool,
                "FAILED",
                settings.virtual_users,
                settings.duration_seconds,
            )
        return
    finally:
        monitor_task.cancel()
        with suppress(asyncio.CancelledError):
            await monitor_task

    payload = metrics_payload(metrics)
    payload["quality_gate"] = evaluate_thresholds(thresholds, payload)
    if not await finish_run(
        session_factory, run_id, claim_id, "COMPLETED", metrics=payload,
    ):
        return
    telemetry = ctx.get("telemetry")
    if telemetry is not None:
        telemetry.record_run(
            tool,
            "COMPLETED",
            settings.virtual_users,
            settings.duration_seconds,
            metrics.requests,
            metrics.avg_response_time_ms,
            metrics.p95_response_time_ms,
            metrics.failed_request_rate,
        )


async def run_local_worker(
    session_factory: Any,
    test_dirs: dict[str, Path],
    test_dirs_provider: Callable[[str], Path] | None = None,
    allowed_target_origins: tuple[str, ...] = LOCAL_TARGET_ORIGINS,
    telemetry: Telemetry | None = None,
) -> None:
    ctx = {
        "session_factory": session_factory,
        "test_dirs": test_dirs,
        "test_dirs_provider": test_dirs_provider,
        "allowed_target_origins": allowed_target_origins,
        "telemetry": telemetry,
    }
    while True:
        try:
            async with session_factory() as session:
                run_id = await session.scalar(
                    select(RunRecord.id)
                    .where(RunRecord.status == "QUEUED")
                    .order_by(RunRecord.created_at)
                    .limit(1)
                )
            if run_id is None:
                await asyncio.sleep(0.25)
                continue
            await execute_run(ctx, run_id)
        except Exception:
            # The worker must survive; an abandoned run is recovered as stale.
            logger.exception("The local worker hit an unexpected error.")
            await asyncio.sleep(1)


class WorkerSettings:
    functions = [execute_run]
    redis_settings = RedisSettings.from_dsn(
        get_settings().redis_url or "redis://127.0.0.1:6379/0"
    )
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 1
    max_tries = 1
    job_timeout = MAX_DURATION_SECONDS + 60
    keep_result = 0
