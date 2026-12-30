from datetime import datetime
from typing import Any, Literal
import json
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from .limits import (
    DEFAULT_THINK_TIME_MS,
    HARD_MAX_DURATION_SECONDS,
    HARD_MAX_VIRTUAL_USERS,
    MAX_LOAD_STAGES,
    MAX_THINK_TIME_MS,
    MIN_THINK_TIME_MS,
)
from .target_policy import TargetPolicyError, build_service_target_url, validate_service_base_url


class RunThresholds(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    max_p90_ms: float | None = Field(default=None, ge=0, le=1_000_000_000)
    max_p95_ms: float | None = Field(default=None, ge=0, le=1_000_000_000)
    max_p99_ms: float | None = Field(default=None, ge=0, le=1_000_000_000)
    max_error_rate: float | None = Field(default=None, ge=0, le=1)
    min_throughput_per_second: float | None = Field(default=None, ge=0, le=1_000_000_000)


class LoadStage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    duration_seconds: int = Field(ge=1, le=HARD_MAX_DURATION_SECONDS)
    target_users: int = Field(ge=0, le=HARD_MAX_VIRTUAL_USERS)


class LoadProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    think_time_ms: int = Field(
        default=DEFAULT_THINK_TIME_MS, ge=MIN_THINK_TIME_MS, le=MAX_THINK_TIME_MS
    )
    stages: list[LoadStage] = Field(default_factory=list, max_length=MAX_LOAD_STAGES)


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tool: Literal["k6", "jmeter"]
    test_id: str | None = Field(default=None, min_length=1, max_length=64)
    environment_id: str | None = Field(default=None, min_length=1, max_length=36)
    endpoint_id: str | None = Field(default=None, min_length=1, max_length=36)
    confirm_non_get: bool = False
    virtual_users: int = Field(ge=1, le=HARD_MAX_VIRTUAL_USERS)
    duration_seconds: int = Field(ge=1, le=HARD_MAX_DURATION_SECONDS)
    thresholds: RunThresholds | None = None
    load_profile: LoadProfile | None = None
    saved_scenario_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def scenario_replaces_test_and_endpoint(self) -> "CreateRunRequest":
        if self.saved_scenario_id is not None:
            if self.environment_id is None:
                raise ValueError("Select an environment before running a scenario.")
            if self.test_id is not None or self.endpoint_id is not None:
                raise ValueError("A scenario run cannot also select a test or endpoint.")
        return self

    @model_validator(mode="after")
    def stages_must_match_users_and_duration(self) -> "CreateRunRequest":
        stages = self.load_profile.stages if self.load_profile else []
        if stages and (
            sum(stage.duration_seconds for stage in stages) != self.duration_seconds
            or max(stage.target_users for stage in stages) != self.virtual_users
        ):
            raise ValueError(
                "Stage durations must add up to duration_seconds, and the highest "
                "stage must equal virtual_users."
            )
        return self


class TestFileResponse(BaseModel):
    id: str
    tool: Literal["k6", "jmeter"]
    name: str
    path: str
    description: str
    runnable: bool
    previewable: bool


class TestCatalogResponse(BaseModel):
    directory: str
    tests: list[TestFileResponse]
    truncated: bool


class TestLibraryPathRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    path: str = Field(min_length=1, max_length=4096)
    tool: Literal["k6", "jmeter"] | None = None


class TestLibraryPathResponse(BaseModel):
    path: str
    tool: Literal["k6", "jmeter"] | None = None


class PlanExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=80)
    virtual_users: int = Field(ge=1, le=HARD_MAX_VIRTUAL_USERS)
    duration_seconds: int = Field(ge=1, le=HARD_MAX_DURATION_SECONDS)
    timer_delay_ms: int = Field(ge=0, le=5000)
    expected_status_code: int = Field(ge=100, le=599)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Plan name cannot be blank.")
        return normalized


class PlanExportResponse(BaseModel):
    file_name: str
    jmeter_source: str
    k6_source: str


class PlaywrightApiScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    target_url: str = Field(min_length=1, max_length=2048)
    http_method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    request_body: dict[str, Any] | list[Any] | None = None

    @field_validator("request_body")
    @classmethod
    def request_body_must_be_bounded_json(
        cls,
        value: dict[str, Any] | list[Any] | None,
    ) -> dict[str, Any] | list[Any] | None:
        if value is not None:
            try:
                body_size = len(json.dumps(value, allow_nan=False).encode("utf-8"))
            except (TypeError, ValueError, RecursionError) as error:
                raise ValueError("Request body must contain valid JSON values.") from error
            if body_size > 65_536:
                raise ValueError("JSON request body must be no larger than 64 KiB.")
        return value


class PlaywrightApiScriptResponse(BaseModel):
    file_name: str
    source: str


class PlaywrightRecordingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    target_url: str = Field(min_length=1, max_length=2048)


class PlaywrightRecordingResponse(BaseModel):
    recording_id: str
    status: Literal["RUNNING", "COMPLETED", "FAILED"]
    file_name: str
    script_path: str
    log_path: str
    log_tail: str | None = None


class TestSourceResponse(TestFileResponse):
    source: str


class JMeterConversionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    test_id: str = Field(min_length=1, max_length=64)


class JMeterConversionResponse(BaseModel):
    file_name: str
    source: str
    warnings: list[str]
    converted_samplers: int


class EnvironmentProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=1, max_length=2048)
    description: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Environment name cannot be blank.")
        return normalized

    @field_validator("base_url")
    @classmethod
    def base_url_must_be_http_without_credentials(cls, value: str) -> str:
        normalized = value.strip()
        try:
            parsed = urlsplit(normalized)
            hostname = parsed.hostname
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError("Port is outside the valid range.")
        except ValueError as error:
            raise ValueError("Enter a valid HTTP or HTTPS reference URL.") from error
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or not hostname
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
            or any(character.isspace() for character in normalized)
        ):
            raise ValueError(
                "Enter an HTTP or HTTPS origin without a path, query, fragment, or credentials."
            )
        return normalized.rstrip("/")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return value.strip()


class EnvironmentProfileResponse(BaseModel):
    id: str
    name: str
    base_url: str
    description: str
    allowed_to_run: bool
    requires_confirmation: bool
    model_config = ConfigDict(from_attributes=True)


class EnvironmentProfileListResponse(BaseModel):
    profiles: list[EnvironmentProfileResponse]


class OAuthProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=80)
    token_url: str = Field(min_length=1, max_length=2048)
    grant_type: Literal["password", "client_credentials"] = "password"
    credential_store: Literal["encrypted", "keyring"] = "encrypted"
    client_auth_method: Literal["basic", "post"] = "basic"
    scopes: str = Field(default="", max_length=1000)
    client_id: SecretStr | None = None
    client_secret: SecretStr | None = None
    username: SecretStr | None = None
    password: SecretStr | None = None

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("OAuth profile name cannot be blank.")
        return normalized

    @field_validator("token_url")
    @classmethod
    def token_url_must_be_http_without_credentials(cls, value: str) -> str:
        normalized = value.strip()
        try:
            parsed = urlsplit(normalized)
            hostname = parsed.hostname
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError("Port is outside the valid range.")
        except ValueError as error:
            raise ValueError("Enter a valid OAuth token URL.") from error
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.startswith("/")
            or any(character.isspace() for character in normalized)
        ):
            raise ValueError(
                "Enter an HTTP(S) token URL without credentials, query, or fragment."
            )
        return normalized

    @field_validator("scopes")
    @classmethod
    def normalize_scopes(cls, value: str) -> str:
        return " ".join(value.split())


class OAuthProfileResponse(BaseModel):
    id: str
    name: str
    token_url: str
    grant_type: Literal["password", "client_credentials"]
    credential_store: Literal["encrypted", "keyring"]
    client_auth_method: Literal["basic", "post"]
    scopes: str
    has_credentials: bool


class OAuthProfileListResponse(BaseModel):
    profiles: list[OAuthProfileResponse]


class ServiceBaseUrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    environment_id: str = Field(min_length=1, max_length=36)
    base_url: str = Field(min_length=1, max_length=2048)

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        try:
            return validate_service_base_url(value)
        except TargetPolicyError as error:
            raise ValueError(str(error)) from error


