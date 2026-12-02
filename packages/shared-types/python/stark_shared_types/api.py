from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

DependencyState = Literal["healthy", "degraded", "unhealthy", "unconfigured"]


class DependencyHealth(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    status: DependencyState
    latency_ms: float | None = Field(default=None, alias="latencyMs")
    detail: str | None = None


class QueueErrorSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str = Field(alias="jobId")
    status: str
    summary: str
    updated_at: datetime = Field(alias="updatedAt")


class QueueTelemetry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    queued_count: int = Field(default=0, alias="queuedCount")
    running_count: int = Field(default=0, alias="runningCount")
    failed_count: int = Field(default=0, alias="failedCount")
    recent_errors: list[QueueErrorSummary] = Field(default_factory=list, alias="recentErrors")


class HealthResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: Literal["healthy", "degraded", "unhealthy"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    dependencies: dict[str, DependencyHealth]
    services: dict[str, DependencyHealth] = Field(default_factory=dict)
    queue: QueueTelemetry | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    error: ErrorDetail
    request_id: str | None = Field(default=None, alias="requestId")
    timestamp: datetime
