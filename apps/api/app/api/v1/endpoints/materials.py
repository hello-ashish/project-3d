from __future__ import annotations

import copy
import io
import re
import uuid
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from PIL import Image, UnidentifiedImageError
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
    ApplyDesignKitRequest,
    ApplyMaterialOverrideRequest,
    CreateDesignKitRequest,
    CustomMaterialPresetEntry,
    CustomTextureUploadResponse,
    DesignKitEntry,
    DesignKitListResponse,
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
from app.services.storage import get_storage_adapter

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
        old_inst = copy.deepcopy(node.instance_properties)
        next_inst = copy.deepcopy(node.instance_properties or {})
        if payload.restore_original:
            if slot == "all" or not old_ov:
                new_ov = None
                next_inst["hasMaterialOverride"] = False
            else:
                new_ov = copy.deepcopy(old_ov)
                slots = dict(new_ov.get("slotOverrides") or {})
                slots.pop(slot, None)
                new_ov["slotOverrides"] = slots
                if not slots:
                    next_inst["hasMaterialOverride"] = False
        elif slot == "all":
            preserved_slots = (old_ov or {}).get("slotOverrides")
            new_ov = _build_resolved_patch(old_ov)
            if preserved_slots and preset is None:
                new_ov["slotOverrides"] = preserved_slots
            elif preset is not None:
                new_ov.pop("slotOverrides", None)
            next_inst["hasMaterialOverride"] = True
        else:
            new_ov = copy.deepcopy(old_ov or {})
            slots = copy.deepcopy(new_ov.get("slotOverrides") or {})
            slots[slot] = _build_resolved_patch(slots.get(slot))
            new_ov["slotOverrides"] = slots
            next_inst["hasMaterialOverride"] = True

        inverse_patches.append(
            {
                "nodeId": str(node.id),
                "patch": {"materialOverrides": old_ov, "instanceProperties": old_inst},
            }
        )
        forward_patches.append(
            {
                "nodeId": str(node.id),
                "patch": {"materialOverrides": new_ov, "instanceProperties": next_inst},
            }
        )
        node.material_overrides = new_ov
        node.instance_properties = next_inst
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
        customMaterials=[
            CustomMaterialPresetEntry.model_validate(m)
            for m in (pal_meta.get("customMaterials") or [])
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
        "customMaterials": [],
    })
    if payload.custom_colors is not None:
        pal_meta["customColors"] = payload.custom_colors
    if payload.palettes is not None:
        pal_meta["palettes"] = [p.model_dump(mode="json") for p in payload.palettes]
    if payload.custom_materials is not None:
        pal_meta["customMaterials"] = [
            m.model_dump(mode="json", by_alias=True) for m in payload.custom_materials
        ]
    meta["colorLibrary"] = pal_meta
    scene.metadata_json = meta
    db.add(scene)
    db.commit()

    return ProjectPalettesResponse(
        customColors=list(pal_meta["customColors"]),
        palettes=[ProjectColorPaletteEntry.model_validate(p) for p in pal_meta["palettes"]],
        customMaterials=[
            CustomMaterialPresetEntry.model_validate(m)
            for m in (pal_meta.get("customMaterials") or [])
        ],
    )


MAX_TEXTURE_UPLOAD_BYTES = 8 * 1024 * 1024

