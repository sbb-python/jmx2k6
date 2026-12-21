import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.engine import URL

from pulsecheck.config import Settings
from pulsecheck.dispatcher import dispatch_outbox_once
from pulsecheck.k6_runner import RunMetrics
from pulsecheck.models import OutboxMessage
from pulsecheck.web import create_app


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.fail = False

    async def enqueue_job(
        self,
        function_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> object:
        if self.fail:
            raise RedisError("queue unavailable")
        self.jobs.append((function_name, args, kwargs))
        return object()


class FastApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.queue = FakeQueue()
        self.settings = Settings(
            database_url="sqlite+aiosqlite://",
            redis_url="redis://127.0.0.1:6379/0",
            max_pending_runs=2,
        )
        self.app = create_app(
            self.settings,
            queue_pool=self.queue,
            create_schema=True,
        )
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://127.0.0.1",
        )

    async def asyncTearDown(self) -> None:
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)

    async def test_browser_page_and_health_endpoint(self) -> None:
        page = await self.client.get("/")
        health = await self.client.get("/health")
        stylesheet = await self.client.get("/static/app.css")
        script = await self.client.get("/static/app.js")
        self.assertEqual(page.status_code, 200)
        self.assertIn("PulseCheck Performance Workspace", page.text)
        self.assertEqual(health.json(), {"status": "UP"})
        self.assertEqual(stylesheet.status_code, 200)
        self.assertEqual(script.status_code, 200)

    async def test_config_exposes_fixed_local_profile(self) -> None:
        response = await self.client.get("/api/v1/config")
        self.assertEqual(response.status_code, 200)
        config = response.json()

        self.assertEqual(config["target_description"], "GET 127.0.0.1:8080/health")
        self.assertEqual(config["tools"], ["k6", "jmeter"])
        self.assertEqual(config["max_virtual_users"], 3)
        self.assertEqual(config["max_duration_seconds"], 30)

    async def test_local_mode_runs_without_redis_or_postgres(self) -> None:
        with TemporaryDirectory() as temp_dir:
            database_url = URL.create(
                "sqlite+aiosqlite",
                database=str(Path(temp_dir) / "runs.db"),
            ).render_as_string(hide_password=False)
            settings = Settings(database_url=database_url, redis_url=None)
            app = create_app(settings)

            async with app.router.lifespan_context(app):
                self.assertFalse(app.state.uses_arq)
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://127.0.0.1",
                ) as client:
                    with patch(
                        "pulsecheck.worker.run_k6",
                        return_value=RunMetrics(1, 2.0, 3.0, 0.0),
                    ):
                        response = await client.post(
                            "/api/v1/runs",
                            json={
                                "tool": "k6",
                                "virtual_users": 1,
                                "duration_seconds": 5,
                            },
                        )
                        self.assertEqual(response.status_code, 202)
                        run_id = response.json()["id"]

                        for _ in range(50):
                            result = await client.get(f"/api/v1/runs/{run_id}")
                            self.assertEqual(result.status_code, 200, result.text)
                            if result.json()["status"] == "COMPLETED":
                                break
                            await asyncio.sleep(0.05)

                    self.assertEqual(result.json()["status"], "COMPLETED")
                    self.assertEqual(result.json()["metrics"]["requests"], 1)

    async def test_create_run_persists_and_enqueues_job(self) -> None:
        response = await self.client.post(
            "/api/v1/runs",
            json={
                "tool": "k6",
                "virtual_users": 2,
                "duration_seconds": 10,
            },
        )
        self.assertEqual(response.status_code, 202)
        run = response.json()
        self.assertEqual(run["status"], "QUEUED")
        self.assertEqual(run["scenario_id"], "local-health-check")
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        self.assertEqual(self.queue.jobs[0][0], "execute_run")
        self.assertEqual(self.queue.jobs[0][1], (run["id"],))

        persisted = await self.client.get(f"/api/v1/runs/{run['id']}")
        history = await self.client.get("/api/v1/runs")
        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(persisted.json()["id"], run["id"])
        self.assertEqual(history.json()["runs"][0]["id"], run["id"])

    async def test_arbitrary_targets_and_out_of_bound_settings_are_rejected(self) -> None:
        response = await self.client.post(
            "/api/v1/runs",
            json={
                "tool": "k6",
                "virtual_users": 4,
                "duration_seconds": 5,
                "target_url": "https://example.com",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.queue.jobs, [])

    async def test_pending_queue_limit_is_enforced(self) -> None:
        payload = {"tool": "jmeter", "virtual_users": 1, "duration_seconds": 5}
        self.assertEqual((await self.client.post("/api/v1/runs", json=payload)).status_code, 202)
        self.assertEqual((await self.client.post("/api/v1/runs", json=payload)).status_code, 202)
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        response = await self.client.post("/api/v1/runs", json=payload)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(self.queue.jobs), 2)

    async def test_queue_outage_keeps_run_queued_for_outbox_retry(self) -> None:
        self.queue.fail = True
        response = await self.client.post(
            "/api/v1/runs",
            json={"tool": "k6", "virtual_users": 1, "duration_seconds": 5},
        )
        self.assertEqual(response.status_code, 202)
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        run = (await self.client.get("/api/v1/runs")).json()["runs"][0]
        self.assertEqual(run["status"], "QUEUED")
        async with self.app.state.session_factory() as session:
            outbox_message = await session.scalar(
                select(OutboxMessage).where(OutboxMessage.run_id == run["id"])
            )
        self.assertIsNotNone(outbox_message)
        self.assertGreaterEqual(outbox_message.attempts, 1)
        self.assertEqual(outbox_message.last_error, "queue unavailable")
        self.assertIsNotNone(outbox_message.next_attempt_at)


if __name__ == "__main__":
    unittest.main()