class ServiceBaseUrlResponse(BaseModel):
    environment_id: str
    environment_name: str
    base_url: str
    allowed_to_run: bool
    requires_confirmation: bool


class MicroserviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    default_oauth_profile_id: str | None = Field(default=None, max_length=36)
    base_urls: list[ServiceBaseUrlRequest] = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Service name cannot be blank.")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return value.strip()


class MicroserviceResponse(BaseModel):
    id: str
    name: str
    description: str
    default_oauth_profile_id: str | None
    base_urls: list[ServiceBaseUrlResponse]
    endpoints: list["ServiceEndpointResponse"]


class MicroserviceListResponse(BaseModel):
    services: list[MicroserviceResponse]


class ServiceEndpointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=120)
    path: str = Field(min_length=1, max_length=2048)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    request_body: dict[str, Any] | list[Any] | None = None
    oauth_profile_id: str | None = Field(default=None, max_length=36)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Endpoint name cannot be blank.")
        return normalized

    @field_validator("path")
    @classmethod
    def path_must_be_absolute_and_safe(cls, value: str) -> str:
        normalized = value.strip()
        try:
            build_service_target_url("https://validation.invalid", normalized)
        except TargetPolicyError as error:
            raise ValueError(str(error)) from error
        return normalized

    @field_validator("request_body")
    @classmethod
    def request_body_must_be_bounded_json(
        cls,
        value: dict[str, Any] | list[Any] | None,
    ) -> dict[str, Any] | list[Any] | None:
        if value is not None:
            try:
                body_size = len(
                    json.dumps(value, allow_nan=False).encode("utf-8")
                )
            except (TypeError, ValueError, RecursionError) as error:
                raise ValueError("Request body must contain valid JSON values.") from error
            if body_size > 65_536:
                raise ValueError("JSON request body must be no larger than 64 KiB.")
        return value


class ServiceEndpointResponse(BaseModel):
    id: str
    service_id: str
    service_name: str
    name: str
    path: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    request_body: dict[str, Any] | list[Any] | None
    oauth_profile_id: str | None
    effective_oauth_profile_id: str | None


class ServiceEndpointListResponse(BaseModel):
    endpoints: list[ServiceEndpointResponse]


class EngineConfigurationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    k6_path: str | None = Field(default=None, max_length=4096)
    jmeter_path: str | None = Field(default=None, max_length=4096)

    @field_validator("k6_path", "jmeter_path")
    @classmethod
    def normalize_executable_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class EngineConfigurationResponse(BaseModel):
    k6_path: str | None
    jmeter_path: str | None


class RunMetricsResponse(BaseModel):
    requests: int
    avg_response_time_ms: float
    p95_response_time_ms: float
    failed_request_rate: float
    p90_response_time_ms: float | None = None
    p99_response_time_ms: float | None = None
    throughput_per_second: float | None = None
    error_breakdown: dict[str, int] | None = None
    time_series: list[dict[str, int | float]] | None = None
    quality_gate: dict[str, Any] | None = None


class RunResponse(BaseModel):
    id: str
    tool: Literal["k6", "jmeter"]
    scenario_id: str
    endpoint_id: str | None
    endpoint_name: str
    http_method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    environment_id: str | None
    environment_name: str
    target_url: str
    status: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"]
    cancel_requested_at: datetime | None = None
    virtual_users: int
    duration_seconds: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    metrics: RunMetricsResponse | None
    thresholds: RunThresholds | None = None
    load_profile: LoadProfile | None = None
    error_message: str | None
    model_config = ConfigDict(from_attributes=True)


class RunListResponse(BaseModel):
    runs: list[RunResponse]


class AppConfigResponse(BaseModel):
    mode: Literal["LOCAL"]
    scenario_id: Literal["local-health-check"]
    scenario_name: str
    target_description: str
    tools: list[Literal["k6", "jmeter"]]
    max_virtual_users: int
    max_duration_seconds: int
    max_pending_runs: int
    notice: str


def metrics_payload(metrics: Any) -> dict[str, Any]:
    return {
        "requests": metrics.requests,
        "avg_response_time_ms": metrics.avg_response_time_ms,
        "p95_response_time_ms": metrics.p95_response_time_ms,
        "failed_request_rate": metrics.failed_request_rate,
        **(metrics.details or {}),
    }