BUILT_IN_DESIGN_KITS: list[dict[str, Any]] = [
    {
        "id": "kit-modern-minimal",
        "name": "Modern Minimal",
        "description": "Crisp white plaster walls, light oak flooring, and brushed steel accents.",
        "isBuiltIn": True,
        "paletteColors": ["#f8fafc", "#e2e8f0", "#cbd5e1", "#c2945c", "#0f172a"],
        "wallMaterialId": "mat.plaster",
        "floorMaterialId": "mat.light_oak",
        "accentMaterialId": "mat.stainless_steel",
        "preferredUnit": "meter",
        "typography": "Inter / JetBrains Mono",
        "namingPrefix": "MIN",
        "componentSlugs": ["furn.sofa", "furn.chair", "furn.coffee_table", "arch.window"],
    },
    {
        "id": "kit-industrial",
        "name": "Industrial Loft",
        "description": "Raw kiln brick & concrete paired with cast iron, smoked oak, and leather.",
        "isBuiltIn": True,
        "paletteColors": ["#9e4533", "#64686e", "#3a281c", "#222429", "#d4a84c"],
        "wallMaterialId": "mat.brick",
        "floorMaterialId": "mat.concrete",
        "accentMaterialId": "mat.iron",
        "preferredUnit": "meter",
        "typography": "Space Grotesk / IBM Plex Mono",
        "namingPrefix": "IND",
        "componentSlugs": ["arch.beam", "arch.column", "mach.pipe", "furn.table"],
    },
    {
        "id": "kit-scandinavian",
        "name": "Scandinavian Warmth",
        "description": "Nordic birch, warm woven linen, soft sage tones, and sunlit timber.",
        "isBuiltIn": True,
        "paletteColors": ["#f4f2ec", "#dbc7a3", "#d6cfbd", "#668c6b", "#475569"],
        "wallMaterialId": "mat.color_white",
        "floorMaterialId": "mat.birch",
        "accentMaterialId": "mat.linen",
        "preferredUnit": "meter",
        "typography": "Plus Jakarta Sans / JetBrains Mono",
        "namingPrefix": "SCANDI",
        "componentSlugs": ["furn.chair", "furn.sofa", "furn.table", "furn.shelves"],
    },
    {
        "id": "kit-classic",
        "name": "Classic Manor",
        "description": "Carrara marble surfaces, rich walnut joinery, and satin brass hardware.",
        "isBuiltIn": True,
        "paletteColors": ["#ededf0", "#75472b", "#d1a847", "#434f85", "#241d18"],
        "wallMaterialId": "mat.marble",
        "floorMaterialId": "mat.walnut",
        "accentMaterialId": "mat.brass",
        "preferredUnit": "meter",
        "typography": "Playfair Display / JetBrains Mono",
        "namingPrefix": "CLS",
        "componentSlugs": ["arch.door", "arch.column", "furn.cabinet", "house.lamp"],
    },
    {
        "id": "kit-contemporary",
        "name": "Contemporary Studio",
        "description": "Matte charcoal & stark cyan highlights with glazed ceramic and powder-coat metals.",
        "isBuiltIn": True,
        "paletteColors": ["#1e293b", "#38bdf8", "#e2e8f0", "#424a56", "#0f172a"],
        "wallMaterialId": "mat.concrete",
        "floorMaterialId": "mat.ceramic",
        "accentMaterialId": "mat.painted_metal",
        "preferredUnit": "meter",
        "typography": "Inter / JetBrains Mono",
        "namingPrefix": "CONT",
        "componentSlugs": ["furn.desk", "furn.office_chair", "furn.tv_cabinet", "arch.railing"],
    },
]


@router.post(
    "/materials/custom-textures",
    response_model=CustomTextureUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a custom PBR texture image (PNG, JPEG, WebP; max 8 MB)",
)
async def upload_custom_texture(
    file: UploadFile = File(...),
    auth: AuthenticatedContext = Depends(require_csrf),
) -> CustomTextureUploadResponse:
    raw = await file.read(MAX_TEXTURE_UPLOAD_BYTES + 1)
    if not raw or len(raw) > MAX_TEXTURE_UPLOAD_BYTES:
        raise AppError(
            "Texture file must be between 1 byte and 8 MB.",
            code="INVALID_TEXTURE_FILE",
            status_code=422,
        )
    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            width, height = img.size
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AppError(
            "Unsupported or corrupted image file. Upload a valid PNG, JPEG, or WebP texture.",
            code="INVALID_TEXTURE_FILE",
            status_code=422,
        ) from exc

    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise AppError(
            f"Unsupported texture format '{fmt}'. Only PNG, JPEG, and WebP textures are supported.",
            code="INVALID_TEXTURE_FILE",
            status_code=422,
        )

    ext = "png" if fmt == "PNG" else ("webp" if fmt == "WEBP" else "jpg")
    tex_id = uuid.uuid4().hex
    storage_key = f"users/{auth.user.id}/textures/{tex_id}.{ext}"
    get_storage_adapter().put_bytes(storage_key, raw)

    return CustomTextureUploadResponse(
        textureId=f"{tex_id}.{ext}",
        url=f"/api/v1/materials/custom-textures/{auth.user.id}/{tex_id}.{ext}",
        filename=re.sub(r"[^a-zA-Z0-9._-]", "_", file.filename or f"texture.{ext}")[:120],
        format=ext,
        width=int(width),
        height=int(height),
    )


