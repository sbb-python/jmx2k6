from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tool: Literal["k6", "jmeter"]
    test_id: str | None = Field(default=None, min_length=1, max_length=64)
    virtual_users: int = Field(ge=1, le=3)
    duration_seconds: int = Field(ge=1, le=30)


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
    virtual_users: int = Field(ge=1, le=3)
    duration_seconds: int = Field(ge=1, le=30)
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


class TestSourceResponse(TestFileResponse):
    source: str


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
            or parsed.username is not None
            or parsed.password is not None
            or any(character.isspace() for character in normalized)
        ):
            raise ValueError(
                "Enter an HTTP or HTTPS reference URL without credentials."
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
    model_config = ConfigDict(from_attributes=True)


class EnvironmentProfileListResponse(BaseModel):
    profiles: list[EnvironmentProfileResponse]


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


class RunResponse(BaseModel):
    id: str
    tool: Literal["k6", "jmeter"]
    scenario_id: str
    status: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED"]
    virtual_users: int
    duration_seconds: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    metrics: RunMetricsResponse | None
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


def metrics_payload(metrics: Any) -> dict[str, int | float]:
    return {
        "requests": metrics.requests,
        "avg_response_time_ms": metrics.avg_response_time_ms,
        "p95_response_time_ms": metrics.p95_response_time_ms,
        "failed_request_rate": metrics.failed_request_rate,
    }
