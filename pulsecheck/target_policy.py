import re
from urllib.parse import urlsplit, urlunsplit


LOCAL_TARGET_ORIGINS = (
    "http://127.0.0.1:8080",
    "http://localhost:8080",
)


class TargetPolicyError(ValueError):
    pass


def is_safe_service_path(path: str) -> bool:
    return (
        path.startswith("/")
        and not path.startswith("//")
        and "\\" not in path
        and re.fullmatch(r"/[A-Za-z0-9._~/-]*", path) is not None
        and not any(segment in {".", ".."} for segment in path.split("/"))
    )


def normalize_origin(value: str) -> str:
    normalized_value = value.strip()
    try:
        parsed = urlsplit(normalized_value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise TargetPolicyError("Target URL is invalid.") from error
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
        or any(character.isspace() for character in normalized_value)
    ):
        raise TargetPolicyError(
            "Targets must be an HTTP(S) origin without credentials, path, query, or fragment."
        )
    try:
        normalized_host = hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise TargetPolicyError("Target hostname is invalid.") from error
    if ":" in normalized_host:
        normalized_host = f"[{normalized_host}]"
    default_port = 443 if parsed.scheme == "https" else 80
    effective_port = port or default_port
    return f"{parsed.scheme.lower()}://{normalized_host}:{effective_port}"


def parse_allowed_origins(value: str | None) -> tuple[str, ...]:
    origins = list(LOCAL_TARGET_ORIGINS)
    if value:
        for item in value.split(","):
            normalized = normalize_origin(item)
            if normalized not in origins:
                origins.append(normalized)
    return tuple(origins)


def target_url_for_base_url(base_url: str) -> str:
    origin = normalize_origin(base_url)
    parsed = urlsplit(origin)
    default_port = 443 if parsed.scheme == "https" else 80
    hostname = parsed.hostname
    if hostname is None:
        raise TargetPolicyError("Target URL is invalid.")
    netloc = hostname
    if ":" in hostname:
        netloc = f"[{hostname}]"
    port = parsed.port
    if port is not None and port != default_port:
        netloc = f"{netloc}:{port}"
    return urlunsplit((parsed.scheme, netloc, "/health", "", ""))


def validate_service_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    try:
        parsed = urlsplit(normalized)
        hostname = parsed.hostname
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise TargetPolicyError("Service URL port is outside the valid range.")
    except ValueError as error:
        raise TargetPolicyError("Service base URL is invalid.") from error
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(character.isspace() for character in normalized)
        or (parsed.path and not is_safe_service_path(parsed.path))
    ):
        raise TargetPolicyError(
            "Service base URLs must be HTTP(S), without credentials, query, or fragment."
        )
    normalize_origin(urlunsplit((parsed.scheme, parsed.netloc, "", "", "")))
    return normalized


def build_service_target_url(base_url: str, endpoint_path: str) -> str:
    normalized_base_url = validate_service_base_url(base_url)
    if (
        not is_safe_service_path(endpoint_path)
        or endpoint_path.startswith("//")
        or "?" in endpoint_path
        or "#" in endpoint_path
        or any(character.isspace() or ord(character) < 32 for character in endpoint_path)
    ):
        raise TargetPolicyError(
            "Endpoint paths must be absolute paths without query or fragment."
        )
    target_url = f"{normalized_base_url}{endpoint_path}"
    if len(target_url) > 2048:
        raise TargetPolicyError("The combined service endpoint URL is too long.")
    return target_url


def is_allowed_service_target_url(
    target_url: str,
    allowed_origins: tuple[str, ...],
) -> bool:
    try:
        parsed = urlsplit(target_url)
        if (
            (parsed.path and not is_safe_service_path(parsed.path))
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            return False
        origin = normalize_origin(
            urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
        )
    except (TargetPolicyError, UnicodeError, ValueError):
        return False
    return origin in allowed_origins


def is_allowed_target_url(target_url: str, allowed_origins: tuple[str, ...]) -> bool:
    try:
        parsed = urlsplit(target_url)
        if parsed.path != "/health" or parsed.query or parsed.fragment:
            return False
        origin = normalize_origin(
            urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
        )
    except (TargetPolicyError, UnicodeError, ValueError):
        return False
    return origin in allowed_origins
