import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import get_settings
from .k6_runner import K6RunError, RunSettings, run_k6
from .jmeter_runner import JMeterRunError, run_jmeter
from .models import EngineConfiguration, RunRecord
from .schemas import metrics_payload
from .test_catalog import (
    TestNotRunnableError,
    get_default_test,
    require_runnable_test,
)

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    ctx["engine"] = engine
    ctx["session_factory"] = async_sessionmaker(engine, expire_on_commit=False)
    ctx["test_dirs"] = settings.tests_directories


async def shutdown(ctx: dict[str, Any]) -> None:
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()


async def execute_run(ctx: dict[str, Any], run_id: str) -> None:
    session_factory = ctx["session_factory"]
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                select(RunRecord)
                .where(RunRecord.id == run_id)
                .with_for_update()
            )
            run = result.scalar_one_or_none()
            if run is None or run.status != "QUEUED":
                return
            run.status = "RUNNING"
            run.started_at = datetime.now(timezone.utc)
            tool = run.tool
            test_id = run.scenario_id
            settings = RunSettings(
                virtual_users=run.virtual_users,
                duration_seconds=run.duration_seconds,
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

    try:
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
        if tool == "k6":
            metrics = await asyncio.to_thread(
                run_k6,
                settings,
                test.file_path,
                executable_path,
            )
        else:
            metrics = await asyncio.to_thread(
                run_jmeter,
                settings,
                test.file_path,
                executable_path,
            )
    except (K6RunError, JMeterRunError, TestNotRunnableError) as error:
        async with session_factory() as session:
            async with session.begin():
                run = await session.get(RunRecord, run_id)
                if run is not None:
                    run.status = "FAILED"
                    run.error_message = str(error)[:4_000]
                    run.completed_at = datetime.now(timezone.utc)
        logger.warning("Performance run %s failed: %s", run_id, error)
        return

    async with session_factory() as session:
        async with session.begin():
            run = await session.get(RunRecord, run_id)
            if run is not None:
                run.status = "COMPLETED"
                run.metrics = metrics_payload(metrics)
                run.completed_at = datetime.now(timezone.utc)


async def run_local_worker(
    session_factory: Any,
    test_dirs: dict[str, Path],
    test_dirs_provider: Callable[[str], Path] | None = None,
) -> None:
    ctx = {
        "session_factory": session_factory,
        "test_dirs": test_dirs,
        "test_dirs_provider": test_dirs_provider,
    }
    while True:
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


class WorkerSettings:
    functions = [execute_run]
    redis_settings = RedisSettings.from_dsn(
        get_settings().redis_url or "redis://127.0.0.1:6379/0"
    )
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 1
    max_tries = 1
    job_timeout = 90
    keep_result = 0
