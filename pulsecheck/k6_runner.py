import json
import math
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


MAX_VIRTUAL_USERS = 3
MAX_DURATION_SECONDS = 30
_SCRIPT_PATH = Path(__file__).parent / "scripts" / "local-health-check.js"


class K6RunError(RuntimeError):
    pass


@dataclass(frozen=True)
class RunSettings:
    virtual_users: int
    duration_seconds: int


@dataclass(frozen=True)
class RunMetrics:
    requests: int
    avg_response_time_ms: float
    p95_response_time_ms: float
    failed_request_rate: float


def validate_settings(settings: RunSettings) -> None:
    if type(settings.virtual_users) is not int or not 1 <= settings.virtual_users <= MAX_VIRTUAL_USERS:
        raise K6RunError(f"Virtual users must be between 1 and {MAX_VIRTUAL_USERS}.")
    if (
        type(settings.duration_seconds) is not int
        or not 1 <= settings.duration_seconds <= MAX_DURATION_SECONDS
    ):
        raise K6RunError(f"Duration must be between 1 and {MAX_DURATION_SECONDS} seconds.")


def find_k6_executable(configured_path: str | None = None) -> str:
    if configured_path is not None:
        path = Path(configured_path)
        if path.is_file():
            return str(path)
        raise K6RunError(f"Configured k6 executable was not found: {configured_path}")

    if os.name == "nt":
        program_files = os.environ.get("ProgramFiles")
        if program_files:
            installed_path = Path(program_files) / "k6" / "k6.exe"
            if installed_path.is_file():
                return str(installed_path)

    executable = shutil.which("k6")
    if executable:
        return executable
    raise K6RunError("k6 CLI not found. Install k6 and ensure it is available on PATH.")


def build_command(
    executable: str,
    settings: RunSettings,
    summary_path: Path,
    script_path: Path | None = None,
) -> list[str]:
    validate_settings(settings)
    script_path = script_path or _SCRIPT_PATH
    if not script_path.is_file():
        raise K6RunError(f"The k6 script is missing: {script_path}")
    return [
        executable,
        "run",
        "--summary-export",
        str(summary_path),
        "--env",
        f"VUS={settings.virtual_users}",
        "--env",
        f"DURATION={settings.duration_seconds}s",
        str(script_path),
    ]


def _metric_values(metrics: Mapping[str, object], name: str) -> Mapping[str, object]:
    metric = metrics.get(name)
    if not isinstance(metric, Mapping):
        raise K6RunError(f"k6 summary is missing the {name} metric.")
    values = metric.get("values")
    if isinstance(values, Mapping):
        return values
    return metric


def _number(values: Mapping[str, object], name: str, *fallback_names: str) -> float:
    value = values.get(name)
    if value is None:
        for fallback_name in fallback_names:
            value = values.get(fallback_name)
            if value is not None:
                break
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise K6RunError(f"k6 summary is missing a numeric {name} metric.")
    result = float(value)
    if not math.isfinite(result):
        raise K6RunError(f"k6 summary contains a non-finite {name} metric.")
    return result


def parse_k6_summary(summary: object) -> RunMetrics:
    if not isinstance(summary, Mapping):
        raise K6RunError("The k6 summary must be a JSON object.")
    metrics_data = summary.get("metrics")
    if not isinstance(metrics_data, Mapping):
        raise K6RunError("The k6 summary does not contain metrics.")

    requests = _number(_metric_values(metrics_data, "http_reqs"), "count")
    if requests < 0 or not requests.is_integer():
        raise K6RunError("k6 summary contains an invalid request count.")
    avg_response_time = _number(
        _metric_values(metrics_data, "http_req_duration"),
        "avg",
    )
    p95_response_time = _number(
        _metric_values(metrics_data, "http_req_duration"),
        "p(95)",
    )
    failed_request_rate = _number(
        _metric_values(metrics_data, "http_req_failed"),
        "rate",
        "value",
    )
    if not 0 <= failed_request_rate <= 1:
        raise K6RunError("k6 summary contains an invalid failed-request rate.")

    return RunMetrics(
        requests=int(requests),
        avg_response_time_ms=avg_response_time,
        p95_response_time_ms=p95_response_time,
        failed_request_rate=failed_request_rate,
    )


def run_k6(
    settings: RunSettings,
    script_path: Path | None = None,
    executable_path: str | None = None,
) -> RunMetrics:
    validate_settings(settings)
    executable = find_k6_executable(executable_path)

    try:
        with tempfile.TemporaryDirectory(prefix="pulsecheck-k6-") as directory:
            summary_path = Path(directory) / "summary.json"
            command = build_command(executable, settings, summary_path, script_path)
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=settings.duration_seconds + 30,
                check=False,
                creationflags=(
                    subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                ),
            )
            if result.returncode != 0:
                detail = "\n".join(
                    part.strip()
                    for part in (result.stderr, result.stdout)
                    if part.strip()
                )[-4_000:]
                message = f"k6 exited with code {result.returncode}."
                if detail:
                    message = f"{message} {detail}"
                raise K6RunError(message)

            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except FileNotFoundError as error:
                raise K6RunError("k6 finished without producing a summary file.") from error
            except json.JSONDecodeError as error:
                raise K6RunError(f"k6 produced invalid summary JSON: {error}") from error

            return parse_k6_summary(summary)
    except subprocess.TimeoutExpired as error:
        raise K6RunError(
            f"k6 did not finish within {settings.duration_seconds + 30} seconds."
        ) from error
    except OSError as error:
        raise K6RunError(f"Could not start or read the k6 run: {error}") from error
