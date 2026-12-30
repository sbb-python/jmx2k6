import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

from .limits import (
    DEFAULT_THINK_TIME_MS,
    HARD_MAX_DURATION_SECONDS,
    HARD_MAX_VIRTUAL_USERS,
    MAX_LOAD_STAGES,
    MAX_THINK_TIME_MS,
    MIN_THINK_TIME_MS,
)
from .process_tree import run_process
from .reporting import Sample, SampleCollector
from .scenario_plan import token_environment, write_engine_plan
from .target_policy import is_safe_service_path


MAX_VIRTUAL_USERS = HARD_MAX_VIRTUAL_USERS
MAX_DURATION_SECONDS = HARD_MAX_DURATION_SECONDS
_SCRIPT_PATH = Path(__file__).parent / "scripts" / "local-health-check.js"
_SCENARIO_SCRIPT_PATH = Path(__file__).parent / "engine_scripts" / "scenario.js"


class K6RunError(RuntimeError):
    pass


@dataclass(frozen=True)
class RunSettings:
    virtual_users: int
    duration_seconds: int
    target_url: str = "http://127.0.0.1:8080/health"
    http_method: str = "GET"
    request_body: str | None = None
    access_token: str | None = None
    think_time_ms: int = DEFAULT_THINK_TIME_MS
    # (seconds, users at the end of the stage); empty means a steady load.
    stages: tuple[tuple[int, int], ...] = ()
    # A resolved multi-step plan and the OAuth tokens its steps refer to by index.
    scenario: dict | None = None
    access_tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunMetrics:
    requests: int
    avg_response_time_ms: float
    p95_response_time_ms: float
    failed_request_rate: float
    details: dict | None = None


def validate_settings(settings: RunSettings) -> None:
    if type(settings.virtual_users) is not int or not 1 <= settings.virtual_users <= MAX_VIRTUAL_USERS:
        raise K6RunError(f"Virtual users must be between 1 and {MAX_VIRTUAL_USERS}.")
    if (
        type(settings.duration_seconds) is not int
        or not 1 <= settings.duration_seconds <= MAX_DURATION_SECONDS
    ):
        raise K6RunError(f"Duration must be between 1 and {MAX_DURATION_SECONDS} seconds.")
    if (
        type(settings.think_time_ms) is not int
        or not MIN_THINK_TIME_MS <= settings.think_time_ms <= MAX_THINK_TIME_MS
    ):
        raise K6RunError(
            f"Think time must be between {MIN_THINK_TIME_MS} and {MAX_THINK_TIME_MS} ms."
        )
    if settings.stages and (
        len(settings.stages) > MAX_LOAD_STAGES
        or any(
            type(seconds) is not int or type(users) is not int or seconds < 1 or users < 0
            for seconds, users in settings.stages
        )
        or sum(seconds for seconds, _ in settings.stages) != settings.duration_seconds
        or max(users for _, users in settings.stages) != settings.virtual_users
    ):
        raise K6RunError("The load stages do not match the run's users and duration.")
    try:
        target = urlsplit(settings.target_url)
        target_port = target.port
    except ValueError as error:
        raise K6RunError("The selected target URL is invalid.") from error
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username is not None
        or target.password is not None
        or not is_safe_service_path(target.path)
        or target.query
        or target.fragment
        or (target_port is not None and not 1 <= target_port <= 65535)
    ):
        raise K6RunError("The selected HTTP(S) target URL is invalid.")
    if settings.http_method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        raise K6RunError("The selected HTTP method is not supported.")
    if settings.request_body is not None and len(
        settings.request_body.encode("utf-8")
    ) > 65_536:
        raise K6RunError("The JSON request body exceeds the 64 KiB limit.")
    if any(
        not token or len(token) > 16_384
        for token in (
            *settings.access_tokens,
            *([] if settings.access_token is None else [settings.access_token]),
        )
    ):
        raise K6RunError("The OAuth access token is invalid.")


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
        "--env",
        f"TARGET_URL={settings.target_url}",
        "--env",
        f"THINK_TIME_MS={settings.think_time_ms}",
        "--env",
        "STAGES=" + "/".join(f"{seconds}:{users}" for seconds, users in settings.stages),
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


def _failure_detail(result: subprocess.CompletedProcess[str], settings: RunSettings) -> str:
    detail = "\n".join(
        part.strip()
        for part in (result.stderr, result.stdout)
        if part.strip()
    )
    if settings.scenario is not None:
        # Request warnings quote URLs, which can carry extracted values.
        detail = "\n".join(line for line in detail.splitlines() if "Request Failed" not in line)
    detail = detail[-4_000:]
    for token in (settings.access_token, *settings.access_tokens):
        if token:
            detail = detail.replace(f"Bearer {token}", "[redacted]")
            detail = detail.replace(token, "[redacted]")
    return detail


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