@router.get(
    "/materials/custom-textures/{owner_id}/{tex_file}",
    summary="Serve a user's private uploaded custom PBR texture map cleanly",
)
def get_custom_texture(
    owner_id: UUID,
    tex_file: str,
    current_user: UserModel = Depends(get_current_user),
) -> Response:
    if owner_id != current_user.id:
        raise AppError("Permission denied to private texture.", code="FORBIDDEN", status_code=403)
    if not re.fullmatch(r"[a-f0-9]{16,64}\.(png|jpg|webp)", tex_file):
        raise AppError("Texture not found.", code="TEXTURE_NOT_FOUND", status_code=404)
    storage_key = f"users/{owner_id}/textures/{tex_file}"
    try:
        data = get_storage_adapter().get_bytes(storage_key)
    except FileNotFoundError as exc:
        raise AppError("Texture file not found.", code="TEXTURE_NOT_FOUND", status_code=404) from exc
    media_type = "image/png" if tex_file.endswith(".png") else ("image/webp" if tex_file.endswith(".webp") else "image/jpeg")
    return Response(content=data, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"})


def _build_kit_list(scene_meta: dict[str, Any]) -> DesignKitListResponse:
    custom_kits = list(scene_meta.get("customDesignKits") or [])
    all_kits = [DesignKitEntry.model_validate(k) for k in BUILT_IN_DESIGN_KITS] + [
        DesignKitEntry.model_validate(k) for k in custom_kits
    ]
    return DesignKitListResponse(
        kits=all_kits,
        activeKitId=scene_meta.get("activeDesignKitId"),
        projectStyle=dict(scene_meta.get("projectStyle") or {}),
    )


@router.get(
    "/projects/{project_id}/design-kits",
    response_model=DesignKitListResponse,
    summary="List built-in and saved project Design Kits & styles",
)
def list_design_kits(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DesignKitListResponse:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    return _build_kit_list(scene.metadata_json or {})


@router.post(
    "/projects/{project_id}/design-kits",
    response_model=DesignKitListResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a new custom reusable Design Kit",
)
def create_design_kit(
    project_id: UUID,
    payload: CreateDesignKitRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> DesignKitListResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    scene = _get_active_scene(db, project)
    old_meta = copy.deepcopy(scene.metadata_json or {})
    new_meta = copy.deepcopy(old_meta)
    kits = list(new_meta.get("customDesignKits") or [])
    entry = {
        "id": f"kit-{uuid.uuid4().hex[:10]}",
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "isBuiltIn": False,
        "paletteColors": list(payload.palette_colors or ["#38bdf8", "#f8fafc", "#1e293b"]),
        "wallMaterialId": payload.wall_material_id,
        "floorMaterialId": payload.floor_material_id,
        "accentMaterialId": payload.accent_material_id,
        "preferredUnit": payload.preferred_unit,
        "typography": payload.typography,
        "namingPrefix": payload.naming_prefix,
        "componentSlugs": list(payload.component_slugs or []),
    }
    kits.insert(0, entry)
    new_meta["customDesignKits"] = kits[:24]
    scene.metadata_json = new_meta
    db.add(scene)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="scene.metadata",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"sceneMetadataPatch": new_meta},
        inverse_payload={"sceneMetadataPatch": old_meta},
    )
    db.commit()
    return _build_kit_list(new_meta)


@router.delete(
    "/projects/{project_id}/design-kits/{kit_id}",
    response_model=DesignKitListResponse,
    summary="Delete a custom Design Kit from project styles",
)
def delete_design_kit(
    project_id: UUID,
    kit_id: str,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> DesignKitListResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    scene = _get_active_scene(db, project)
    meta = copy.deepcopy(scene.metadata_json or {})
    meta["customDesignKits"] = [k for k in (meta.get("customDesignKits") or []) if k.get("id") != kit_id]
    if meta.get("activeDesignKitId") == kit_id:
        meta.pop("activeDesignKitId", None)
    scene.metadata_json = meta
    db.add(scene)
    db.commit()
    return _build_kit_list(meta)


@router.post(
    "/projects/{project_id}/design-kits/apply",
    response_model=SceneGraphResponse,
    summary="Apply a Design Kit non-destructively to project architectural finishes and styles (undoable)",
)
def apply_design_kit_to_project(
    project_id: UUID,
    payload: ApplyDesignKitRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    old_meta = copy.deepcopy(scene.metadata_json or {})
    kit_dict = next(
        (k for k in ([*BUILT_IN_DESIGN_KITS, *(old_meta.get("customDesignKits") or [])]) if k.get("id") == payload.kit_id),
        None,
    )
    if kit_dict is None:
        raise AppError("Design Kit not found.", code="DESIGN_KIT_NOT_FOUND", status_code=404)

    wall_preset = MATERIAL_BY_ID.get(str(kit_dict.get("wallMaterialId")), MATERIAL_LIBRARY[0])
    floor_preset = MATERIAL_BY_ID.get(str(kit_dict.get("floorMaterialId")), MATERIAL_LIBRARY[0])
    accent_preset = MATERIAL_BY_ID.get(str(kit_dict.get("accentMaterialId")), MATERIAL_LIBRARY[0])

    def _ov_from_preset(pr: dict[str, Any]) -> dict[str, Any]:
        return {
            "materialId": pr["id"],
            "materialName": pr["name"],
            "baseColorHex": pr["baseColorHex"],
            "baseColorRgb": list(pr["baseColorRgb"]),
            "roughness": pr["roughness"],
            "metallic": pr["metallic"],
            "opacity": pr["opacity"],
            "emissiveHex": pr["emissiveHex"],
            "emissiveIntensity": pr["emissiveIntensity"],
            "useTextures": pr["pattern"] not in ("solid", "smooth"),
            "uvScale": list(pr["defaultUvScale"]),
        }

    nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []

    for node in nodes:
        if node.locked or node.node_type != "mesh":
            continue
        has_custom = bool((node.instance_properties or {}).get("hasMaterialOverride"))
        if payload.preserve_custom_materials and has_custom:
            continue
        slug = str((node.metadata_json or {}).get("librarySlug") or "")
        nm = node.name.lower()
        target_preset: dict[str, Any] | None = None
        if slug in ("arch.wall", "arch.interior_wall") or "wall" in nm:
            target_preset = wall_preset
        elif slug in ("arch.floor", "arch.ceiling") or "floor" in nm:
            target_preset = floor_preset
        elif slug.startswith("furn.") or slug.startswith("arch.door") or slug.startswith("arch.column"):
            target_preset = accent_preset
        if target_preset is None:
            continue
        old_ov = copy.deepcopy(node.material_overrides)
        new_ov = _ov_from_preset(target_preset)
        inverse_patches.append({"nodeId": str(node.id), "patch": {"materialOverrides": old_ov}})
        forward_patches.append({"nodeId": str(node.id), "patch": {"materialOverrides": new_ov}})
        node.material_overrides = new_ov
        db.add(node)

    new_meta = copy.deepcopy(old_meta)
    new_meta["activeDesignKitId"] = kit_dict["id"]
    new_meta["projectStyle"] = {
        "kitName": kit_dict["name"],
        "preferredUnit": kit_dict.get("preferredUnit", "meter"),
        "typography": kit_dict.get("typography", "Inter"),
        "namingPrefix": kit_dict.get("namingPrefix", "MOD"),
        "paletteColors": list(kit_dict.get("paletteColors") or []),
        "wallMaterialId": wall_preset["id"],
        "floorMaterialId": floor_preset["id"],
        "accentMaterialId": accent_preset["id"],
    }
    pal_meta = copy.deepcopy(new_meta.get("colorLibrary") or {"customColors": [], "palettes": DEFAULT_PROJECT_PALETTES, "customMaterials": []})
    pal_meta["customColors"] = list(dict.fromkeys([*(kit_dict.get("paletteColors") or []), *(pal_meta.get("customColors") or [])]))[:16]
    new_meta["colorLibrary"] = pal_meta
    scene.metadata_json = new_meta
    db.add(scene)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="scene.metadata",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"multiNodePatch": forward_patches, "sceneMetadataPatch": new_meta},
        inverse_payload={"multiNodePatch": inverse_patches, "sceneMetadataPatch": old_meta},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)
