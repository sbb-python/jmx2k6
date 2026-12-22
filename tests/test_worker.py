import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from pulsecheck.k6_runner import K6RunError, RunMetrics
from pulsecheck.models import Base, EngineConfiguration, RunRecord
from pulsecheck.worker import execute_run


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.run_id = str(uuid4())
        async with self.session_factory() as session:
            session.add(
                RunRecord(
                    id=self.run_id,
                    tool="k6",
                    scenario_id="local-health-check",
                    status="QUEUED",
                    virtual_users=1,
                    duration_seconds=5,
                    created_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def _get_run(self) -> RunRecord:
        async with self.session_factory() as session:
            run = await session.get(RunRecord, self.run_id)
            assert run is not None
            return run

    async def test_worker_persists_metrics_after_running_job(self) -> None:
        expected = RunMetrics(5, 2.0, 3.0, 0.0)
        with patch("pulsecheck.worker.run_k6", return_value=expected):
            await execute_run({"session_factory": self.session_factory}, self.run_id)

        run = await self._get_run()
        self.assertEqual(run.status, "COMPLETED")
        self.assertEqual(run.metrics["requests"], 5)
        self.assertIsNotNone(run.started_at)
        self.assertIsNotNone(run.completed_at)

    async def test_worker_persists_runner_failure(self) -> None:
        with patch("pulsecheck.worker.run_k6", side_effect=K6RunError("k6 missing")):
            await execute_run({"session_factory": self.session_factory}, self.run_id)

        run = await self._get_run()
        self.assertEqual(run.status, "FAILED")
        self.assertEqual(run.error_message, "k6 missing")

    async def test_duplicate_job_does_not_run_twice(self) -> None:
        with patch(
            "pulsecheck.worker.run_k6",
            return_value=RunMetrics(1, 1.0, 1.0, 0.0),
        ) as runner:
            await execute_run({"session_factory": self.session_factory}, self.run_id)
            await execute_run({"session_factory": self.session_factory}, self.run_id)
        runner.assert_called_once()

    async def test_worker_passes_configured_executable_for_selected_engine(self) -> None:
        jmeter_run_id = str(uuid4())
        async with self.session_factory() as session:
            session.add(
                EngineConfiguration(
                    id="default",
                    k6_path="C:\\tools\\k6.exe",
                    jmeter_path="C:\\tools\\jmeter.bat",
                )
            )
            session.add(
                RunRecord(
                    id=jmeter_run_id,
                    tool="jmeter",
                    scenario_id="local-health-check",
                    status="QUEUED",
                    virtual_users=1,
                    duration_seconds=5,
                    created_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

        with patch(
            "pulsecheck.worker.run_k6",
            return_value=RunMetrics(1, 1.0, 1.0, 0.0),
        ) as k6_runner:
            with patch(
                "pulsecheck.worker.run_jmeter",
                return_value=RunMetrics(1, 1.0, 1.0, 0.0),
            ) as jmeter_runner:
                context = {"session_factory": self.session_factory}
                await execute_run(context, self.run_id)
                await execute_run(context, jmeter_run_id)

        self.assertEqual(k6_runner.call_args.args[2], "C:\\tools\\k6.exe")
        self.assertEqual(
            jmeter_runner.call_args.args[2],
            "C:\\tools\\jmeter.bat",
        )


if __name__ == "__main__":
    unittest.main()
