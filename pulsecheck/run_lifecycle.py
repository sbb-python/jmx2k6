"""Run ownership: heartbeats, cancellation, and interrupted-run recovery."""

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import SQLAlchemyError

from .limits import HARD_MAX_DURATION_SECONDS
from .models import RunRecord

logger = logging.getLogger(__name__)

POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 5.0
# A worker aborts its own run well before another process may declare it dead.
ABORT_AFTER_SECONDS = 30.0
STALE_AFTER_SECONDS = 60.0
RECOVERY_INTERVAL_SECONDS = 10.0
_DATABASE_TIMEOUT_SECONDS = 10.0

CANCELLED_MESSAGE = "Cancelled by user."
INTERRUPTED_MESSAGE = (
    "Interrupted: the worker stopped before the run finished. "
    "It was not retried."
)


class RunMonitor:
    """Watch a claimed run and set ``stop_event`` when its load must stop."""

    def __init__(self, session_factory: Any, run_id: str, claim_id: str) -> None:
        self.stop_event = threading.Event()
        self.cancel_requested = False
        self._session_factory = session_factory
        self._run_id = run_id
        self._claim_id = claim_id
        self._last_heartbeat = time.monotonic()

    async def watch(self) -> None:
        while True:
            await asyncio.sleep(POLL_SECONDS)
            try:
                await asyncio.wait_for(self._check(), _DATABASE_TIMEOUT_SECONDS)
            except (SQLAlchemyError, TimeoutError):
                logger.warning("Could not check run %s.", self._run_id, exc_info=True)
            if time.monotonic() - self._last_heartbeat > ABORT_AFTER_SECONDS:
                self.stop_event.set()

    async def _check(self) -> None:
        async with self._session_factory() as session:
            row = (
                await session.execute(
                    select(
                        RunRecord.status,
                        RunRecord.claim_id,
                        RunRecord.cancel_requested_at,
                    ).where(RunRecord.id == self._run_id)
                )
            ).one_or_none()
        if row is None or row.status != "RUNNING" or row.claim_id != self._claim_id:
            self.stop_event.set()
            return
        if row.cancel_requested_at is not None:
            self.cancel_requested = True
            self.stop_event.set()
        if time.monotonic() - self._last_heartbeat < HEARTBEAT_SECONDS:
            return
        async with self._session_factory() as session:
            async with session.begin():
                await session.execute(
                    update(RunRecord)
                    .where(
                        RunRecord.id == self._run_id,
                        RunRecord.claim_id == self._claim_id,
                    )
                    .values(heartbeat_at=datetime.now(timezone.utc))
                    .execution_options(synchronize_session=False)
                )
        self._last_heartbeat = time.monotonic()


async def finish_run(
    session_factory: Any,
    run_id: str,
    claim_id: str,
    status: str,
    *,
    error_message: str | None = None,
    metrics: dict[str, Any] | None = None,
) -> bool:
    """Record the outcome only if this worker still owns the running run."""
    values: dict[str, Any] = {
        "status": status,
        "completed_at": datetime.now(timezone.utc),
        "error_message": error_message,
    }
    if metrics is not None:
        values["metrics"] = metrics
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                update(RunRecord)
                .where(
                    RunRecord.id == run_id,
                    RunRecord.claim_id == claim_id,
                    RunRecord.status == "RUNNING",
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            )
    return result.rowcount == 1


async def recover_interrupted_runs(session_factory: Any) -> int:
    """Fail runs whose worker stopped sending heartbeats. Never requeue them."""
    now = datetime.now(timezone.utc)
    # Rows from before heartbeats existed are only stale once they must have ended.
    legacy_cutoff = now - timedelta(seconds=HARD_MAX_DURATION_SECONDS + 90)
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                update(RunRecord)
                .where(
                    RunRecord.status == "RUNNING",
                    or_(
                        RunRecord.heartbeat_at
                        < now - timedelta(seconds=STALE_AFTER_SECONDS),
                        and_(
                            RunRecord.heartbeat_at.is_(None),
                            or_(
                                RunRecord.started_at.is_(None),
                                RunRecord.started_at < legacy_cutoff,
                            ),
                        ),
                    ),
                )
                .values(
                    status="FAILED",
                    error_message=INTERRUPTED_MESSAGE,
                    completed_at=now,
                )
                .execution_options(synchronize_session=False)
            )
    if result.rowcount:
        logger.warning("Marked %s interrupted run(s) as failed.", result.rowcount)
    return result.rowcount


async def try_recover_interrupted_runs(session_factory: Any) -> None:
    try:
        await recover_interrupted_runs(session_factory)
    except (SQLAlchemyError, OSError):
        logger.exception("Could not recover interrupted runs; retrying later.")


async def recover_periodically(session_factory: Any) -> None:
    while True:
        await asyncio.sleep(RECOVERY_INTERVAL_SECONDS)
        await try_recover_interrupted_runs(session_factory)


async def request_cancellation(session: Any, run_id: str) -> None:
    """Cancel a queued run now, or ask the owning worker to stop a running one."""
    now = datetime.now(timezone.utc)
    cancelled = await session.execute(
        update(RunRecord)
        .where(RunRecord.id == run_id, RunRecord.status == "QUEUED")
        .values(status="CANCELLED", completed_at=now, error_message=CANCELLED_MESSAGE)
        .execution_options(synchronize_session=False)
    )
    if cancelled.rowcount:
        return
    await session.execute(
        update(RunRecord)
        .where(
            RunRecord.id == run_id,
            RunRecord.status == "RUNNING",
            RunRecord.cancel_requested_at.is_(None),
        )
        .values(cancel_requested_at=now)
        .execution_options(synchronize_session=False)
    )
