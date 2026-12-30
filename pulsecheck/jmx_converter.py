from collections.abc import Iterator
import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass

from .limits import HARD_MAX_DURATION_SECONDS, HARD_MAX_VIRTUAL_USERS


MAX_JMX_SOURCE_BYTES = 256 * 1024
MAX_JMX_ELEMENTS = 10_000
MAX_JMX_DEPTH = 64
MAX_CONVERTED_SAMPLERS = 50
_LOAD_GATE_NAME = "Load stage gate"
MAX_VIRTUAL_USERS = HARD_MAX_VIRTUAL_USERS
MAX_DURATION_SECONDS = HARD_MAX_DURATION_SECONDS


class JMeterConversionError(ValueError):
    pass


@dataclass(frozen=True)
class JMeterConversion:
    source: str
    warnings: list[str]
    converted_samplers: int


@dataclass(frozen=True)
class _Sampler:
    delay_seconds: float


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _property(element: ElementTree.Element, name: str) -> str | None:
    for candidate in element.iter():
        if candidate.get("name") == name:
            return candidate.text or ""
    return None


def _resolve_property_default(value: str, property_name: str) -> str:
    match = re.fullmatch(
        rf"\$\{{__P\({re.escape(property_name)},\s*([^)]*)\)\}}",
        value.strip(),
    )
    return match.group(1).strip() if match else value.strip()


def _entries(
    hash_tree: ElementTree.Element,
) -> Iterator[tuple[ElementTree.Element, ElementTree.Element | None]]:
    children = list(hash_tree)
    index = 0
    while index < len(children):
        element = children[index]
        if _local_name(element.tag) == "hashTree":
            index += 1
            continue
        child_tree = None
        if (
            index + 1 < len(children)
            and _local_name(children[index + 1].tag) == "hashTree"
        ):
            child_tree = children[index + 1]
            index += 2
        else:
            index += 1
        yield element, child_tree


def _validate_tree(root: ElementTree.Element) -> None:
    stack = [(root, 1)]
    count = 0
    while stack:
        element, depth = stack.pop()
        count += 1
        if count > MAX_JMX_ELEMENTS:
            raise JMeterConversionError("The JMeter plan contains too many XML elements.")
        if depth > MAX_JMX_DEPTH:
            raise JMeterConversionError("The JMeter plan XML is nested too deeply.")
        stack.extend((child, depth + 1) for child in element)


def _parse_integer(value: str | None, default: int) -> int:
    if value is None:
        return default
    normalized = value.strip()
    property_default = re.fullmatch(r"\$\{__P\([^,]+,\s*(-?\d+)\)\}", normalized)
    if property_default:
        normalized = property_default.group(1)
    try:
        return int(normalized)
    except ValueError:
        return default


def _is_integer_value(value: str) -> bool:
    normalized = value.strip()
    property_default = re.fullmatch(r"\$\{__P\([^,]+,\s*-?\d+\)\}", normalized)
    if property_default:
        return True
    try:
        int(normalized)
    except ValueError:
        return False
    return True


def _find_thread_groups(
    hash_tree: ElementTree.Element,
) -> list[tuple[ElementTree.Element, ElementTree.Element | None]]:
    groups = []
    for element, child_tree in _entries(hash_tree):
        test_class = element.get("testclass", "")
        if test_class in {"ThreadGroup", "SetupThreadGroup", "PostThreadGroup"}:
            groups.append((element, child_tree))
        elif child_tree is not None:
            groups.extend(_find_thread_groups(child_tree))
    return groups


def _is_supported_response_assertion(element: ElementTree.Element) -> bool:
    field = _property(element, "Assertion.test_field")
    assertion_strings = {
        (candidate.text or "").strip()
        for collection in element.iter()
        if collection.get("name") == "Asserion.test_strings"
        for candidate in collection.iter()
        if candidate is not collection
    }
    return field == "Assertion.response_code" and assertion_strings == {"200"}


