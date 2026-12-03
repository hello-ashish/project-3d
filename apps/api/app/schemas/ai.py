from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_operation_schema import (
    AIConversationMessage,
    AIProposal,
)

from app.schemas.scene import SceneGraphResponse


class AIStatusResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    enabled: bool
    provider: str
    model: str | None = None
    external_llm_configured: bool = Field(alias="externalLlmConfigured")
    reason: str | None = None


class AIProposeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    prompt: str = Field(min_length=1, max_length=2000)
    selected_node_ids: list[UUID] = Field(default_factory=list, alias="selectedNodeIds")
    selected_point_indices: list[int] = Field(
        default_factory=list, alias="selectedPointIndices"
    )
    clarify_node_ids: list[UUID] = Field(default_factory=list, alias="clarifyNodeIds")
    context_scope: str = Field(default="auto", alias="contextScope")
    auto_approve: bool = Field(default=False, alias="autoApprove")


class AIApproveProposalRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    operation_indices: list[int] | None = Field(default=None, alias="operationIndices")
    variation_index: int | None = Field(default=None, alias="variationIndex")


class AIHistoryResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    messages: list[AIConversationMessage]
    proposals: list[AIProposal]


class AIProposalActionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    proposal: AIProposal
    message: AIConversationMessage
    scene_graph: SceneGraphResponse | None = Field(default=None, alias="sceneGraph")
    selected_node_ids: list[UUID] = Field(default_factory=list, alias="selectedNodeIds")
    measurement_result: dict[str, Any] | None = Field(
        default=None, alias="measurementResult"
    )
