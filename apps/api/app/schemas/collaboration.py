from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import ProjectRole, Vector3


class ProjectMemberOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    user_id: UUID = Field(alias="userId")
    email: str
    display_name: str = Field(alias="displayName")
    role: ProjectRole
    created_at: str = Field(alias="createdAt")


class InviteMemberRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    email: str = Field(min_length=3, max_length=255)
    role: ProjectRole = "viewer"


class UpdateMemberRoleRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    role: ProjectRole


class ProjectCommentOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    node_id: UUID | None = Field(default=None, alias="nodeId")
    parent_comment_id: UUID | None = Field(default=None, alias="parentCommentId")
    author_id: UUID = Field(alias="authorId")
    author_name: str = Field(alias="authorName")
    anchor_position: Vector3 | None = Field(default=None, alias="anchorPosition")
    body: str
    resolved: bool
    created_at: str = Field(alias="createdAt")


class CreateCommentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_id: UUID | None = Field(default=None, alias="nodeId")
    parent_comment_id: UUID | None = Field(default=None, alias="parentCommentId")
    anchor_position: Vector3 | None = Field(default=None, alias="anchorPosition")
    body: str = Field(min_length=1, max_length=2000)


class UpdateCommentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    body: str | None = Field(default=None, min_length=1, max_length=2000)
    resolved: bool | None = None


class CameraViewOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    name: str
    description: str | None = None
    position: Vector3
    target: Vector3
    fov: float
    camera_mode: str = Field(alias="cameraMode")
    render_mode: str = Field(alias="renderMode")
    sort_order: int = Field(alias="sortOrder")
    created_at: str = Field(alias="createdAt")


class CreateCameraViewRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    position: Vector3
    target: Vector3
    fov: float = Field(default=45.0, ge=15.0, le=120.0)
    camera_mode: str = Field(default="perspective", alias="cameraMode")
    render_mode: str = Field(default="high_graphics", alias="renderMode")


class ProjectShareOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    token: str
    label: str
    role: ProjectRole
    allow_embed: bool = Field(alias="allowEmbed")
    allow_download: bool = Field(alias="allowDownload")
    revoked: bool
    created_at: str = Field(alias="createdAt")


class CreateProjectShareRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    label: str = Field(default="Read-Only Presentation Link", min_length=1, max_length=120)
    allow_embed: bool = Field(default=True, alias="allowEmbed")
    allow_download: bool = Field(default=False, alias="allowDownload")


class ProjectRenderOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    title: str
    width: int
    height: int
    image_url: str = Field(alias="imageUrl")
    created_at: str = Field(alias="createdAt")


class CreateProjectRenderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str = Field(default="Studio Render", min_length=1, max_length=160)
    width: int = Field(default=1920, ge=64, le=7680)
    height: int = Field(default=1080, ge=64, le=4320)
    image_data_url: str = Field(alias="imageDataUrl", min_length=20)


class PresenceHeartbeatRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cursor_position: Vector3 | None = Field(default=None, alias="cursorPosition")
    selected_node_ids: list[str] = Field(default_factory=list, alias="selectedNodeIds")


class PresenceParticipantOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(alias="userId")
    display_name: str = Field(alias="displayName")
    color: str
    cursor_position: dict[str, float] | None = Field(default=None, alias="cursorPosition")
    selected_node_ids: list[str] = Field(default_factory=list, alias="selectedNodeIds")
    updated_at: str = Field(alias="updatedAt")


class PublicSharedViewerResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    share: ProjectShareOut
    project_name: str = Field(alias="projectName")
    unit_system: str = Field(alias="unitSystem")
    scene: dict[str, Any]
    views: list[CameraViewOut]
    comments: list[ProjectCommentOut]