def parse_k6_samples(
    path: Path, duration_seconds: int, metric: str = "http_req_duration"
) -> dict:
    collector = SampleCollector()
    try:
        with path.open(encoding="utf-8") as source:
            for line in source:
                point = json.loads(line)
                if point.get("type") != "Point" or point.get("metric") != metric:
                    continue
                data = point["data"]
                tags = data["tags"]
                status = str(tags.get("status", "0"))
                if status != "check_failed" and not (
                    status.isascii() and status.isdigit() and len(status) == 3
                ):
                    status = "network/other"
                success = (
                    tags.get("expected_response") if metric == "http_req_duration"
                    else tags.get("success")
                )
                collector.add(Sample(
                    timestamp_ms=datetime.fromisoformat(data["time"].replace("Z", "+00:00")).timestamp() * 1000,
                    elapsed_ms=float(data["value"]),
                    success=success == "true",
                    status=status,
                ))
        return collector.summarize(duration_seconds)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        raise K6RunError("Could not parse k6 request samples.") from error


def parse_k6_scenario_samples(path: Path, duration_seconds: int) -> RunMetrics:
    """Scenario runs are judged by the script's per-step results, not raw HTTP status."""
    details = parse_k6_samples(path, duration_seconds, "step_duration")
    buckets = details["time_series"]
    requests = sum(bucket["requests"] for bucket in buckets)
    return RunMetrics(
        requests=requests,
        avg_response_time_ms=sum(
            bucket["avg_response_time_ms"] * bucket["requests"] for bucket in buckets
        ) / requests,
        p95_response_time_ms=details["p95_response_time_ms"],
        failed_request_rate=sum(bucket["failed_requests"] for bucket in buckets) / requests,
        details=details,
    )


def run_k6(
    settings: RunSettings,
    script_path: Path | None = None,
    executable_path: str | None = None,
    cancel_event: threading.Event | None = None,
) -> RunMetrics:
    validate_settings(settings)
    executable = find_k6_executable(executable_path)
    if settings.scenario is not None:
        script_path = _SCENARIO_SCRIPT_PATH

    try:
        with tempfile.TemporaryDirectory(prefix="pulsecheck-k6-") as directory:
            summary_path = Path(directory) / "summary.json"
            samples_path = Path(directory) / "samples.json"
            command = build_command(executable, settings, summary_path, script_path)
            command[2:2] = ["--out", f"json={samples_path}"]
            if settings.scenario is not None:
                plan_path = Path(directory) / "plan.json"
                write_engine_plan(plan_path, settings.scenario)
                command[-1:-1] = ["--env", f"SCENARIO_FILE={plan_path}"]
            result = run_process(
                command,
                timeout=settings.duration_seconds + 30,
                cancel_event=cancel_event,
                env={
                    **os.environ,
                    "PULSECHECK_HTTP_METHOD": settings.http_method,
                    "PULSECHECK_REQUEST_BODY": settings.request_body or "",
                    "PULSECHECK_AUTHORIZATION": (
                        f"Bearer {settings.access_token}"
                        if settings.access_token
                        else ""
                    ),
                    **token_environment(settings.access_tokens),
                },
            )
            # k6 exit code 99 reports its script threshold; retain its samples and
            # evaluate the run's configured quality gate independently.
            if result.returncode not in (0, 99):
                message = f"k6 exited with code {result.returncode}."
                detail = _failure_detail(result, settings)
                raise K6RunError(f"{message} {detail}" if detail else message)

            if settings.scenario is not None:
                return parse_k6_scenario_samples(samples_path, settings.duration_seconds)

            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except FileNotFoundError as error:
                raise K6RunError("k6 finished without producing a summary file.") from error
            except json.JSONDecodeError as error:
                raise K6RunError(f"k6 produced invalid summary JSON: {error}") from error

            metrics = parse_k6_summary(summary)
            details = parse_k6_samples(samples_path, settings.duration_seconds)
            samples = sum(bucket["requests"] for bucket in details["time_series"])
            failures = sum(bucket["failed_requests"] for bucket in details["time_series"])
            if samples != metrics.requests or not math.isclose(
                failures / samples, metrics.failed_request_rate, abs_tol=1e-9
            ):
                raise K6RunError("k6 summary does not match its request samples.")
            return RunMetrics(
                metrics.requests, metrics.avg_response_time_ms,
                metrics.p95_response_time_ms, metrics.failed_request_rate, details
            )
    except subprocess.TimeoutExpired as error:
        raise K6RunError(
            f"k6 did not finish within {settings.duration_seconds + 30} seconds."
        ) from error
    except OSError as error:
        raise K6RunError(f"Could not start or read the k6 run: {error}") from error
