from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
import numpy as np
from fastapi import APIRouter, Body, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy import asc, delete, desc, func, select
from sqlalchemy.orm import Session
from stark_operation_schema import (
    AIConversationMessage,
    AIPreviewVariation,
    AIProposal,
    AIProposalCandidate,
    AIPreviewData,
    AIValidationReport,
    OperationTarget,
    StructuredAIOperation,
)
from stark_shared_types import Transform3D, Vector3

from app.api.deps import AuthenticatedContext, get_current_auth, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _get_active_scene,
    _load_node_ply_bytes,
    _persist_new_glb_representation,
    _record_operation,
    _snapshot_node,
    create_annotation_node,
    delete_scene_node,
    execute_geometry_edit,
    update_scene_node,
    _build_scene_graph_response,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import (
    AIConversationMessageModel,
    AIProposalModel,
    AssetModel,
    EditOperationModel,
    RepresentationModel,
    SceneNodeModel,
)
from app.db.session import get_db
from app.schemas.ai import (
    AIApproveProposalRequest,
    AIHistoryResponse,
    AIProposalActionResponse,
    AIProposeRequest,
    AIStatusResponse,
)
from app.schemas.scene import (
    CreateAnnotationRequest,
    GeometryEditRequest,
    SceneGraphResponse,
    UpdateSceneNodeRequest,
)
from app.services.ai_context import (
    _node_world_bounds_and_measurements,
    build_compact_scene_context,
)
from app.services.ai_executor import execute_phase7_ai_operation
from app.services.ai_providers import (
    DeterministicSceneInterpreter,
    normalize_ai_operations,
    resolve_ai_runtime,
    try_resolve_contextual_continuation,
)
from app.services.ai_validator import validate_and_preview_ai_operations
from app.services.geometry_ops import _load_pcd
from app.services.procedural_3d import (
    build_procedural_design_glb,
    recolor_glb_bytes,
    resolve_proportional_spec_and_placement,
)
from app.services.storage import get_storage_adapter

router = APIRouter(prefix="/projects/{project_id}/ai", tags=["ai"])


def _to_proposal_schema(m: AIProposalModel) -> AIProposal:
    return AIProposal(
        id=m.id,
        projectId=m.project_id,
        sceneId=m.scene_id,
        prompt=m.prompt,
        interpretation=m.interpretation,
        providerName=m.provider_name,
        modelName=m.model_name,
        status=m.status,  # type: ignore[arg-type]
        sceneVersionSequence=m.scene_version_sequence,
        proposedOperations=[
            StructuredAIOperation.model_validate(op)
            for op in (m.proposed_operations or [])
        ],
        candidates=[
            AIProposalCandidate.model_validate(c) for c in (m.candidates or [])
        ],
        validationReport=(
            AIValidationReport.model_validate(m.validation_report)
            if m.validation_report
            else None
        ),
        previewData=(
            AIPreviewData.model_validate(m.preview_data) if m.preview_data else None
        ),
        resultingOperationIds=[UUID(x) for x in (m.resulting_operation_ids or [])],
        errorMessage=m.error_message,
        createdAt=m.created_at,
        decidedAt=m.decided_at,
    )


def _to_message_schema(m: AIConversationMessageModel) -> AIConversationMessage:
    return AIConversationMessage(
        id=m.id,
        projectId=m.project_id,
        sceneId=m.scene_id,
        role=m.role,  # type: ignore[arg-type]
        content=m.content,
        proposalId=m.proposal_id,
        selectedNodeIds=[UUID(x) for x in (m.selected_node_ids or [])],
        createdAt=m.created_at,
    )


