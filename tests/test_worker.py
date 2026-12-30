import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from pulsecheck.k6_runner import K6RunError, RunMetrics
from pulsecheck.models import Base, EngineConfiguration, OAuthProfile, RunRecord
from pulsecheck.worker import WorkerSettings, execute_run


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def test_arq_job_timeout_covers_the_maximum_load_run(self) -> None:
        self.assertGreaterEqual(WorkerSettings.job_timeout, 300 + 30)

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

    async def test_threshold_failure_does_not_change_execution_status(self) -> None:
        async with self.session_factory() as session:
            run = await session.get(RunRecord, self.run_id)
            assert run is not None
            run.thresholds = {"max_p95_ms": 2.0}
            await session.commit()
        with patch("pulsecheck.worker.run_k6", return_value=RunMetrics(5, 2.0, 3.0, 0.0)):
            await execute_run({"session_factory": self.session_factory}, self.run_id)
        run = await self._get_run()
        self.assertEqual(run.status, "COMPLETED")
        self.assertEqual(run.metrics["quality_gate"]["status"], "FAILED")
        self.assertEqual(run.thresholds, {"max_p95_ms": 2.0})

    async def test_worker_refuses_target_removed_from_allow_list(self) -> None:
        async with self.session_factory() as session:
            run = await session.get(RunRecord, self.run_id)
            assert run is not None
            run.target_url = "https://perf.example.internal/health"
            await session.commit()

        with patch("pulsecheck.worker.run_k6") as runner:
            await execute_run(
                {
                    "session_factory": self.session_factory,
                    "allowed_target_origins": ("http://127.0.0.1:8080",),
                },
                self.run_id,
            )

        run = await self._get_run()
        self.assertEqual(run.status, "FAILED")
        self.assertIn("no longer allow-listed", run.error_message)
        runner.assert_not_called()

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
            k6_run = await session.get(RunRecord, self.run_id)
            assert k6_run is not None
            k6_run.target_url = "https://perf.example.internal/health"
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
                    target_url="https://perf.example.internal/health",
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
                context = {
                    "session_factory": self.session_factory,
                    "allowed_target_origins": (
                        "https://perf.example.internal:443",
                    ),
                }
                await execute_run(context, self.run_id)
                await execute_run(context, jmeter_run_id)

        self.assertEqual(k6_runner.call_args.args[2], "C:\\tools\\k6.exe")
        self.assertEqual(
            k6_runner.call_args.args[0].target_url,
            "https://perf.example.internal/health",
        )
        self.assertEqual(
            jmeter_runner.call_args.args[0].target_url,
            "https://perf.example.internal/health",
        )
        self.assertEqual(
            jmeter_runner.call_args.args[2],
            "C:\\tools\\jmeter.bat",
        )

    async def test_worker_acquires_and_passes_oauth_token_to_runner(self) -> None:
        profile_id = str(uuid4())
        async with self.session_factory() as session:
            run = await session.get(RunRecord, self.run_id)
            assert run is not None
            run.target_url = "https://perf.example.internal/api/v1/items"
            run.http_method = "POST"
            run.request_body = '{"name":"example"}'
            run.oauth_profile_id = profile_id
            session.add(
                OAuthProfile(
                    id=profile_id,
                    name="test profile",
                    name_key="test profile",
                    token_url="https://identity.example.internal/oauth/token",
                    client_auth_method="basic",
                    scopes="",
                    credentials_encrypted="encrypted",
                )
            )
            await session.commit()

        with patch(
            "pulsecheck.worker.acquire_oauth_token",
            return_value="temporary-token",
        ) as acquire_token:
            with patch(
                "pulsecheck.worker.run_k6",
                return_value=RunMetrics(1, 1.0, 1.0, 0.0),
            ) as runner:
                await execute_run(
                    {
                        "session_factory": self.session_factory,
                        "allowed_target_origins": (
                            "https://perf.example.internal:443",
                            "https://identity.example.internal:443",
                        ),
                    },
                    self.run_id,
                )

        run_settings = runner.call_args.args[0]
        self.assertEqual(run_settings.http_method, "POST")
        self.assertEqual(run_settings.request_body, '{"name":"example"}')
        self.assertEqual(run_settings.access_token, "temporary-token")
        self.assertNotIn("temporary-token", str(run_settings.target_url))
        acquire_token.assert_called_once()


if __name__ == "__main__":
    unittest.main()
