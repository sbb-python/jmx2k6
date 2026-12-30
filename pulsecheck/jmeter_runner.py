import csv
import math
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .k6_runner import (
    K6RunError,
    RunMetrics,
    RunSettings,
    validate_settings,
)
from .process_tree import run_process
from .target_policy import is_safe_service_path
from .reporting import Sample, SampleCollector
from .scenario_plan import token_environment, write_engine_plan


_TEST_PLAN_PATH = Path(__file__).parent / "scripts" / "local-health-check.jmx"
_SCENARIO_PLAN_PATH = Path(__file__).parent / "engine_scripts" / "scenario.jmx"


class JMeterRunError(RuntimeError):
    pass


def find_jmeter_executable(configured_path: str | None = None) -> str:
    if configured_path is not None:
        path = Path(configured_path)
        if path.is_file():
            return str(path)
        raise JMeterRunError(
            f"Configured JMeter executable was not found: {configured_path}"
        )

    executable = shutil.which("jmeter")
    if executable:
        return executable
    raise JMeterRunError(
        "JMeter CLI not found. Install Apache JMeter and ensure jmeter is available on PATH."
    )


def build_command(
    executable: str,
    settings: RunSettings,
    results_path: Path,
    log_path: Path,
    test_plan_path: Path | None = None,
) -> list[str]:
    try:
        validate_settings(settings)
    except K6RunError as error:
        raise JMeterRunError(str(error)) from error
    test_plan_path = test_plan_path or _TEST_PLAN_PATH
    if not test_plan_path.is_file():
        raise JMeterRunError(f"The JMeter test plan is missing: {test_plan_path}")
    try:
        target = urlsplit(settings.target_url)
        target_port = target.port or (443 if target.scheme == "https" else 80)
    except ValueError as error:
        raise JMeterRunError("The selected target URL is invalid.") from error
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username is not None
        or target.password is not None
        or not is_safe_service_path(target.path)
        or target.query
        or target.fragment
    ):
        raise JMeterRunError("The selected HTTP(S) target URL is invalid.")
    return [
        executable,
        "-n",
        "-t",
        str(test_plan_path),
        "-l",
        str(results_path),
        "-j",
        str(log_path),
        f"-JTHREADS={settings.virtual_users}",
        f"-JDURATION={settings.duration_seconds}",
        f"-JTARGET_PROTOCOL={target.scheme}",
        f"-JTARGET_HOST={target.hostname}",
        f"-JTARGET_PORT={target_port}",
        f"-JTARGET_PATH={target.path}",
        f"-JHTTP_METHOD={settings.http_method}",
        f"-JTHINK_TIME_MS={settings.think_time_ms}",
        "-JSTAGES=" + "/".join(f"{seconds}:{users}" for seconds, users in settings.stages),
        "-Jjmeter.save.saveservice.output_format=csv",
        "-Jjmeter.save.saveservice.print_field_names=true",
        "-Jjmeter.save.saveservice.timestamp_format=ms",
        "-Jjmeter.save.saveservice.timestamp=true",
        "-Jjmeter.save.saveservice.response_code=true",
    ]