@router.get(
    "/status",
    response_model=AIStatusResponse,
    summary="Inspect configured AI provider status and availability",
)
def get_ai_status(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AIStatusResponse:
    _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    settings = get_settings()
    try:
        info, _ = resolve_ai_runtime(settings)
        return AIStatusResponse.model_validate(info)
    except AppError as exc:
        return AIStatusResponse(
            enabled=False,
            provider=settings.AI_PROVIDER,
            model=settings.AI_MODEL or None,
            externalLlmConfigured=False,
            reason=exc.message,
        )


@router.get(
    "/history",
    response_model=AIHistoryResponse,
    summary="Fetch AI conversation history and persisted proposals for active scene",
)
def get_ai_history(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AIHistoryResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    scene = _get_active_scene(db, project)

    msgs = list(
        db.scalars(
            select(AIConversationMessageModel)
            .where(AIConversationMessageModel.scene_id == scene.id)
            .order_by(asc(AIConversationMessageModel.created_at))
        ).all()
    )
    proposals = list(
        db.scalars(
            select(AIProposalModel)
            .where(AIProposalModel.scene_id == scene.id)
            .order_by(asc(AIProposalModel.created_at))
        ).all()
    )
    return AIHistoryResponse(
        messages=[_to_message_schema(m) for m in msgs],
        proposals=[_to_proposal_schema(p) for p in proposals],
    )


@router.post(
    "/propose",
    response_model=AIProposalActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Interpret a natural-language prompt and propose validated structured 3D operations",
)
def propose_ai_operations(
    project_id: UUID,
    payload: AIProposeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AIProposalActionResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    settings = get_settings()
    runtime_info, adapter = resolve_ai_runtime(settings)
    if not runtime_info.get("enabled") or adapter is None:
        raise AppError(
            runtime_info.get("reason") or "AI assistant is disabled.",
            code="AI_DISABLED",
            status_code=503,
        )

    t_start = time.monotonic()
    scene = _get_active_scene(db, project)
    scene_context = build_compact_scene_context(
        db,
        project,
        scene,
        selected_node_ids=payload.selected_node_ids,
        selected_point_indices=payload.selected_point_indices,
        user_id=auth.user.id,
        context_scope=payload.context_scope,
    )

    recent_msgs = list(
        db.scalars(
            select(AIConversationMessageModel)
            .where(AIConversationMessageModel.scene_id == scene.id)
            .order_by(desc(AIConversationMessageModel.created_at))
            .limit(12)
        ).all()
    )
    recent_proposals = list(
        db.scalars(
            select(AIProposalModel)
            .where(AIProposalModel.scene_id == scene.id)
            .order_by(desc(AIProposalModel.created_at))
            .limit(8)
        ).all()
    )
    prop_by_id = {p.id: p for p in recent_proposals}

    convo_window: list[dict[str, Any]] = []
    for m in reversed(recent_msgs):
        txt = m.content[:320]
        if m.role == "assistant" and m.proposal_id and m.proposal_id in prop_by_id:
            pr = prop_by_id[m.proposal_id]
            ops_brief = [
                f"{o.get('operationType')}({', '.join(o.get('targetNames') or [])})"
                for o in (pr.proposed_operations or [])[:4]
            ]
            if ops_brief and pr.status in ("approved", "pending_review"):
                txt = f"{txt} [status={pr.status}; ops={'; '.join(ops_brief)}]"
        convo_window.append({"role": m.role, "content": txt})
    scene_context["recentConversation"] = convo_window

    active_node_ids = {str(n.get("id")) for n in (scene_context.get("nodes") or []) if n.get("id")}
    executed_actions: list[dict[str, Any]] = []
    modified_ids: list[str] = []
    for p in reversed(recent_proposals):
        if p.status in ("approved", "pending_review") and p.proposed_operations:
            ops_compact = []
            for o in p.proposed_operations:
                tids = [str(tid) for tid in (o.get("targetNodeIds") or []) if str(tid) in active_node_ids]
                for tid in tids:
                    if tid not in modified_ids:
                        modified_ids.append(tid)
                ops_compact.append(
                    {
                        "operationType": o.get("operationType"),
                        "targetNodeIds": tids,
                        "targetNames": o.get("targetNames") or [],
                        "parameters": o.get("parameters") or {},
                    }
                )
            executed_actions.append(
                {
                    "prompt": p.prompt,
                    "status": p.status,
                    "operations": ops_compact,
                }
            )
    scene_context["recentExecutedActions"] = executed_actions[-6:]
    scene_context["lastAction"] = executed_actions[-1] if executed_actions else None
    scene_context["lastModifiedNodeIds"] = modified_ids[-8:]

    user_msg = AIConversationMessageModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        role="user",
        content=payload.prompt.strip(),
        selected_node_ids=[str(x) for x in payload.selected_node_ids],
    )
    db.add(user_msg)
    db.flush()

    clarify_str = [str(x) for x in payload.clarify_node_ids]
    try:
        result = adapter.interpret(
            prompt=payload.prompt.strip(),
            scene_context=scene_context,
            clarify_node_ids=clarify_str,
        )
    except Exception as exc:
        err_str = str(exc)
        is_rate_limit = (
            isinstance(exc, httpx.TimeoutException)
            or "429" in err_str
            or "rate" in err_str.lower()
            or "timeout" in err_str.lower()
            or "timed out" in err_str.lower()
        )
        if settings.AI_PROVIDER == "auto" or is_rate_limit:
            result = DeterministicSceneInterpreter().interpret(
                prompt=payload.prompt.strip(),
                scene_context=scene_context,
                clarify_node_ids=clarify_str,
            )
            if is_rate_limit:
                result.provider_name = f"{runtime_info.get('provider')}_fallback"
        else:
            raise AppError(
                f"AI provider '{runtime_info.get('provider')}' request failed: {exc}",
                code="AI_PROVIDER_ERROR",
                status_code=502,
            ) from exc

    if result.status == "needs_clarification" or not result.operations:
        ctx_fallback = try_resolve_contextual_continuation(
            prompt=payload.prompt.strip(),
            scene_context=scene_context,
            provider_name=f"{result.provider_name}_context",
            model_name=result.model_name,
        )
        if ctx_fallback is not None:
            result = ctx_fallback

    now = datetime.now(timezone.utc)

    if result.status == "needs_clarification" or not result.operations:
        cands = [
            AIProposalCandidate.model_validate(c).model_dump(mode="json", by_alias=True)
            for c in (result.candidates or [])
        ]
        proposal = AIProposalModel(
            project_id=project.id,
            scene_id=scene.id,
            user_id=auth.user.id,
            prompt=payload.prompt.strip(),
            interpretation=result.interpretation,
            provider_name=result.provider_name,
            model_name=result.model_name,
            status="needs_clarification",
            scene_version_sequence=int(scene_context["sceneVersionSequence"]),
            proposed_operations=[],
            candidates=cands,
            created_at=now,
        )
        db.add(proposal)
        db.flush()

        assistant_msg = AIConversationMessageModel(
            project_id=project.id,
            scene_id=scene.id,
            user_id=auth.user.id,
            role="assistant",
            content=result.interpretation,
            proposal_id=proposal.id,
            created_at=now,
        )
        db.add(assistant_msg)
        db.commit()
        db.refresh(proposal)
        db.refresh(assistant_msg)
        return AIProposalActionResponse(
            proposal=_to_proposal_schema(proposal),
            message=_to_message_schema(assistant_msg),
        )

    # Normalize & strictly validate proposed operations against Pydantic schema
    has_explicit_dims = bool(
        re.search(
            r"\b\d+(?:\.\d+)?\s*(?:x\s*\d+(?:\.\d+)?|m|cm|ft|meter|meters|wide|tall|high|deep)\b",
            payload.prompt.lower(),
        )
    )
    prompt_lower = payload.prompt.lower()
    wants_floor_story = any(w in prompt_lower for w in ("floor", "story", "storey", "penthouse"))
    try:
        normalized_ops = normalize_ai_operations(result.operations, scene_context)
        for op in normalized_ops:
            if op.get("operationType") == "add_object":
                p = op.setdefault("parameters", {})
                p["explicitDimensions"] = has_explicit_dims
                if wants_floor_story and p.get("kind") in ("slab", "box", "level"):
                    p["kind"] = "floor"
                    p["placement"] = "roof"
        structured_ops = [
            StructuredAIOperation.model_validate(op) for op in normalized_ops
        ]
    except Exception as exc:
        raise AppError(
            f"AI returned malformed operation schema: {exc}",
            code="INVALID_AI_OPERATION_SCHEMA",
            status_code=422,
        ) from exc

    report, preview = validate_and_preview_ai_operations(
        db,
        project,
        scene,
        membership,
        structured_ops,
        expected_scene_version=int(scene_context["sceneVersionSequence"]),
        scale_status=str(scene_context.get("scaleStatus", "arbitrary")),
    )

    validated_variations: list[AIPreviewVariation] = []
    for raw_v in (getattr(result, "variations", None) or [])[:4]:
        try:
            v_norm = normalize_ai_operations(list(raw_v.get("operations") or []), scene_context)
            v_ops = [StructuredAIOperation.model_validate(o) for o in v_norm]
            v_rep, v_prev = validate_and_preview_ai_operations(
                db,
                project,
                scene,
                membership,
                v_ops,
                expected_scene_version=int(scene_context["sceneVersionSequence"]),
                scale_status=str(scene_context.get("scaleStatus", "arbitrary")),
            )
            if v_rep.valid:
                validated_variations.append(
                    AIPreviewVariation(
                        id=str(raw_v.get("id") or f"var_{len(validated_variations) + 1}"),
                        title=str(raw_v.get("title") or "Design Variation"),
                        description=str(raw_v.get("description") or ""),
                        style=raw_v.get("style"),
                        assetChoices=[str(x) for x in (raw_v.get("assetChoices") or [])],
                        materialChoices=[str(x) for x in (raw_v.get("materialChoices") or [])],
                        dimensions=dict(raw_v.get("dimensions") or {}),
                        assumptions=[str(x) for x in (raw_v.get("assumptions") or [])],
                        operations=v_ops,
                        previewData=v_prev.model_dump(mode="json", by_alias=True),
                    )
                )
        except Exception:
            continue
    if validated_variations:
        preview.variations = validated_variations

    elapsed_ms = round((time.monotonic() - t_start) * 1000.0, 1)
    usage_base = dict(getattr(result, "usage_metrics", None) or {})
    usage_base.setdefault("provider", result.provider_name)
    usage_base["latencyMs"] = elapsed_ms
    preview.usage_metrics = usage_base

    prop_status = "pending_review" if report.valid else "invalid"
    proposal = AIProposalModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        prompt=payload.prompt.strip(),
        interpretation=result.interpretation,
        provider_name=result.provider_name,
        model_name=result.model_name,
        status=prop_status,
        scene_version_sequence=int(scene_context["sceneVersionSequence"]),
        proposed_operations=[
            op.model_dump(mode="json", by_alias=True) for op in structured_ops
        ],
        candidates=[],
        validation_report=report.model_dump(mode="json", by_alias=True),
        preview_data=preview.model_dump(mode="json", by_alias=True),
        error_message="; ".join(report.errors) if report.errors else None,
        created_at=now,
    )
    db.add(proposal)
    db.flush()

    if payload.auto_approve and prop_status == "pending_review":
        db.commit()
        db.refresh(proposal)
        return approve_ai_proposal(
            project_id=project.id,
            proposal_id=proposal.id,
            payload=None,
            auth=auth,
            db=db,
        )

    msg_text = (
        f"Proposed: {preview.summary}. Review preview and click Approve to apply, or Reject to cancel."
        if report.valid
        else f"Proposal blocked by validation: {'; '.join(report.errors)}"
    )
    assistant_msg = AIConversationMessageModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        role="assistant",
        content=msg_text,
        proposal_id=proposal.id,
        created_at=now,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(proposal)
    db.refresh(assistant_msg)

    return AIProposalActionResponse(
        proposal=_to_proposal_schema(proposal),
        message=_to_message_schema(assistant_msg),
    )


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=AIProposalActionResponse,
    summary="Re-validate and execute an approved AI operation proposal through the editor history",
)
def approve_ai_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: AIApproveProposalRequest | None = Body(default=None),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AIProposalActionResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    scene = _get_active_scene(db, project)
    proposal = db.scalar(
        select(AIProposalModel).where(
            AIProposalModel.id == proposal_id,
            AIProposalModel.scene_id == scene.id,
        )
    )
    if proposal is None:
        raise AppError("AI proposal not found.", code="AI_PROPOSAL_NOT_FOUND", status_code=404)
    if proposal.status != "pending_review":
        raise AppError(
            f"Proposal is '{proposal.status}' and cannot be approved.",
            code="INVALID_PROPOSAL_STATE",
            status_code=409,
        )

    if (
        isinstance(payload, AIApproveProposalRequest)
        and payload.variation_index is not None
    ):
        variations = list((proposal.preview_data or {}).get("variations") or [])
        if payload.variation_index < 0 or payload.variation_index >= len(variations):
            raise AppError("Requested design variation index is invalid.", code="INVALID_VARIATION_INDEX", status_code=400)
        selected_var = variations[payload.variation_index]
        all_ops = [
            StructuredAIOperation.model_validate(op)
            for op in (selected_var.get("operations") or [])
        ]
        proposal.proposed_operations = [
            op.model_dump(mode="json", by_alias=True) for op in all_ops
        ]
    else:
        all_ops = [
            StructuredAIOperation.model_validate(op)
            for op in (proposal.proposed_operations or [])
        ]
    if isinstance(payload, AIApproveProposalRequest) and payload.operation_indices is not None:
        idx_set = set(payload.operation_indices)
        structured_ops = [op for idx, op in enumerate(all_ops) if idx in idx_set]
        if not structured_ops:
            raise AppError("No operations were selected to apply.", code="NO_OPERATIONS_SELECTED", status_code=400)
    else:
        structured_ops = all_ops

    report, _ = validate_and_preview_ai_operations(
        db,
        project,
        scene,
        membership,
        structured_ops,
        expected_scene_version=proposal.scene_version_sequence,
    )
    if not report.valid:
        proposal.status = "invalid"
        proposal.validation_report = report.model_dump(mode="json", by_alias=True)
        proposal.error_message = "; ".join(report.errors)
        proposal.decided_at = datetime.now(timezone.utc)
        db.add(proposal)
        db.commit()
        raise AppError(
            f"Proposal validation failed before execution: {'; '.join(report.errors)}",
            code="PROPOSAL_STALE_OR_INVALID",
            status_code=409,
        )

    pre_max_seq = (
        db.scalar(
            select(func.max(EditOperationModel.sequence_number)).where(
                EditOperationModel.scene_id == scene.id
            )
        )
        or 0
    )

    selected_node_ids: list[UUID] = []
    measurement_result: dict[str, Any] | None = None
    latest_scene_graph: SceneGraphResponse | None = None

    p7_created_nodes: list[SceneNodeModel] = []
    p7_deleted_snaps: list[dict[str, Any]] = []
    p7_patch_fwd: list[dict[str, Any]] = []
    p7_patch_inv: list[dict[str, Any]] = []

    try:
        for ai_op in structured_ops:
            if execute_phase7_ai_operation(
                db=db,
                project=project,
                scene=scene,
                user_id=auth.user.id,
                ai_op=ai_op,
                created_nodes_acc=p7_created_nodes,
                deleted_snaps_acc=p7_deleted_snaps,
                patch_fwd_acc=p7_patch_fwd,
                patch_inv_acc=p7_patch_inv,
                selected_node_ids=selected_node_ids,
            ):
                continue
            op_type = ai_op.operation_type
            params = ai_op.parameters or {}
            targets = ai_op.target_node_ids

            if op_type == "select_object":
                selected_node_ids.extend(targets)
                _record_operation(
                    db=db,
                    project=project,
                    scene=scene,
                    user_id=auth.user.id,
                    op_type="scene.metadata",
                    target=OperationTarget(
                        sceneId=scene.id,
                        nodeId=targets[0],
                        nodeIds=targets,
                        representationId=None,
                    ),
                    payload={
                        "aiProposalId": str(proposal.id),
                        "aiAction": "select_object",
                        "selectedNodeIds": [str(t) for t in targets],
                    },
                    inverse_payload=None,
                )
                db.commit()

            elif op_type in ("hide_node", "show_node"):
                vis = op_type == "show_node"
                for tid in targets:
                    latest_scene_graph = update_scene_node(
                        project_id=project.id,
                        node_id=tid,
                        payload=UpdateSceneNodeRequest(visible=vis),
                        auth=auth,
                        db=db,
                    )

            elif op_type == "transform_node":
                xf = Transform3D.model_validate(params["transform"])
                for tid in targets:
                    latest_scene_graph = update_scene_node(
                        project_id=project.id,
                        node_id=tid,
                        payload=UpdateSceneNodeRequest(transform=xf),
                        auth=auth,
                        db=db,
                    )

            elif op_type == "delete_segment":
                indices = [int(i) for i in (params.get("indices") or [])]
                min_b = params.get("minBound")
                max_b = params.get("maxBound")
                if indices or (min_b and max_b):
                    latest_scene_graph = execute_geometry_edit(
                        project_id=project.id,
                        payload=GeometryEditRequest(
                            operation="delete_points",
                            nodeId=targets[0],
                            indices=indices,
                            minBound=min_b,
                            maxBound=max_b,
                        ),
                        auth=auth,
                        db=db,
                    )
                else:
                    latest_scene_graph = delete_scene_node(
                        project_id=project.id,
                        node_id=targets[0],
                        auth=auth,
                        db=db,
                    )

            elif op_type == "crop_region":
                latest_scene_graph = execute_geometry_edit(
                    project_id=project.id,
                    payload=GeometryEditRequest(
                        operation="crop",
                        nodeId=targets[0],
                        indices=[int(i) for i in (params.get("indices") or [])],
                        minBound=params.get("minBound"),
                        maxBound=params.get("maxBound"),
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "denoise_region":
                latest_scene_graph = execute_geometry_edit(
                    project_id=project.id,
                    payload=GeometryEditRequest(
                        operation="remove_noise",
                        nodeId=targets[0],
                        nbNeighbors=int(params.get("nbNeighbors", 16)),
                        stdRatio=float(params.get("stdRatio", 2.0)),
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "recolor_region":
                target_node = db.scalar(
                    select(SceneNodeModel).where(
                        SceneNodeModel.id == targets[0],
                        SceneNodeModel.scene_id == scene.id,
                    )
                )
                if target_node is None or not target_node.representation_id:
                    raise AppError("Target node geometry not found.", code="NO_REPRESENTATION", status_code=404)
                rep_row = db.execute(
                    select(RepresentationModel, AssetModel)
                    .join(AssetModel, AssetModel.id == RepresentationModel.asset_id)
                    .where(
                        RepresentationModel.id == target_node.representation_id,
                        RepresentationModel.project_id == project.id,
                    )
                ).first()
                if rep_row is None:
                    raise AppError("Node representation not found.", code="REPRESENTATION_NOT_FOUND", status_code=404)
                src_rep, src_asset = rep_row
                rgb = [float(c) for c in params.get("colorRgb", params.get("color", [0.22, 0.74, 0.97]))]

                if src_rep.format.lower() == "glb":
                    old_rep_id = str(src_rep.id)
                    raw_glb = get_storage_adapter().get_bytes(src_asset.storage_key)
                    new_glb = recolor_glb_bytes(raw_glb, rgb)
                    _, new_rep = _persist_new_glb_representation(
                        db=db,
                        project=project,
                        scene=scene,
                        source_rep=src_rep,
                        glb_bytes=new_glb,
                        bounds=target_node.bounds or src_rep.bounds,
                        triangle_count=int(src_rep.element_count or 12),
                        label=f"{target_node.name}_recolored",
                        op_tag="ai_recolor_glb",
                    )
                    target_node.representation_id = new_rep.id
                    new_rep.node_id = target_node.id
                    meta = dict(target_node.metadata_json or {})
                    if isinstance(meta.get("proceduralSpec"), dict):
                        meta["proceduralSpec"] = {**meta["proceduralSpec"], "colorRgb": rgb}
                    target_node.metadata_json = meta
                    target_node.updated_at = datetime.now(timezone.utc)
                    db.add(target_node)
                    db.add(new_rep)
                    _record_operation(
                        db=db,
                        project=project,
                        scene=scene,
                        user_id=auth.user.id,
                        op_type="geometry.recolor",
                        target=OperationTarget(
                            sceneId=scene.id,
                            nodeId=target_node.id,
                            representationId=new_rep.id,
                        ),
                        payload={"representationId": str(new_rep.id), "colorRgb": rgb},
                        inverse_payload={"representationId": old_rep_id},
                    )
                    db.commit()
                    latest_scene_graph = _build_scene_graph_response(db, project, scene)
                else:
                    latest_scene_graph = execute_geometry_edit(
                        project_id=project.id,
                        payload=GeometryEditRequest(
                            operation="recolor",
                            nodeId=targets[0],
                            indices=[int(i) for i in (params.get("indices") or [])],
                            minBound=params.get("minBound"),
                            maxBound=params.get("maxBound"),
                            colorRgb=rgb,
                        ),
                        auth=auth,
                        db=db,
                    )

            elif op_type == "merge_segments":
                latest_scene_graph = execute_geometry_edit(
                    project_id=project.id,
                    payload=GeometryEditRequest(
                        operation="merge",
                        nodeIds=targets,
                        newName=params.get("newName"),
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "split_segment":
                indices = [int(i) for i in (params.get("indices") or [])]
                if not indices:
                    node_obj = db.scalar(
                        select(SceneNodeModel).where(SceneNodeModel.id == targets[0])
                    )
                    if node_obj is None:
                        raise AppError("Target split node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
                    _, _, raw_ply = _load_node_ply_bytes(db, project.id, node_obj)
                    pcd = _load_pcd(raw_ply)
                    pts = np.asarray(pcd.points)
                    axis_idx = 0
                    med = float(np.median(pts[:, axis_idx]))
                    indices = np.flatnonzero(pts[:, axis_idx] >= med).tolist()
                    if len(indices) >= len(pts):
                        indices = list(range(len(pts) // 2))
                latest_scene_graph = execute_geometry_edit(
                    project_id=project.id,
                    payload=GeometryEditRequest(
                        operation="split",
                        nodeId=targets[0],
                        indices=indices,
                        newName=params.get("newName"),
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "create_annotation":
                pos_dict = params.get("position") or {"x": 0.0, "y": 0.0, "z": 0.0}
                latest_scene_graph = create_annotation_node(
                    project_id=project.id,
                    payload=CreateAnnotationRequest(
                        label=str(params.get("label", "AI Note")),
                        note=params.get("note"),
                        position=Vector3.model_validate(pos_dict),
                        parentId=targets[0] if targets else None,
                        scaleStatus=params.get("scaleStatus", "arbitrary"),
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "measure_distance":
                node_a = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == targets[0]))
                node_b = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == targets[1]))
                if node_a is None or node_b is None:
                    raise AppError("Measurement target nodes not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
                ma = _node_world_bounds_and_measurements(node_a, project.unit_system)
                mb = _node_world_bounds_and_measurements(node_b, project.unit_system)
                ca, cb = ma["center"], mb["center"]
                dist = math.sqrt(sum((ca[i] - cb[i]) ** 2 for i in range(3)))
                mid = {"x": round((ca[0] + cb[0]) * 0.5, 4), "y": round((ca[1] + cb[1]) * 0.5, 4), "z": round((ca[2] + cb[2]) * 0.5, 4)}
                measurement_result = {
                    "fromNodeId": str(node_a.id),
                    "fromName": node_a.name,
                    "toNodeId": str(node_b.id),
                    "toName": node_b.name,
                    "distance": round(dist, 4),
                    "unitSystem": project.unit_system,
                    "fromCenter": ca,
                    "toCenter": cb,
                }
                latest_scene_graph = create_annotation_node(
                    project_id=project.id,
                    payload=CreateAnnotationRequest(
                        label=f"Dist: {dist:.3f} {project.unit_system}",
                        note=f"Between {node_a.name} and {node_b.name}",
                        position=Vector3.model_validate(mid),
                        scaleStatus="arbitrary",
                    ),
                    auth=auth,
                    db=db,
                )

            elif op_type == "add_object":
                kind = str(params.get("kind") or "box").lower()
                el_name = str(params.get("name") or kind.replace("_", " ").title())
                anchor_node: SceneNodeModel | None = None
                anchor_world_bounds: dict[str, Any] | None = None
                anchor_pts: np.ndarray | None = None
                building_scale_kinds = {"floor", "story", "roof", "pergola", "terrace", "room", "extension", "balcony", "railing", "window", "door", "double_door", "garage_door", "stairs", "canopy", "pool"}
                if targets:
                    cand_anchor = db.scalar(
                        select(SceneNodeModel).where(
                            SceneNodeModel.id == targets[0],
                            SceneNodeModel.scene_id == scene.id,
                        )
                    )
                    # If user has a previously added small design sub-element selected, anchor structural additions to the main building instead
                    if cand_anchor is not None:
                        is_ai_sub = "ai_design" in ((cand_anchor.metadata_json or {}).get("semanticLabels") or [])
                        if not (is_ai_sub and kind in building_scale_kinds):
                            anchor_node = cand_anchor
                if anchor_node is None:
                    cand_nodes = [
                        n
                        for n in db.scalars(
                            select(SceneNodeModel).where(
                                SceneNodeModel.scene_id == scene.id,
                                SceneNodeModel.visible.is_(True),
                                SceneNodeModel.node_type.in_(("point_cloud", "mesh")),
                                SceneNodeModel.bounds.is_not(None),
                            )
                        ).all()
                        if "ai_design" not in ((n.metadata_json or {}).get("semanticLabels") or [])
                    ]
                    # Prefer primary reconstructed building cloud/mesh with largest bounding volume
                    def _anchor_score(n: SceneNodeModel) -> tuple[int, float]:
                        is_pc = 1 if n.node_type == "point_cloud" else 0
                        wb = _node_world_bounds_and_measurements(n, project.unit_system).get("worldBounds")
                        dims = (wb or {}).get("min") and (wb or {}).get("max")
                        vol = 0.0
                        if dims:
                            vol = max(0.01, (wb["max"]["x"] - wb["min"]["x"]) * (wb["max"]["y"] - wb["min"]["y"]) * (wb["max"]["z"] - wb["min"]["z"]))
                        return (1, is_pc * 1000.0 + vol)
                    if cand_nodes:
                        anchor_node = max(cand_nodes, key=_anchor_score)
                if anchor_node is not None and anchor_node.bounds:
                    anchor_world_bounds = _node_world_bounds_and_measurements(anchor_node, project.unit_system).get("worldBounds")
                    if anchor_node.node_type == "point_cloud" and anchor_node.representation_id:
                        try:
                            _, _, raw_ply = _load_node_ply_bytes(db, project.id, anchor_node)
                            pcd = _load_pcd(raw_ply)
                            anchor_pts = np.asarray(pcd.points, dtype=np.float64)
                            if len(anchor_pts) > 25000:
                                anchor_pts = anchor_pts[:: max(1, len(anchor_pts) // 25000)]
                        except Exception:
                            anchor_pts = None

                resolved_spec, pos_dict, yaw_deg = resolve_proportional_spec_and_placement(
                    kind=kind,
                    spec=params,
                    target_world_bounds=anchor_world_bounds,
                    target_points=anchor_pts,
                    respect_explicit_dimensions=bool(params.get("explicitDimensions")),
                )
                glb_bytes, local_bounds, tri_count = build_procedural_design_glb(resolved_spec)
                _, new_rep = _persist_new_glb_representation(
                    db=db,
                    project=project,
                    scene=scene,
                    source_rep=None,
                    glb_bytes=glb_bytes,
                    bounds=local_bounds,
                    triangle_count=tri_count,
                    label=el_name.lower().replace(" ", "_"),
                    op_tag=f"ai_add_{kind}",
                )
                half_rad = math.radians(yaw_deg) * 0.5
                node_xf = {
                    "translation": pos_dict,
                    "rotation": {"x": 0.0, "y": round(math.sin(half_rad), 6), "z": 0.0, "w": round(math.cos(half_rad), 6)},
                    "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
                }
                new_node = SceneNodeModel(
                    scene_id=scene.id,
                    parent_id=None,
                    name=el_name,
                    node_type="mesh",
                    transform=node_xf,
                    visible=True,
                    locked=False,
                    representation_id=new_rep.id,
                    bounds=local_bounds,
                    sort_order=40,
                    metadata_json={
                        "classification": kind,
                        "semanticLabels": [kind, "architectural", "ai_design"],
                        "proceduralSpec": resolved_spec,
                        "attachedToNodeId": str(anchor_node.id) if anchor_node else None,
                    },
                )
                db.add(new_node)
                db.flush()
                new_rep.node_id = new_node.id
                db.add(new_rep)

                snap = _snapshot_node(new_node)
                _record_operation(
                    db=db,
                    project=project,
                    scene=scene,
                    user_id=auth.user.id,
                    op_type="node.create",
                    target=OperationTarget(sceneId=scene.id, nodeId=new_node.id, representationId=new_rep.id),
                    payload={"createdNodeSnapshot": snap},
                    inverse_payload={"deleteCreatedNodeId": str(new_node.id)},
                )
                db.commit()
                selected_node_ids.append(new_node.id)
                latest_scene_graph = _build_scene_graph_response(db, project, scene)

            elif op_type == "duplicate_node":
                src = db.scalar(
                    select(SceneNodeModel).where(
                        SceneNodeModel.id == targets[0],
                        SceneNodeModel.scene_id == scene.id,
                    )
                )
                if src is None:
                    raise AppError("Source node for duplication not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
                off = params.get("offset") or {"x": 1.4, "y": 0.0, "z": 0.0}
                src_xf = dict(src.transform or {})
                src_t = dict(src_xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
                new_xf = {
                    "translation": {
                        "x": round(float(src_t.get("x", 0.0)) + float(off.get("x", 0.0)), 4),
                        "y": round(float(src_t.get("y", 0.0)) + float(off.get("y", 0.0)), 4),
                        "z": round(float(src_t.get("z", 0.0)) + float(off.get("z", 0.0)), 4),
                    },
                    "rotation": src_xf.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                    "scale": src_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0},
                }
                dup_node = SceneNodeModel(
                    scene_id=scene.id,
                    parent_id=src.parent_id,
                    name=str(params.get("newName") or f"{src.name} (Copy)"),
                    node_type=src.node_type,
                    transform=new_xf,
                    visible=True,
                    locked=False,
                    representation_id=src.representation_id,
                    bounds=src.bounds,
                    sort_order=src.sort_order + 1,
                    metadata_json={**(src.metadata_json or {}), "duplicatedFromNodeId": str(src.id)},
                )
                db.add(dup_node)
                db.flush()
                snap = _snapshot_node(dup_node)
                _record_operation(
                    db=db,
                    project=project,
                    scene=scene,
                    user_id=auth.user.id,
                    op_type="node.create",
                    target=OperationTarget(sceneId=scene.id, nodeId=dup_node.id, representationId=dup_node.representation_id),
                    payload={"createdNodeSnapshot": snap},
                    inverse_payload={"deleteCreatedNodeId": str(dup_node.id)},
                )
                db.commit()
                selected_node_ids.append(dup_node.id)
                latest_scene_graph = _build_scene_graph_response(db, project, scene)

            elif op_type == "rename_node":
                latest_scene_graph = update_scene_node(
                    project_id=project.id,
                    node_id=targets[0],
                    payload=UpdateSceneNodeRequest(name=str(params.get("newName") or "").strip()),
                    auth=auth,
                    db=db,
                )

        if p7_created_nodes or p7_deleted_snaps or p7_patch_fwd:
            fwd_composite: dict[str, Any] = {}
            inv_composite: dict[str, Any] = {}
            if p7_created_nodes:
                fwd_composite["restoreNodeSnapshots"] = [_snapshot_node(n) for n in p7_created_nodes]
                inv_composite["deleteNodeIds"] = [str(n.id) for n in reversed(p7_created_nodes)]
            if p7_deleted_snaps:
                fwd_composite["deleteNodeIds"] = [s["id"] for s in p7_deleted_snaps]
                inv_composite["restoreNodeSnapshots"] = p7_deleted_snaps
            if p7_patch_fwd:
                fwd_composite["multiNodePatch"] = p7_patch_fwd
                inv_composite["multiNodePatch"] = p7_patch_inv
            _record_operation(
                db=db,
                project=project,
                scene=scene,
                user_id=auth.user.id,
                op_type="node.create" if p7_created_nodes else ("node.delete" if p7_deleted_snaps else "node.transform"),
                target=OperationTarget(
                    sceneId=scene.id,
                    nodeId=p7_created_nodes[0].id if p7_created_nodes else None,
                    representationId=None,
                ),
                payload=fwd_composite,
                inverse_payload=inv_composite,
            )
            p7_created_nodes.clear()
            p7_deleted_snaps.clear()
            p7_patch_fwd.clear()
            p7_patch_inv.clear()

    except Exception as exc:
        db.rollback()
        proposal = db.scalar(select(AIProposalModel).where(AIProposalModel.id == proposal_id))
        if proposal is not None:
            proposal.status = "failed"
            proposal.error_message = str(getattr(exc, "message", exc))
            proposal.decided_at = datetime.now(timezone.utc)
            db.add(proposal)
            db.commit()
        if isinstance(exc, AppError):
            raise
        raise AppError(f"AI execution failed and rolled back cleanly: {exc}", code="AI_EXECUTION_ERROR", status_code=400) from exc

    # Flush pending operations (autoflush=False) so sequence query detects all ops recorded above
    db.flush()

    # Annotate recorded EditOperations cleanly with aiProposalId
    new_ops = list(
        db.scalars(
            select(EditOperationModel)
            .where(
                EditOperationModel.scene_id == scene.id,
                EditOperationModel.sequence_number > pre_max_seq,
            )
            .order_by(asc(EditOperationModel.sequence_number))
        ).all()
    )
    resulting_ids = [str(op.id) for op in new_ops]
    for op in new_ops:
        op.payload = {
            **(op.payload or {}),
            "aiProposalId": str(proposal.id),
            "aiPrompt": proposal.prompt,
        }
        db.add(op)

    now = datetime.now(timezone.utc)
    proposal.status = "approved"
    proposal.resulting_operation_ids = resulting_ids
    proposal.decided_at = now
    db.add(proposal)

    summary_line = (proposal.preview_data or {}).get("summary") or f"{len(structured_ops)} scene edit(s)"
    confirm_text = f"Applied: {summary_line}."
    if measurement_result:
        confirm_text += f" Measured distance between {measurement_result['fromName']} and {measurement_result['toName']}: {measurement_result['distance']} {measurement_result['unitSystem']}."

    assistant_msg = AIConversationMessageModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        role="assistant",
        content=confirm_text,
        proposal_id=proposal.id,
        selected_node_ids=[str(x) for x in selected_node_ids],
        created_at=now,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(proposal)
    db.refresh(assistant_msg)

    latest_scene_graph = _build_scene_graph_response(db, project, scene)

    return AIProposalActionResponse(
        proposal=_to_proposal_schema(proposal),
        message=_to_message_schema(assistant_msg),
        sceneGraph=latest_scene_graph,
        selectedNodeIds=selected_node_ids,
        measurementResult=measurement_result,
    )


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=AIProposalActionResponse,
    summary="Reject an AI proposal without modifying scene geometry",
)
def reject_ai_proposal(
    project_id: UUID,
    proposal_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AIProposalActionResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    scene = _get_active_scene(db, project)
    proposal = db.scalar(
        select(AIProposalModel).where(
            AIProposalModel.id == proposal_id,
            AIProposalModel.scene_id == scene.id,
        )
    )
    if proposal is None:
        raise AppError("AI proposal not found.", code="AI_PROPOSAL_NOT_FOUND", status_code=404)
    if proposal.status not in ("pending_review", "needs_clarification", "invalid"):
        raise AppError(
            f"Proposal is already '{proposal.status}'.",
            code="INVALID_PROPOSAL_STATE",
            status_code=409,
        )

    now = datetime.now(timezone.utc)
    proposal.status = "rejected"
    proposal.decided_at = now
    db.add(proposal)

    assistant_msg = AIConversationMessageModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        role="assistant",
        content="Proposal rejected. No changes were applied to the scene.",
        proposal_id=proposal.id,
        created_at=now,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(proposal)
    db.refresh(assistant_msg)

    return AIProposalActionResponse(
        proposal=_to_proposal_schema(proposal),
        message=_to_message_schema(assistant_msg),
    )


@router.post(
    "/proposals/{proposal_id}/reapply",
    response_model=AIProposalActionResponse,
    summary="Re-validate a historical AI proposal against the current scene version and reapply if compatible",
)
def reapply_ai_proposal(
    project_id: UUID,
    proposal_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AIProposalActionResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    scene = _get_active_scene(db, project)
    src = db.scalar(
        select(AIProposalModel).where(
            AIProposalModel.id == proposal_id,
            AIProposalModel.scene_id == scene.id,
        )
    )
    if src is None:
        raise AppError("AI proposal not found.", code="AI_PROPOSAL_NOT_FOUND", status_code=404)
    if not src.proposed_operations:
        raise AppError("Proposal has no replayable operations.", code="NO_OPERATIONS_TO_REAPPLY", status_code=400)

    current_seq = (
        db.scalar(
            select(func.max(EditOperationModel.sequence_number)).where(
                EditOperationModel.scene_id == scene.id
            )
        )
        or 0
    )
    structured_ops = [
        StructuredAIOperation.model_validate(op)
        for op in (src.proposed_operations or [])
    ]
    report, preview = validate_and_preview_ai_operations(
        db,
        project,
        scene,
        membership,
        structured_ops,
        expected_scene_version=int(current_seq),
    )
    if not report.valid:
        raise AppError(
            f"Historical proposal is incompatible with current scene state: {'; '.join(report.errors)}",
            code="PROPOSAL_INCOMPATIBLE_WITH_SCENE",
            status_code=409,
        )

    cloned = AIProposalModel(
        project_id=project.id,
        scene_id=scene.id,
        user_id=auth.user.id,
        prompt=f"[Reapply] {src.prompt}",
        interpretation=src.interpretation,
        provider_name=src.provider_name,
        model_name=src.model_name,
        status="pending_review",
        scene_version_sequence=int(current_seq),
        proposed_operations=src.proposed_operations,
        candidates=[],
        validation_report=report.model_dump(mode="json", by_alias=True),
        preview_data=preview.model_dump(mode="json", by_alias=True),
        created_at=datetime.now(timezone.utc),
    )
    db.add(cloned)
    db.commit()
    db.refresh(cloned)
    return approve_ai_proposal(
        project_id=project.id,
        proposal_id=cloned.id,
        payload=None,
        auth=auth,
        db=db,
    )


@router.post(
    "/propose/stream",
    summary="Stream progressive AI proposal stages as NDJSON events ending with proposal payload",
)
def stream_propose_ai_operations(
    project_id: UUID,
    payload: AIProposeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    def _event_stream():
        yield json.dumps({"stage": "context", "message": "Analyzing project scene graph, rooms, and catalog..."}) + "\n"
        yield json.dumps({"stage": "planning", "message": "Planning valid 3D geometry and spatial clearances..."}) + "\n"
        result = propose_ai_operations(
            project_id=project_id,
            payload=payload,
            auth=auth,
            db=db,
        )
        yield json.dumps({"stage": "complete", "result": result.model_dump(mode="json", by_alias=True)}) + "\n"

    return StreamingResponse(_event_stream(), media_type="application/x-ndjson")


@router.post(
    "/reset",
    summary="Start a fresh AI conversation for this project without altering any scene geometry",
)
def reset_ai_conversation(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    scene = _get_active_scene(db, project)
    db.execute(
        delete(AIConversationMessageModel).where(
            AIConversationMessageModel.scene_id == scene.id
        )
    )
    db.execute(
        delete(AIProposalModel).where(
            AIProposalModel.scene_id == scene.id,
            AIProposalModel.status.in_(("pending_review", "needs_clarification", "invalid")),
        )
    )
    db.commit()
    return {"reset": True, "sceneId": str(scene.id)}
