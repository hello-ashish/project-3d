from __future__ import annotations

import copy
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from stark_operation_schema import OperationTarget

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _build_scene_graph_response,
    _get_active_scene,
    _record_operation,
)
from app.core.errors import AppError
from app.db.models import SceneNodeModel, UserModel
from app.db.session import get_db
from app.schemas.materials import (
    ApplyMaterialOverrideRequest,
    MaterialCategoryOut,
    MaterialItemOut,
    MaterialListResponse,
    ProjectColorPaletteEntry,
    ProjectPalettesResponse,
    UpdateProjectPalettesRequest,
)
from app.schemas.scene import SceneGraphResponse
from app.services.material_library import (
    MATERIAL_BY_ID,
    MATERIAL_CATEGORIES,
    MATERIAL_LIBRARY,
    generate_pbr_maps_for_material,
    render_material_sphere_svg,
)

router = APIRouter(tags=["materials"])

DEFAULT_PROJECT_PALETTES = [
    {
        "id": "pal-nordic",
        "name": "Nordic Studio",
        "colors": ["#f8fafc", "#cbd5e1", "#64748b", "#c2945c", "#1e293b"],
    },
    {
        "id": "pal-modern",
        "name": "Modern Concrete & Timber",
        "colors": ["#a3a8ad", "#ebe6dc", "#75472b", "#38bdf8", "#2b3036"],
    },
]


def _to_material_out(spec: dict[str, Any]) -> MaterialItemOut:
    mid = spec["id"]
    return MaterialItemOut(
        **spec,
        thumbnailUrl=f"/api/v1/materials/{mid}/thumbnail",
        maps={
            "albedo": f"/api/v1/materials/{mid}/maps/albedo",
            "normal": f"/api/v1/materials/{mid}/maps/normal",
            "roughness": f"/api/v1/materials/{mid}/maps/roughness",
            "ao": f"/api/v1/materials/{mid}/maps/ao",
        },
    )


@router.get(
    "/materials",
    response_model=MaterialListResponse,
    summary="List and filter built-in PBR materials and categories",
)
def list_materials(
    category: str | None = None,
    q: str | None = None,
    _: UserModel = Depends(get_current_user),
) -> MaterialListResponse:
    counts: dict[str, int] = {}
    for item in MATERIAL_LIBRARY:
        c = item["category"]
        counts[c] = counts.get(c, 0) + 1

    cats_out = [
        MaterialCategoryOut(id=c["id"], name=c["name"], count=counts.get(c["id"], 0))
        for c in MATERIAL_CATEGORIES
    ]

    q_norm = (q or "").strip().lower()
    cat_norm = (category or "").strip().lower()
    filtered = []
    for item in MATERIAL_LIBRARY:
        if cat_norm and cat_norm != "all" and item["category"].lower() != cat_norm:
            continue
        if q_norm:
            hay = " ".join([item["name"].lower(), item["category"].lower(), " ".join(item["tags"])])
            if q_norm not in hay:
                continue
        filtered.append(_to_material_out(item))

    return MaterialListResponse(categories=cats_out, items=filtered, total=len(filtered))


@router.get(
    "/materials/{material_id}",
    response_model=MaterialItemOut,
    summary="Fetch PBR parameters and map URLs for one material",
)
def get_material_detail(
    material_id: str,
    _: UserModel = Depends(get_current_user),
) -> MaterialItemOut:
    spec = MATERIAL_BY_ID.get(material_id)
    if spec is None:
        raise AppError("Material not found.", code="MATERIAL_NOT_FOUND", status_code=404)
    return _to_material_out(spec)


