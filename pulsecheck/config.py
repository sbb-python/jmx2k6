import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite+aiosqlite:///./pulsecheck.db"
    redis_url: str | None = None
    max_pending_runs: int = 20
    tests_dir: Path = Path(__file__).parent / "scripts"
    k6_tests_dir: Path | None = None
    jmeter_tests_dir: Path | None = None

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
    )
