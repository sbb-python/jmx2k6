import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite+aiosqlite:///./pulsecheck.db"
    redis_url: str | None = None
    max_pending_runs: int = 20


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "sqlite+aiosqlite:///./pulsecheck.db",
        ),
        redis_url=os.environ.get("REDIS_URL") or None,
        max_pending_runs=20,
    )
