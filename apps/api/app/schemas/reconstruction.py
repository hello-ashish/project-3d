from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import (
    ReconstructionJob,
    ReconstructionRun,
    ReconstructionSettings,
    Representation,
)


class CreateReconstructionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    capture_set_id: UUID | None = Field(default=None, alias="captureSetId")
    asset_ids: list[UUID] = Field(default_factory=list, alias="assetIds")
    settings: ReconstructionSettings = Field(default_factory=ReconstructionSettings)


class ReconstructionJobDetailResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job: ReconstructionJob
    latest_run: ReconstructionRun | None = Field(default=None, alias="latestRun")
    representations: list[Representation] = Field(default_factory=list)


class ReconstructionJobListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[ReconstructionJobDetailResponse]
    total: int


class PointCloudPreviewResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    total_points: int = Field(alias="totalPoints")
    sampled_points: int = Field(alias="sampledPoints")
    points: list[list[float]]
    colors: list[list[int]]