def _warn_untranslated_assertions(
    hash_tree: ElementTree.Element,
    warnings: list[str],
) -> None:
    for element, child_tree in _entries(hash_tree):
        test_class = element.get("testclass", "")
        if test_class == "ResponseAssertion":
            if not _is_supported_response_assertion(element):
                warnings.append(
                    "A response assertion was not translated; generated code checks for HTTP 200."
                )
        elif test_class.endswith("Assertion"):
            warnings.append(f"Skipped unsupported JMeter assertion {test_class}.")
        elif child_tree is not None:
            _warn_untranslated_assertions(child_tree, warnings)


def _convert_group(
    thread_group: ElementTree.Element,
    hash_tree: ElementTree.Element,
    warnings: list[str],
) -> tuple[list[_Sampler], int, int, bool]:
    raw_users_value = _property(thread_group, "ThreadGroup.num_threads")
    raw_users = _parse_integer(raw_users_value, 1)
    if raw_users_value is not None and not _is_integer_value(raw_users_value):
        warnings.append("Thread Group virtual users were unresolved; using 1.")
    users = min(max(raw_users, 1), MAX_VIRTUAL_USERS)
    if users != raw_users:
        warnings.append(
            f"Thread Group virtual users ({raw_users}) were bounded to {users}."
        )

    scheduler_enabled = (
        (_property(thread_group, "ThreadGroup.scheduler") or "").strip().lower()
        == "true"
    )
    raw_duration_value = _property(thread_group, "ThreadGroup.duration")
    raw_duration = _parse_integer(raw_duration_value, 5)
    if (
        scheduler_enabled
        and raw_duration_value
        and not _is_integer_value(raw_duration_value)
    ):
        warnings.append("Thread Group duration was unresolved; using 5 seconds.")
    duration = min(max(raw_duration, 1), MAX_DURATION_SECONDS)
    if scheduler_enabled and duration != raw_duration:
        warnings.append(
            f"Thread Group duration ({raw_duration}s) was bounded to {duration}s."
        )

    loop_values = [
        _parse_integer(candidate.text, 1)
        for candidate in thread_group.iter()
        if candidate.get("name") == "LoopController.loops"
    ]
    loops = loop_values[0] if loop_values else 1
    raw_loop_values = [
        candidate.text
        for candidate in thread_group.iter()
        if candidate.get("name") == "LoopController.loops"
    ]
    if raw_loop_values and raw_loop_values[0] and not _is_integer_value(raw_loop_values[0]):
        warnings.append("Thread Group loop count was unresolved; using 1 iteration.")

    samplers: list[_Sampler] = []

    def walk(
        scope: ElementTree.Element,
        delay_seconds: float = 0,
    ) -> None:
        current_delay = delay_seconds
        for element, child_tree in _entries(scope):
            test_class = element.get("testclass", "")
            if test_class == "ConstantTimer":
                raw_delay_value = _property(element, "ConstantTimer.delay")
                raw_delay = _parse_integer(raw_delay_value, 0)
                if raw_delay_value and not _is_integer_value(raw_delay_value):
                    warnings.append("Constant Timer delay was unresolved; using 0ms.")
                bounded_delay = min(max(raw_delay, 0), 5_000)
                if bounded_delay != raw_delay:
                    warnings.append(
                        f"Constant Timer delay ({raw_delay}ms) was bounded to 5000ms."
                    )
                current_delay += bounded_delay / 1000
                continue
            if test_class == "HTTPSamplerProxy":
                protocol = _resolve_property_default(
                    _property(element, "HTTPSampler.protocol") or "http",
                    "TARGET_PROTOCOL",
                ).lower()
                domain = _resolve_property_default(
                    _property(element, "HTTPSampler.domain") or "",
                    "TARGET_HOST",
                ).lower()
                port_value = _resolve_property_default(
                    _property(element, "HTTPSampler.port") or "80",
                    "TARGET_PORT",
                )
                port = _parse_integer(port_value, 80)
                path = _resolve_property_default(
                    _property(element, "HTTPSampler.path") or "",
                    "TARGET_PATH",
                )
                method = _resolve_property_default(
                    _property(element, "HTTPSampler.method") or "GET",
                    "HTTP_METHOD",
                ).upper()
                body = (_property(element, "Argument.value") or "").strip()
                if body in {
                    "${__env(PULSECHECK_REQUEST_BODY,)}",
                    "${__groovy(System.getenv('PULSECHECK_REQUEST_BODY') ?: '')}",
                }:
                    body = ""
                if (
                    protocol != "http"
                    or domain != "127.0.0.1"
                    or port != 8080
                    or path != "/health"
                ):
                    warnings.append(
                        f"Skipped sampler {element.get('testname', '(unnamed)')!r}: "
                        "only http://127.0.0.1:8080/health is supported."
                    )
                elif method != "GET" or body:
                    warnings.append(
                        f"Skipped sampler {element.get('testname', '(unnamed)')!r}: "
                        "only GET requests without JMeter arguments or a body are supported."
                    )
                elif len(samplers) >= MAX_CONVERTED_SAMPLERS:
                    warnings.append(
                        f"Only the first {MAX_CONVERTED_SAMPLERS} supported samplers are converted."
                    )
                else:
                    samplers.append(_Sampler(delay_seconds=current_delay))
                if child_tree is not None:
                    _warn_untranslated_assertions(child_tree, warnings)
                continue
            if test_class == "HeaderManager":
                warnings.append(
                    "Header Manager values were not copied; headers may contain credentials."
                )
                continue
            if test_class == "ResponseAssertion":
                if not _is_supported_response_assertion(element):
                    warnings.append(
                        "A response assertion was not translated; generated code checks for HTTP 200."
                    )
                continue
            if element.get("testname") == _LOAD_GATE_NAME and test_class == "JSR223Sampler":
                # PulseCheck's own pacing element: keep its default think time.
                for timer, _ in _entries(child_tree) if child_tree is not None else ():
                    think_time = _resolve_property_default(
                        _property(timer, "ConstantTimer.delay") or "0", "THINK_TIME_MS"
                    )
                    current_delay += min(max(_parse_integer(think_time, 0), 0), 5_000) / 1000
                continue
            if test_class.endswith("Sampler"):
                warnings.append(
                    f"Skipped unsupported JMeter sampler {test_class}."
                )
                continue
            if test_class.endswith("Timer") and test_class:
                warnings.append(f"Skipped unsupported JMeter timer {test_class}.")
                continue
            if test_class.endswith("Controller") and test_class:
                warnings.append(
                    f"Skipped unsupported JMeter controller {test_class} and its children."
                )
                continue
            if test_class.endswith(("Assertion", "Config", "Processor", "Extractor")):
                warnings.append(
                    f"Skipped unsupported JMeter component {test_class}."
                )
                continue
            if child_tree is not None:
                walk(child_tree, current_delay)

    walk(hash_tree)
    if scheduler_enabled:
        execution_value = min(max(duration, 1), MAX_DURATION_SECONDS)
    elif loops > 0:
        execution_value = min(loops, MAX_DURATION_SECONDS)
        if execution_value != loops:
            warnings.append(
                f"Thread Group iterations ({loops}) were bounded to {execution_value}."
            )
    else:
        execution_value = MAX_DURATION_SECONDS
        warnings.append(
            f"Unbounded Thread Group loops were converted to a "
            f"{MAX_DURATION_SECONDS}-second k6 run."
        )

    raw_ramp_time = _property(thread_group, "ThreadGroup.ramp_time")
    ramp_time = _parse_integer(raw_ramp_time, 0)
    if raw_ramp_time and not _is_integer_value(raw_ramp_time):
        warnings.append("Thread Group ramp-up time was unresolved; using 0 seconds.")
    if ramp_time > 0:
        warnings.append("Thread Group ramp-up time is not represented in the k6 output.")
    return samplers, users, execution_value, scheduler_enabled