@router.get(
    "/materials/{material_id}/thumbnail",
    summary="Serve shaded PBR sphere SVG thumbnail for a material",
)
def get_material_thumbnail(
    material_id: str,
    _: UserModel = Depends(get_current_user),
) -> Response:
    if material_id not in MATERIAL_BY_ID:
        raise AppError("Material not found.", code="MATERIAL_NOT_FOUND", status_code=404)
    svg = render_material_sphere_svg(material_id)
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get(
    "/materials/{material_id}/maps/{map_type}",
    summary="Serve tileable 256px PBR map PNG (albedo, normal, roughness, ao)",
)
def get_material_texture_map(
    material_id: str,
    map_type: Literal["albedo", "normal", "roughness", "ao"],
    _: UserModel = Depends(get_current_user),
) -> Response:
    if material_id not in MATERIAL_BY_ID:
        raise AppError("Material not found.", code="MATERIAL_NOT_FOUND", status_code=404)
    maps = generate_pbr_maps_for_material(material_id)
    return Response(
        content=maps[map_type],
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.post(
    "/projects/{project_id}/scene/materials/apply",
    response_model=SceneGraphResponse,
    summary="Apply PBR material presets, custom overrides, UV mapping, or restore original on one or multiple nodes",
)
def apply_material_to_nodes(
    project_id: UUID,
    payload: ApplyMaterialOverrideRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    nodes = list(
        db.scalars(
            select(SceneNodeModel).where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.id.in_(payload.node_ids),
            )
        ).all()
    )
    if not nodes:
        raise AppError("Target scene node(s) not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    preset: dict[str, Any] | None = None
    if payload.material_id:
        preset = MATERIAL_BY_ID.get(payload.material_id)
        if preset is None:
            raise AppError("Material preset not found.", code="MATERIAL_NOT_FOUND", status_code=404)

    def _build_resolved_patch(base_existing: dict[str, Any] | None) -> dict[str, Any]:
        out = copy.deepcopy(base_existing or {})
        if preset is not None:
            out.update(
                {
                    "materialId": preset["id"],
                    "materialName": preset["name"],
                    "baseColorHex": preset["baseColorHex"],
                    "baseColorRgb": list(preset["baseColorRgb"]),
                    "roughness": preset["roughness"],
                    "metallic": preset["metallic"],
                    "opacity": preset["opacity"],
                    "emissiveHex": preset["emissiveHex"],
                    "emissiveIntensity": preset["emissiveIntensity"],
                    "useTextures": preset["pattern"] not in ("solid", "smooth"),
                    "uvScale": out.get("uvScale") or list(preset["defaultUvScale"]),
                    "uvRotationDeg": out.get("uvRotationDeg", 0.0),
                    "uvOffset": out.get("uvOffset") or [0.0, 0.0],
                    "uvRepeat": out.get("uvRepeat") or [1.0, 1.0],
                    "wrapMode": out.get("wrapMode") or "repeat",
                }
            )
        if payload.overrides:
            for k, v in payload.overrides.items():
                if v is not None:
                    out[k] = v
            if "baseColorHex" in payload.overrides and "baseColorRgb" not in payload.overrides:
                hx = str(payload.overrides["baseColorHex"]).lstrip("#")
                if len(hx) == 6:
                    try:
                        out["baseColorRgb"] = [
                            round(int(hx[0:2], 16) / 255.0, 4),
                            round(int(hx[2:4], 16) / 255.0, 4),
                            round(int(hx[4:6], 16) / 255.0, 4),
                        ]
                    except ValueError:
                        pass
        return out

    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []
    slot = (payload.slot_name or "all").strip()

    for node in nodes:
        if node.locked:
            continue
        old_ov = copy.deepcopy(node.material_overrides)
        if payload.restore_original:
            if slot == "all" or not old_ov:
                new_ov = None
            else:
                new_ov = copy.deepcopy(old_ov)
                slots = dict(new_ov.get("slotOverrides") or {})
                slots.pop(slot, None)
                new_ov["slotOverrides"] = slots
        elif slot == "all":
            preserved_slots = (old_ov or {}).get("slotOverrides")
            new_ov = _build_resolved_patch(old_ov)
            if preserved_slots and preset is None:
                new_ov["slotOverrides"] = preserved_slots
            elif preset is not None:
                new_ov.pop("slotOverrides", None)
        else:
            new_ov = copy.deepcopy(old_ov or {})
            slots = copy.deepcopy(new_ov.get("slotOverrides") or {})
            slots[slot] = _build_resolved_patch(slots.get(slot))
            new_ov["slotOverrides"] = slots

        inverse_patches.append({"nodeId": str(node.id), "patch": {"materialOverrides": old_ov}})
        forward_patches.append({"nodeId": str(node.id), "patch": {"materialOverrides": new_ov}})
        node.material_overrides = new_ov
        db.add(node)

    if forward_patches:
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="node.transform",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=nodes[0].id if len(nodes) == 1 else None,
                representationId=None,
            ),
            payload={"multiNodePatch": forward_patches},
            inverse_payload={"multiNodePatch": inverse_patches},
        )
        db.commit()

    return _build_scene_graph_response(db, project, scene)


@router.get(
    "/projects/{project_id}/palettes",
    response_model=ProjectPalettesResponse,
    summary="Fetch project custom colors and saved color palettes",
)
def get_project_palettes(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectPalettesResponse:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    meta = scene.metadata_json or {}
    pal_meta = meta.get("colorLibrary") or {}
    return ProjectPalettesResponse(
        customColors=list(pal_meta.get("customColors") or ["#38bdf8", "#f8fafc", "#1e293b", "#c2945c"]),
        palettes=[
            ProjectColorPaletteEntry.model_validate(p)
            for p in (pal_meta.get("palettes") or DEFAULT_PROJECT_PALETTES)
        ],
    )


@router.post(
    "/projects/{project_id}/palettes",
    response_model=ProjectPalettesResponse,
    summary="Save project custom colors and named color palettes",
)
def update_project_palettes(
    project_id: UUID,
    payload: UpdateProjectPalettesRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectPalettesResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    meta = copy.deepcopy(scene.metadata_json or {})
    pal_meta = copy.deepcopy(meta.get("colorLibrary") or {
        "customColors": ["#38bdf8", "#f8fafc", "#1e293b", "#c2945c"],
        "palettes": DEFAULT_PROJECT_PALETTES,
    })
    if payload.custom_colors is not None:
        pal_meta["customColors"] = payload.custom_colors
    if payload.palettes is not None:
        pal_meta["palettes"] = [p.model_dump(mode="json") for p in payload.palettes]
    meta["colorLibrary"] = pal_meta
    scene.metadata_json = meta
    db.add(scene)
    db.commit()

    return ProjectPalettesResponse(
        customColors=list(pal_meta["customColors"]),
        palettes=[ProjectColorPaletteEntry.model_validate(p) for p in pal_meta["palettes"]],
    )
