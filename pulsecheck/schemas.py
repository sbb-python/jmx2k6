from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tool: Literal["k6", "jmeter"]
    virtual_users: int = Field(ge=1, le=3)
    duration_seconds: int = Field(ge=1, le=30)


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
