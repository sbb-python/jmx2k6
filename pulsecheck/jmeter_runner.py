import csv
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .k6_runner import (
    K6RunError,
    RunMetrics,
    RunSettings,
    validate_settings,
)


_TEST_PLAN_PATH = Path(__file__).parent / "scripts" / "local-health-check.jmx"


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
        "-Jjmeter.save.saveservice.output_format=csv",
        "-Jjmeter.save.saveservice.print_field_names=true",
    ]


def parse_jtl(content: str) -> RunMetrics:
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


def run_jmeter(
    settings: RunSettings,
    test_plan_path: Path | None = None,
    executable_path: str | None = None,
) -> RunMetrics:
    try:
        validate_settings(settings)
    except K6RunError as error:
        raise JMeterRunError(str(error)) from error
    executable = find_jmeter_executable(executable_path)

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
            result = subprocess.run(
                _subprocess_command(command),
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
                message = f"JMeter exited with code {result.returncode}."
                if detail:
                    message = f"{message} {detail}"
                raise JMeterRunError(message)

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
            return parse_jtl(content)
    except subprocess.TimeoutExpired as error:
        raise JMeterRunError(
            f"JMeter did not finish within {settings.duration_seconds + 30} seconds."
        ) from error
    except OSError as error:
        raise JMeterRunError(f"Could not start the JMeter run: {error}") from error
