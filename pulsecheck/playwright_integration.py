import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4


class PlaywrightIntegrationError(RuntimeError):
    pass


@dataclass
class RecordingSession:
    recording_id: str
    file_name: str
    script_path: Path
    log_path: Path
    process: subprocess.Popen[bytes]

    def response(self) -> dict[str, str | None]:
        return {
            "recording_id": self.recording_id,
            "status": self.status,
            "file_name": self.file_name,
            "script_path": str(self.script_path),
            "log_path": str(self.log_path),
            "log_tail": self.log_tail,
        }

    @property
    def status(self) -> str:
        return (
            "RUNNING"
            if self.process.poll() is None
            else "COMPLETED"
            if (
                self.process.returncode == 0
                and self.script_path.is_file()
                and self.script_path.stat().st_size > 0
            )
            else "FAILED"
        )

    @property
    def log_tail(self) -> str | None:
        if self.status == "RUNNING":
            return None
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")[-2_000:]
        except OSError as error:
            raise PlaywrightIntegrationError(
                "Could not read the Playwright codegen log."
            ) from error


def build_api_script(
    target_url: str,
    http_method: str,
    request_body: dict[str, Any] | list[Any] | None,
) -> str:
    body = (
        "None"
        if request_body is None
        else f"json.loads({json.dumps(json.dumps(request_body, ensure_ascii=True))})"
    )
    return f'''import json
import os

from playwright.sync_api import sync_playwright


TARGET_URL = {json.dumps(target_url)}
HTTP_METHOD = {json.dumps(http_method)}
REQUEST_BODY = {body}


def main() -> None:
    headers = {{}}
    token = os.environ.get("PULSECHECK_BEARER_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {{token}}"

    with sync_playwright() as playwright:
        request = playwright.request.new_context(
            extra_http_headers=headers,
            timeout=30_000,
        )
        try:
            response = request.fetch(
                TARGET_URL,
                method=HTTP_METHOD,
                data=REQUEST_BODY,
            )
            assert response.ok, f"Request failed with HTTP {{response.status}}"
            print(f"{{HTTP_METHOD}} {{TARGET_URL}} -> HTTP {{response.status}}")
        finally:
            request.dispose()


if __name__ == "__main__":
    main()
'''


def start_browser_recording(
    name: str,
    target_url: str,
    recordings_dir: Path,
) -> RecordingSession:
    try:
        if importlib.util.find_spec("playwright") is None:
            raise PlaywrightIntegrationError(
                "Playwright is not installed. Reinstall PulseCheck dependencies and run "
                "`python -m playwright install chromium`."
            )
    except (ImportError, ValueError) as error:
        raise PlaywrightIntegrationError(
            "Playwright is not available in the PulseCheck Python environment."
        ) from error

    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_")
    if not safe_name or not safe_name[0].isalnum():
        raise PlaywrightIntegrationError("The recording name is invalid.")

    try:
        output_dir = recordings_dir.expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise PlaywrightIntegrationError(
            "Could not create the configured Playwright recordings directory."
        ) from error

    recording_id = str(uuid4())
    file_name = f"{safe_name}-{recording_id[:8]}.py"
    script_path = output_dir / file_name
    log_path = script_path.with_suffix(".log")
    command = [
        sys.executable,
        "-m",
        "playwright",
        "codegen",
        "--target=python",
        "--output",
        str(script_path),
        target_url,
    ]
    try:
        with log_path.open("xb") as log_file:
            process = subprocess.Popen(
                command,
                cwd=output_dir,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
    except FileExistsError as error:
        raise PlaywrightIntegrationError(
            "A recording with this identifier already exists; start again."
        ) from error
    except OSError as error:
        raise PlaywrightIntegrationError(
            "Could not start Playwright codegen. Check the Python environment."
        ) from error

    return RecordingSession(
        recording_id=recording_id,
        file_name=file_name,
        script_path=script_path,
        log_path=log_path,
        process=process,
    )