def convert_jmeter_to_k6(source: str) -> JMeterConversion:
    if len(source.encode("utf-8")) > MAX_JMX_SOURCE_BYTES:
        raise JMeterConversionError("The JMeter plan is too large to convert.")
    try:
        root = ElementTree.fromstring(source)
    except ElementTree.ParseError as error:
        raise JMeterConversionError(f"Invalid JMeter XML: {error}.") from error
    if _local_name(root.tag) != "jmeterTestPlan":
        raise JMeterConversionError("The selected XML is not a JMeter test plan.")
    _validate_tree(root)

    root_tree = next(
        (
            child
            for child in root
            if _local_name(child.tag) == "hashTree"
        ),
        None,
    )
    if root_tree is None:
        raise JMeterConversionError("The JMeter plan has no root hash tree.")
    plan_tree = next(
        (
            child_tree
            for element, child_tree in _entries(root_tree)
            if element.get("testclass") == "TestPlan"
            and child_tree is not None
        ),
        None,
    )
    if plan_tree is None:
        raise JMeterConversionError("The JMeter plan has no Test Plan element.")

    thread_groups = _find_thread_groups(plan_tree)
    warnings: list[str] = []
    if not thread_groups:
        raise JMeterConversionError("The JMeter plan contains no supported Thread Group.")
    if len(thread_groups) > 1:
        warnings.append("Only the first Thread Group is converted.")

    standard_groups = [
        group for group in thread_groups if group[0].get("testclass") == "ThreadGroup"
    ]
    if not standard_groups:
        raise JMeterConversionError(
            "Only a standard JMeter Thread Group can be converted."
        )
    if len(standard_groups) > 1:
        warnings.append("Only the first standard Thread Group is converted.")
    if len(standard_groups) < len(thread_groups):
        warnings.append("Setup and tearDown Thread Groups are not converted.")
    thread_group, group_tree = standard_groups[0]
    if group_tree is None:
        raise JMeterConversionError("The Thread Group has no child hash tree.")

    samplers, users, execution_value, duration_mode = _convert_group(
        thread_group,
        group_tree,
        warnings,
    )
    if not samplers:
        raise JMeterConversionError(
            "No supported GET sampler for http://127.0.0.1:8080/health was found."
        )

    if duration_mode:
        scenario_options = (
            f'"executor": "constant-vus",\n'
            f'      "vus": {users},\n'
            f'      "duration": "{execution_value}s"'
        )
    else:
        scenario_options = (
            f'"executor": "per-vu-iterations",\n'
            f'      "vus": {users},\n'
            f'      "iterations": {execution_value},\n'
            f'      "maxDuration": "{MAX_DURATION_SECONDS}s"'
        )

    sample_lines = []
    for index, sampler in enumerate(samplers, start=1):
        if sampler.delay_seconds:
            sample_lines.append(f"  sleep({sampler.delay_seconds:g});")
        sample_lines.extend(
            [
                f'  const response{index} = http.get("http://127.0.0.1:8080/health", {{ timeout: "2s" }});',
                f'  check(response{index}, {{ "GET /health returns HTTP 200": (res) => res.status === 200 }});',
            ]
        )

    generated_source = (
        'import http from "k6/http";\n'
        'import { check, sleep } from "k6";\n\n'
        "export const options = {\n"
        "  scenarios: {\n"
        "    converted_jmeter_plan: {\n"
        f"      {scenario_options},\n"
        "    },\n"
        "  },\n"
        "};\n\n"
        "export default function () {\n"
        + "\n".join(sample_lines)
        + "\n}\n"
    )
    return JMeterConversion(
        source=generated_source,
        warnings=list(dict.fromkeys(warnings)),
        converted_samplers=len(samplers),
    )