def parse_jtl(content: str, duration_seconds: int | None = None) -> RunMetrics:
    try:
        reader = csv.DictReader(content.splitlines())
        if reader.fieldnames is None or not {"elapsed", "success"}.issubset(
            reader.fieldnames
        ):
            raise JMeterRunError(
                "JMeter results are missing the elapsed or success CSV column."
            )

        elapsed_times: list[float] = []
        failures = 0
        collector = SampleCollector()
        if duration_seconds is not None and not {"timeStamp", "responseCode"}.issubset(reader.fieldnames):
            raise JMeterRunError("JMeter results are missing timestamp or response-code columns.")
        for row in reader:
            elapsed_text = row.get("elapsed")
            success_text = row.get("success")
            if elapsed_text is None or success_text is None:
                raise JMeterRunError("JMeter results contain an incomplete sample row.")
            try:
                elapsed = float(elapsed_text)
            except ValueError as error:
                raise JMeterRunError(
                    "JMeter results contain an invalid elapsed time."
                ) from error
            if not math.isfinite(elapsed) or elapsed < 0:
                raise JMeterRunError(
                    "JMeter results contain an invalid elapsed time."
                )
            normalized_success = success_text.strip().lower()
            if normalized_success not in {"true", "false"}:
                raise JMeterRunError(
                    "JMeter results contain an invalid success value."
                )
            elapsed_times.append(elapsed)
            failures += normalized_success == "false"
            if duration_seconds is not None:
                try:
                    timestamp = float(row["timeStamp"]) + elapsed
                    status = row["responseCode"]
                    if status != "check_failed" and not (
                        status.isascii() and status.isdigit() and len(status) == 3
                    ):
                        status = "network/other"
                    collector.add(Sample(timestamp, elapsed, normalized_success == "true", status))
                except (KeyError, TypeError, ValueError) as error:
                    raise JMeterRunError("JMeter results contain an invalid sample.") from error
    except csv.Error as error:
        raise JMeterRunError(f"Could not parse JMeter CSV results: {error}") from error

    if not elapsed_times:
        raise JMeterRunError("JMeter finished without recording any samples.")

    elapsed_times.sort()
    p95_index = math.ceil(0.95 * len(elapsed_times)) - 1
    return RunMetrics(
        requests=len(elapsed_times),
        avg_response_time_ms=sum(elapsed_times) / len(elapsed_times),
        p95_response_time_ms=elapsed_times[p95_index],
        failed_request_rate=failures / len(elapsed_times),
        details=collector.summarize(duration_seconds) if duration_seconds is not None else None,
    )


def _subprocess_command(command: list[str]) -> list[str]:
    if os.name == "nt" and Path(command[0]).suffix.lower() in {".bat", ".cmd"}:
        return [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/c",
            subprocess.list2cmdline(command),
        ]
    return command


def _failure_detail(result: subprocess.CompletedProcess[str], settings: RunSettings) -> str:
    detail = "\n".join(
        part.strip()
        for part in (result.stderr, result.stdout)
        if part.strip()
    )[-4_000:]
    for token in (settings.access_token, *settings.access_tokens):
        if token:
            detail = detail.replace(token, "[redacted]")
    return detail


def run_jmeter(
    settings: RunSettings,
    test_plan_path: Path | None = None,
    executable_path: str | None = None,
    cancel_event: threading.Event | None = None,
) -> RunMetrics:
    try:
        validate_settings(settings)
    except K6RunError as error:
        raise JMeterRunError(str(error)) from error
    executable = find_jmeter_executable(executable_path)
    if settings.scenario is not None:
        test_plan_path = _SCENARIO_PLAN_PATH

    try:
        with tempfile.TemporaryDirectory(prefix="pulsecheck-jmeter-") as directory:
            results_path = Path(directory) / "results.jtl"
            log_path = Path(directory) / "jmeter.log"
            command = build_command(
                executable,
                settings,
                results_path,
                log_path,
                test_plan_path,
            )
            if settings.scenario is not None:
                plan_path = Path(directory) / "plan.json"
                write_engine_plan(plan_path, settings.scenario)
                command += [
                    f"-JSCENARIO_FILE={plan_path}",
                    f"-JSTEPS={len(settings.scenario['steps'])}",
                ]
            result = run_process(
                _subprocess_command(command),
                timeout=settings.duration_seconds + 30,
                cancel_event=cancel_event,
                env={
                    **os.environ,
                    "PULSECHECK_REQUEST_BODY": settings.request_body or "",
                    "PULSECHECK_AUTHORIZATION": (
                        f"Bearer {settings.access_token}"
                        if settings.access_token
                        else ""
                    ),
                    **token_environment(settings.access_tokens),
                },
            )
            if result.returncode != 0:
                message = f"JMeter exited with code {result.returncode}."
                detail = _failure_detail(result, settings)
                raise JMeterRunError(f"{message} {detail}" if detail else message)

            try:
                content = results_path.read_text(encoding="utf-8-sig")
            except FileNotFoundError as error:
                raise JMeterRunError(
                    "JMeter finished without producing a results file."
                ) from error
            except OSError as error:
                raise JMeterRunError(
                    f"Could not read JMeter results: {error}"
                ) from error
            return parse_jtl(content, settings.duration_seconds)
    except subprocess.TimeoutExpired as error:
        raise JMeterRunError(
            f"JMeter did not finish within {settings.duration_seconds + 30} seconds."
        ) from error
    except OSError as error:
        raise JMeterRunError(f"Could not start the JMeter run: {error}") from error
