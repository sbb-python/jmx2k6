#!/usr/bin/env python3
"""Prepare the local PulseCheck environment on Windows, macOS, or Linux."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS_FILE = ROOT / "requirements.txt"


def is_windows() -> bool:
    return os.name == "nt"


def is_supported_python() -> bool:
    return sys.version_info >= (3, 12)


def venv_python_path() -> Path:
    if is_windows():
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def run_setup_command(command: list[str], description: str) -> bool:
    print(f"\n{description}...", flush=True)
    try:
        subprocess.run(command, cwd=ROOT, check=True)
    except subprocess.CalledProcessError as error:
        print(
            f"{description} failed with exit code {error.returncode}.",
            file=sys.stderr,
        )
        return False
    return True


def find_executable(*names: str) -> str | None:
    for name in names:
        executable = shutil.which(name)
        if executable:
            return executable
    return None


def report_external_tools() -> None:
    k6 = find_executable("k6")
    if k6 is None:
        program_files = os.environ.get("ProgramFiles")
        if program_files:
            installed_k6 = Path(program_files) / "k6" / "k6.exe"
            if installed_k6.is_file():
                k6 = str(installed_k6)

    jmeter = find_executable("jmeter", "jmeter.bat")
    java = find_executable("java")

    print("\nPerformance runner checks:")
    print(f"  k6: {'found at ' + k6 if k6 else 'not found (optional)'}")
    print(f"  Java: {'found at ' + java if java else 'not found (needed for JMeter)'}")
    print(
        "  Apache JMeter: "
        f"{'found at ' + jmeter if jmeter else 'not found on PATH (optional)'}"
    )
    if jmeter is None:
        print("    Install Apache JMeter and add its bin directory to PATH to use it.")
    if java is None:
        print("    Install a Java runtime and add it to PATH to run JMeter.")


def main() -> int:
    if not is_supported_python():
        print(
            "PulseCheck requires Python 3.12 or newer. "
            "Run this script with Python 3.12.",
            file=sys.stderr,
        )
        return 1
    if not REQUIREMENTS_FILE.is_file():
        print(f"Could not find {REQUIREMENTS_FILE}.", file=sys.stderr)
        return 1

    python_in_venv = venv_python_path()
    if not python_in_venv.is_file():
        if VENV_DIR.exists():
            print(
                f"{VENV_DIR} exists but has no Python interpreter. "
                "Rename or remove that environment, then rerun this script.",
                file=sys.stderr,
            )
            return 1
        if not run_setup_command(
            [sys.executable, "-m", "venv", str(VENV_DIR)],
            "Creating the virtual environment",
        ):
            return 1

    version_check = (
        "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    )
    result = subprocess.run(
        [str(python_in_venv), "-c", version_check],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(
            f"Could not check the virtual environment Python version: "
            f"{result.stderr.strip()}",
            file=sys.stderr,
        )
        return result.returncode
    try:
        venv_version = tuple(int(part) for part in result.stdout.strip().split("."))
    except ValueError:
        print("Could not read the virtual environment Python version.", file=sys.stderr)
        return 1
    if venv_version < (3, 12):
        print(
            f"The existing virtual environment uses Python {result.stdout.strip()}. "
            "Recreate .venv with Python 3.12 or newer, then rerun this script.",
            file=sys.stderr,
        )
        return 1

    if not run_setup_command(
        [
            str(python_in_venv),
            "-m",
            "pip",
            "install",
            "-r",
            str(REQUIREMENTS_FILE),
        ],
        "Installing PulseCheck dependencies",
    ):
        return 1
    if not run_setup_command(
        [str(python_in_venv), "-m", "pip", "check"],
        "Checking installed dependencies",
    ):
        return 1

    report_external_tools()
    configured_services = [
        name for name in ("DATABASE_URL", "REDIS_URL") if os.environ.get(name)
    ]
    if configured_services:
        print(
            "\nFor SQLite local mode, unset these environment variables before "
            f"starting PulseCheck: {', '.join(configured_services)}."
        )
    print("\nSetup complete. Start PulseCheck with:")
    if is_windows():
        print("  .\\.venv\\Scripts\\python.exe -m pulsecheck")
    else:
        print("  .venv/bin/python -m pulsecheck")
    print("No Docker, PostgreSQL, or Redis is required for local mode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
