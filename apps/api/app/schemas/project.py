from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_scene_schema import Scene
from stark_shared_types import LengthUnit, Project, ProjectCategory, ProjectRole


class CreateProjectRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    category: ProjectCategory = "general"
    unit_system: LengthUnit = Field(default="meter", alias="unitSystem")
    template_id: UUID | None = Field(default=None, alias="templateId")


class UpdateProjectRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    category: ProjectCategory | None = None
    status: Literal["active", "archived"] | None = None


class ProjectListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[Project]
    total: int


class ProjectDetailResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    project: Project
    active_scene: Scene | None = Field(default=None, alias="activeScene")
    scene_count: int = Field(alias="sceneCount")
    node_count: int = Field(alias="nodeCount")
    role: ProjectRole


class SceneListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[Scene]
    total: int
