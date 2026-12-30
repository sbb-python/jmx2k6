import asyncio
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from pulsecheck.k6_runner import RunMetrics
from pulsecheck.models import Base, RunRecord
from pulsecheck.process_tree import RunCancelled, run_process
from pulsecheck.run_lifecycle import (
    CANCELLED_MESSAGE,
    INTERRUPTED_MESSAGE,
    finish_run,
    recover_interrupted_runs,
    request_cancellation,
)
from pulsecheck.worker import execute_run

_GRANDCHILD = (
    "import sys, time\n"
    "for _ in range(600):\n"
    "    open(sys.argv[1], 'a').write('.')\n"
    "    time.sleep(0.05)\n"
)
_CHILD = (
    "import subprocess, sys, time\n"
    f"subprocess.Popen([sys.executable, '-c', {_GRANDCHILD!r}, sys.argv[1]])\n"
    "time.sleep(30)\n"
)


class ProcessTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.beat = Path(directory.name) / "beat"

    def run_tree(self, **kwargs: object) -> None:
        run_process(
            [sys.executable, "-c", _CHILD, str(self.beat)],
            env=dict(__import__("os").environ),
            **kwargs,
        )

    def assert_grandchild_stopped(self) -> None:
        time.sleep(0.3)
        size = self.beat.stat().st_size
        time.sleep(0.5)
        self.assertEqual(self.beat.stat().st_size, size)

    def test_cancel_kills_grandchildren(self) -> None:
        cancel = threading.Event()

        def cancel_once_started() -> None:
            deadline = time.monotonic() + 10
            while not self.beat.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            cancel.set()

        threading.Thread(target=cancel_once_started).start()
        with self.assertRaises(RunCancelled):
            self.run_tree(timeout=20, cancel_event=cancel)
        self.assert_grandchild_stopped()

    def test_timeout_kills_grandchildren(self) -> None:
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_tree(timeout=3)
        self.assert_grandchild_stopped()


class RunLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = (Path(directory.name) / "runs.db").as_posix()
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{database}")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def add_run(self, **values: object) -> str:
        run_id = str(uuid4())
        fields = {
            "tool": "k6",
            "scenario_id": "local-health-check",
            "status": "QUEUED",
            "virtual_users": 1,
            "duration_seconds": 5,
            "created_at": datetime.now(timezone.utc),
            **values,
        }
        async with self.sessions() as session, session.begin():
            session.add(RunRecord(id=run_id, **fields))
        return run_id

    async def get_run(self, run_id: str) -> RunRecord:
        async with self.sessions() as session:
            return await session.get(RunRecord, run_id)

    async def cancel(self, run_id: str) -> None:
        async with self.sessions() as session, session.begin():
            await request_cancellation(session, run_id)

    async def start_blocking_run(self) -> tuple[str, asyncio.Task, threading.Event]:
        run_id = await self.add_run()
        started = threading.Event()
        stopped = threading.Event()

        def blocking_runner(*_: object, cancel_event: threading.Event) -> RunMetrics:
            started.set()
            if cancel_event.wait(20):
                stopped.set()
                raise RunCancelled()
            return RunMetrics(1, 1.0, 1.0, 0.0)

        patcher = patch("pulsecheck.worker.run_k6", blocking_runner)
        patcher.start()
        self.addCleanup(patcher.stop)
        task = asyncio.create_task(
            execute_run({"session_factory": self.sessions}, run_id)
        )
        self.assertTrue(await asyncio.to_thread(started.wait, 10))
        return run_id, task, stopped

    async def test_cancelling_a_running_run_stops_the_runner(self) -> None:
        run_id, task, stopped = await self.start_blocking_run()
        await self.cancel(run_id)
        await asyncio.wait_for(task, 10)
        run = await self.get_run(run_id)
        self.assertTrue(stopped.is_set())
        self.assertEqual(run.status, "CANCELLED")
        self.assertEqual(run.error_message, CANCELLED_MESSAGE)
        self.assertIsNone(run.metrics)

    async def test_worker_shutdown_stops_the_runner_and_fails_the_run(self) -> None:
        run_id, task, stopped = await self.start_blocking_run()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        run = await self.get_run(run_id)
        self.assertTrue(stopped.is_set())
        self.assertEqual(run.status, "FAILED")
        self.assertEqual(run.error_message, INTERRUPTED_MESSAGE)

    async def test_recovery_fails_only_stale_runs_and_blocks_late_results(self) -> None:
        now = datetime.now(timezone.utc)
        stale = await self.add_run(
            status="RUNNING",
            claim_id="old",
            started_at=now - timedelta(minutes=5),
            heartbeat_at=now - timedelta(minutes=2),
        )
        live = await self.add_run(status="RUNNING", started_at=now, heartbeat_at=now)
        queued = await self.add_run()

        self.assertEqual(await recover_interrupted_runs(self.sessions), 1)
        self.assertFalse(
            await finish_run(self.sessions, stale, "old", "COMPLETED", metrics={})
        )
        self.assertEqual((await self.get_run(stale)).status, "FAILED")
        self.assertEqual((await self.get_run(live)).status, "RUNNING")
        self.assertEqual((await self.get_run(queued)).status, "QUEUED")

    async def test_cancelled_queued_run_is_never_executed(self) -> None:
        run_id = await self.add_run()
        await self.cancel(run_id)
        with patch("pulsecheck.worker.run_k6") as runner:
            await execute_run({"session_factory": self.sessions}, run_id)
        runner.assert_not_called()
        self.assertEqual((await self.get_run(run_id)).status, "CANCELLED")


if __name__ == "__main__":
    unittest.main()
