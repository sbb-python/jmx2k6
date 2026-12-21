import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from .models import OutboxMessage

logger = logging.getLogger(__name__)
_BATCH_SIZE = 10
_RETRY_SECONDS = 1


async def dispatch_outbox_once(session_factory: Any, queue_pool: Any) -> int:
    published_count = 0
    async with session_factory() as session:
        async with session.begin():
            now = datetime.now(timezone.utc)
            messages = await session.scalars(
                select(OutboxMessage)
                .where(OutboxMessage.published_at.is_(None))
                .where(
                    or_(
                        OutboxMessage.next_attempt_at.is_(None),
                        OutboxMessage.next_attempt_at <= now,
                    )
                )
                .order_by(OutboxMessage.created_at)
                .limit(_BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
            for message in messages:
                try:
                    await queue_pool.enqueue_job(
                        "execute_run",
                        message.run_id,
                        _job_id=message.run_id,
                    )
                except RedisError as error:
                    message.attempts += 1
                    message.last_error = str(error)[:2_000]
                    retry_delay = min(2 ** min(message.attempts - 1, 6), 60)
                    message.next_attempt_at = (
                        datetime.now(timezone.utc) + timedelta(seconds=retry_delay)
                    )
                    logger.warning(
                        "Could not enqueue run %s; it will be retried: %s",
                        message.run_id,
                        error,
                    )
                else:
                    message.published_at = datetime.now(timezone.utc)
                    message.next_attempt_at = None
                    message.last_error = None
                    published_count += 1
    return published_count


async def dispatch_outbox(session_factory: Any, queue_pool: Any) -> None:
    while True:
        try:
            await dispatch_outbox_once(session_factory, queue_pool)
        except SQLAlchemyError:
            logger.exception("Could not read the run outbox; retrying.")
        await asyncio.sleep(_RETRY_SECONDS)
