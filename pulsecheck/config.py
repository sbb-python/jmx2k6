import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .limits import (
    HARD_MAX_DURATION_SECONDS,
    HARD_MAX_VIRTUAL_USERS,
    configured_limit,
)
from .target_policy import LOCAL_TARGET_ORIGINS, parse_allowed_origins


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite+aiosqlite:///./pulsecheck.db"
    redis_url: str | None = None
    max_pending_runs: int = 20
    max_virtual_users: int = HARD_MAX_VIRTUAL_USERS
    max_duration_seconds: int = HARD_MAX_DURATION_SECONDS
    tests_dir: Path = Path(__file__).parent / "scripts"
    k6_tests_dir: Path | None = None
    jmeter_tests_dir: Path | None = None
    playwright_recordings_dir: Path = Path.cwd() / "recordings" / "playwright"
    allowed_target_origins: tuple[str, ...] = LOCAL_TARGET_ORIGINS

    def tests_directory(self, tool: Literal["k6", "jmeter"]) -> Path:
        if tool == "k6":
            return self.k6_tests_dir or self.tests_dir
        return self.jmeter_tests_dir or self.tests_dir

    @property
    def tests_directories(self) -> dict[str, Path]:
        return {
            "k6": self.tests_directory("k6"),
            "jmeter": self.tests_directory("jmeter"),
        }


def get_settings() -> Settings:
    tests_dir = os.environ.get("PULSECHECK_TESTS_DIR") or str(
        Path(__file__).parent / "scripts"
    )
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "sqlite+aiosqlite:///./pulsecheck.db",
        ),
        redis_url=os.environ.get("REDIS_URL") or None,
        max_pending_runs=20,
        max_virtual_users=configured_limit(
            "PULSECHECK_MAX_VIRTUAL_USERS",
            50,
            HARD_MAX_VIRTUAL_USERS,
        ),
        max_duration_seconds=configured_limit(
            "PULSECHECK_MAX_DURATION_SECONDS",
            300,
            HARD_MAX_DURATION_SECONDS,
        ),
        tests_dir=Path(tests_dir).expanduser(),
        k6_tests_dir=(
            Path(os.environ["PULSECHECK_K6_TESTS_DIR"]).expanduser()
            if os.environ.get("PULSECHECK_K6_TESTS_DIR")
            else None
        ),
        jmeter_tests_dir=(
            Path(os.environ["PULSECHECK_JMETER_TESTS_DIR"]).expanduser()
            if os.environ.get("PULSECHECK_JMETER_TESTS_DIR")
            else None
        ),
        playwright_recordings_dir=Path(
            os.environ.get(
                "PULSECHECK_PLAYWRIGHT_RECORDINGS_DIR",
                str(Path.cwd() / "recordings" / "playwright"),
            )
        ).expanduser(),
        allowed_target_origins=parse_allowed_origins(
            os.environ.get("PULSECHECK_ALLOWED_TARGETS")
        ),
    )
