from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import Asset, CaptureSet


class ProjectCaptureQualitySummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    total_assets: int = Field(alias="totalAssets")
    ready_assets: int = Field(alias="readyAssets")
    blurry_count: int = Field(alias="blurryCount")
    near_duplicate_count: int = Field(alias="nearDuplicateCount")
    exposure_issue_count: int = Field(alias="exposureIssueCount")
    average_sharpness: float | None = Field(default=None, alias="averageSharpness")
    average_quality_score: float | None = Field(default=None, alias="averageQualityScore")
    warnings: list[str] = Field(default_factory=list)


class AssetListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[Asset]
    total: int
    quality_summary: ProjectCaptureQualitySummary = Field(alias="qualitySummary")


class BatchDeleteAssetsRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_ids: list[UUID] = Field(min_length=1, max_length=200, alias="assetIds")


class AssetFormatInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    extension: str
    kind: str
    mime_types: list[str] = Field(alias="mimeTypes")
    supported_for_upload: bool = Field(alias="supportedForUpload")
    status_label: str = Field(alias="statusLabel")
    notes: str


class CreateCaptureSetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    asset_ids: list[UUID] = Field(default_factory=list, alias="assetIds")


class UpdateCaptureSetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)


class CaptureSetAssetsRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_ids: list[UUID] = Field(min_length=1, max_length=500, alias="assetIds")


class CaptureSetListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[CaptureSet]
    total: int
