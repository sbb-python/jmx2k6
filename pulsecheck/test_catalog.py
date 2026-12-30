import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


TestTool = Literal["k6", "jmeter"]
MAX_TEST_FILES = 200
MAX_PREVIEW_BYTES = 256 * 1024

_APPROVED_PLAN_HASHES = {
    ("k6", "local-health-check.js"): (
        "a70e6ee31675e3fa67351c2a9ea135e675fa83752f2c54122cfe6f682c3460a3"
    ),
    ("jmeter", "local-health-check.jmx"): (
        "c6e3911d54a508b25a2443517ff0528e0902be75c5b459ba546414b8734ab32d"
    ),
}
_TEST_DETAILS = {
    ("k6", "local-health-check.js"): (
        "Local health check",
        "Bounded k6 check against the selected allow-listed /health target.",
    ),
    ("jmeter", "local-health-check.jmx"): (
        "Local health check",
        "Bounded JMeter check against the selected allow-listed /health target.",
    ),
    ("jmeter", "jmeter-basics-local.jmx"): (
        "JMeter basics",
        "Learning plan preview. This plan is not enabled for execution.",
    ),
}


class TestNotRunnableError(ValueError):
    pass


@dataclass(frozen=True)
class TestDefinition:
    id: str
    tool: TestTool
    name: str
    path: str
    description: str
    runnable: bool
    previewable: bool
    file_path: Path


def list_test_files(test_directory: Path) -> tuple[list[TestDefinition], bool]:
    root = test_directory.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Test directory does not exist: {root}")

    definitions: list[TestDefinition] = []
    truncated = False
    candidates = sorted(
        (
            path
            for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() in {".js", ".jmx"}
        ),
        key=lambda path: path.relative_to(root).as_posix().casefold(),
    )
    for candidate in candidates:
        if len(definitions) >= MAX_TEST_FILES:
            truncated = True
            break
        resolved_path = candidate.resolve(strict=True)
        try:
            relative_path = resolved_path.relative_to(root).as_posix()
        except ValueError:
            continue

        suffix = resolved_path.suffix.lower()
        tool: TestTool = "k6" if suffix == ".js" else "jmeter"
        file_name = resolved_path.name
        key = (tool, file_name)
        name, description = _TEST_DETAILS.get(
            key,
            (
                file_name,
                "Preview only. This file is not approved to run.",
            ),
        )
        file_size = resolved_path.stat().st_size
        previewable = file_size <= MAX_PREVIEW_BYTES
        content_hash = None
        approved_hash = _APPROVED_PLAN_HASHES.get(key)
        if previewable and approved_hash is not None:
            content = resolved_path.read_bytes().replace(b"\r\n", b"\n")
            content_hash = hashlib.sha256(content).hexdigest()
        runnable = approved_hash is not None and content_hash == approved_hash
        relative_id = hashlib.sha256(
            f"{tool}:{relative_path}".encode("utf-8")
        ).hexdigest()
        definitions.append(
            TestDefinition(
                id=relative_id,
                tool=tool,
                name=name,
                path=relative_path,
                description=description,
                runnable=runnable,
                previewable=previewable,
                file_path=resolved_path,
            )
        )
    return definitions, truncated


def get_test(test_id: str, test_directory: Path) -> TestDefinition:
    definitions, _ = list_test_files(test_directory)
    for definition in definitions:
        if definition.id == test_id:
            return definition
    raise TestNotRunnableError("The selected test was not found in the test library.")


def get_default_test(tool: TestTool, test_directory: Path) -> TestDefinition:
    expected_name = "local-health-check.js" if tool == "k6" else "local-health-check.jmx"
    definitions, _ = list_test_files(test_directory)
    for definition in definitions:
        if definition.path == expected_name and definition.tool == tool:
            if definition.runnable:
                return definition
            raise TestNotRunnableError(
                "The default local test has changed and is no longer approved to run."
            )
    raise TestNotRunnableError(
        f"The approved default {tool} test is missing from the test library."
    )


def require_runnable_test(test_id: str, tool: str, test_directory: Path) -> TestDefinition:
    definition = get_test(test_id, test_directory)
    if definition.tool != tool:
        raise TestNotRunnableError("The selected test does not match the chosen runner.")
    if not definition.runnable:
        raise TestNotRunnableError(
            "This test is available to preview but is not approved to run."
        )
    return definition
