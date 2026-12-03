from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

OperationType = Literal[
    "node.create",
    "node.delete",
    "node.reparent",
    "node.transform",
    "node.visibility",
    "node.rename",
    "node.lock",
    "node.group.create",
    "representation.attach",
    "representation.detach",
    "geometry.delete_points",
    "geometry.hide_points",
    "geometry.reveal_points",
    "geometry.crop",
    "geometry.duplicate",
    "geometry.merge",
    "geometry.split",
    "geometry.recalculate_normals",
    "geometry.remove_noise",
    "geometry.voxel_downsample",
    "geometry.transform_points",
    "geometry.recolor",
    "annotation.create",
    "annotation.delete",
    "scene.metadata",
]

OperationStatus = Literal["pending", "applied", "reverted", "failed"]


class OperationTarget(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scene_id: UUID = Field(alias="sceneId")
    node_id: UUID | None = Field(default=None, alias="nodeId")
    node_ids: list[UUID] = Field(default_factory=list, alias="nodeIds")
    representation_id: UUID | None = Field(default=None, alias="representationId")


class GeometryReference(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    representation_id: UUID | None = Field(default=None, alias="representationId")
    asset_id: UUID | None = Field(default=None, alias="assetId")
    storage_key: str | None = Field(default=None, alias="storageKey")
    element_count: int | None = Field(default=None, alias="elementCount")


class EditOperation(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    version_id: UUID | None = Field(default=None, alias="versionId")
    sequence_number: int = Field(ge=0, alias="sequenceNumber")
    operation_type: OperationType = Field(alias="operationType")
    status: OperationStatus = "pending"
    target: OperationTarget
    payload: dict[str, Any] = Field(default_factory=dict)
    inverse_payload: dict[str, Any] | None = Field(default=None, alias="inversePayload")
    original_geometry_ref: GeometryReference | None = Field(
        default=None, alias="originalGeometryRef"
    )
    result_geometry_ref: GeometryReference | None = Field(
        default=None, alias="resultGeometryRef"
    )
    actor_id: str | None = Field(default=None, alias="actorId")
    created_at: datetime = Field(alias="createdAt")
    applied_at: datetime | None = Field(default=None, alias="appliedAt")


AIOperationType = Literal[
    "select_object",
    "delete_segment",
    "transform_node",
    "crop_region",
    "hide_node",
    "show_node",
    "merge_segments",
    "split_segment",
    "recolor_region",
    "measure_distance",
    "create_annotation",
    "denoise_region",
    "add_object",
    "duplicate_node",
    "rename_node",
    "create_object",
    "instantiate_asset",
    "create_group",
    "transform_object",
    "update_parameters",
    "apply_material",
    "delete_object",
    "duplicate_object",
    "replace_object",
    "group_objects",
    "ungroup_objects",
    "align_objects",
    "create_parametric_wall",
    "create_room",
    "add_wall_opening",
    "create_layout",
    "update_scene_properties",
]

AIProposalStatus = Literal[
    "pending_review",
    "needs_clarification",
    "approved",
    "rejected",
    "failed",
    "invalid",
]


class PreviewRequirement(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    required: bool = True
    preview_kind: str = Field(default="scene_diff", alias="previewKind")
    summary: str = ""


class StructuredAIOperation(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    operation_id: str | None = Field(default=None, alias="operationId")
    operation_type: AIOperationType = Field(alias="operationType")
    target_node_ids: list[UUID] = Field(default_factory=list, alias="targetNodeIds")
    target_names: list[str] = Field(default_factory=list, alias="targetNames")
    parameters: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    validation_result: dict[str, Any] | None = Field(default=None, alias="validationResult")
    validation_requirements: list[str] = Field(
        default_factory=list, alias="validationRequirements"
    )
    preview_requirement: PreviewRequirement = Field(
        default_factory=PreviewRequirement, alias="previewRequirement"
    )


class AIProposalCandidate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_id: UUID = Field(alias="nodeId")
    name: str
    node_type: str = Field(alias="nodeType")
    score: float = 0.0
    reason: str = ""


class AIValidationCheck(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    passed: bool
    message: str


class AIValidationReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    valid: bool
    checks: list[AIValidationCheck] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    scene_version_sequence: int = Field(alias="sceneVersionSequence")


class AIPreviewVariation(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    title: str
    description: str = ""
    style: str | None = None
    asset_choices: list[str] = Field(default_factory=list, alias="assetChoices")
    material_choices: list[str] = Field(default_factory=list, alias="materialChoices")
    dimensions: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    operations: list[StructuredAIOperation] = Field(default_factory=list)
    preview_data: dict[str, Any] | None = Field(default=None, alias="previewData")


class AIPreviewData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    summary: str = ""
    affected_objects: list[dict[str, Any]] = Field(
        default_factory=list, alias="affectedObjects"
    )
    before_state: dict[str, Any] = Field(default_factory=dict, alias="beforeState")
    after_state: dict[str, Any] = Field(default_factory=dict, alias="afterState")
    estimated_changes: dict[str, Any] = Field(
        default_factory=dict, alias="estimatedChanges"
    )
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    variations: list[AIPreviewVariation] = Field(default_factory=list)
    usage_metrics: dict[str, Any] | None = Field(default=None, alias="usageMetrics")


class AIProposal(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    prompt: str
    interpretation: str
    provider_name: str = Field(alias="providerName")
    model_name: str | None = Field(default=None, alias="modelName")
    status: AIProposalStatus
    scene_version_sequence: int = Field(alias="sceneVersionSequence")
    proposed_operations: list[StructuredAIOperation] = Field(
        default_factory=list, alias="proposedOperations"
    )
    candidates: list[AIProposalCandidate] = Field(default_factory=list)
    validation_report: AIValidationReport | None = Field(
        default=None, alias="validationReport"
    )
    preview_data: AIPreviewData | None = Field(default=None, alias="previewData")
    resulting_operation_ids: list[UUID] = Field(
        default_factory=list, alias="resultingOperationIds"
    )
    error_message: str | None = Field(default=None, alias="errorMessage")
    created_at: datetime = Field(alias="createdAt")
    decided_at: datetime | None = Field(default=None, alias="decidedAt")


class AIConversationMessage(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    role: Literal["user", "assistant"]
    content: str
    proposal_id: UUID | None = Field(default=None, alias="proposalId")
    selected_node_ids: list[UUID] = Field(
        default_factory=list, alias="selectedNodeIds"
    )
    created_at: datetime = Field(alias="createdAt")
