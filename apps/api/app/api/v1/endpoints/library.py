from __future__ import annotations

import copy
import math
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session
from stark_operation_schema import GeometryReference, OperationTarget
from stark_shared_types import Quaternion, Transform3D, Vector3

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _build_scene_graph_response,
    _euler_deg_to_quat_xyzw,
    _get_active_scene,
    _persist_new_glb_representation,
    _record_operation,
    _snapshot_node,
)
from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    RecentAssetUsageModel,
    SceneNodeModel,
    UserFavoriteAssetModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.library import (
    InstantiateLibraryAssetRequest,
    InstantiateLibraryAssetResponse,
    LibraryAssetListResponse,
    LibraryAssetOut,
    LibraryCategoriesResponse,
    LibraryCategoryOut,
    LibrarySubcategoryOut,
    LibraryVariantOut,
    UserFavoriteAssetRequest,
    UserFavoriteAssetResponse,
)
from app.services.library_catalog import (
    LIBRARY_CATEGORIES,
    ensure_library_seeded,
    render_glb_isometric_svg,
)
from app.services.library_generators import build_library_asset_glb
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["library"])


def _to_library_asset_out(
    model: AssetDefinitionModel,
    *,
    favorite_ids: set[UUID],
    usage_map: dict[UUID, RecentAssetUsageModel],
) -> LibraryAssetOut:
    cat_id = model.category_id or model.category
    sub_id = model.subcategory_id or model.subcategory
    usage = usage_map.get(model.id)
    variants = [
        LibraryVariantOut(
            id=str(v.get("id", "")),
            name=str(v.get("name", "")),
            overrides=dict(v.get("overrides") or {}),
        )
        for v in (model.variants or [])
        if isinstance(v, dict) and v.get("id")
    ]
    return LibraryAssetOut(
        id=model.id,
        slug=model.slug,
        name=model.name,
        description=model.description or "",
        categoryId=cat_id,
        subcategoryId=sub_id,
        assetType=model.asset_type or model.source_kind,
        geometryType=model.geometry_type,
        version=model.version,
        defaultDimensions={
            k: float(v) for k, v in (model.default_dimensions or {}).items()
        },
        parameterSchema=model.parameter_schema or [],
        defaultParameters=model.default_parameters or {},
        defaultMaterial=model.default_material or {},
        materialSlots=model.material_slots or [],
        variants=variants,
        polygonCount=int(model.polygon_count or 0),
        lodLevels=["high", "medium", "low"],
        lodTriangleCounts={
            str(k): int(v)
            for k, v in ((model.metadata_json or {}).get("lodTriangleCounts") or {"high": int(model.polygon_count or 0)}).items()
        },
        pivot=str((model.metadata_json or {}).get("pivot") or "center"),
        boundingBox=(model.metadata_json or {}).get("bounds"),
        quality=dict((model.metadata_json or {}).get("quality") or {}),
        sourceType=model.source_type or "stark_builtin",
        licenseId=model.license_id or "STARK-BuiltIn-1.0",
        licenseInfo=dict(model.license_info or {"licenseId": model.license_id or "STARK-BuiltIn-1.0", "commercialAllowed": True}),
        popularityScore=int(model.popularity_score or 0),
        tags=list(model.tags or []),
        thumbnailUrl=f"/api/v1/library/assets/{model.id}/thumbnail",
        modelUrl=f"/api/v1/library/assets/{model.id}/model",
        isFavorite=model.id in favorite_ids,
        recentUseCount=int(usage.use_count) if usage else 0,
        lastUsedAt=usage.last_used_at if usage else None,
        createdAt=model.created_at,
        updatedAt=model.updated_at,
    )


def _load_user_favs_and_recents(
    db: Session, user_id: UUID, project_id: UUID | None = None
) -> tuple[set[UUID], dict[UUID, RecentAssetUsageModel]]:
    fav_ids = set(
        db.scalars(
            select(UserFavoriteAssetModel.asset_definition_id).where(
                UserFavoriteAssetModel.user_id == user_id
            )
        ).all()
    )
    usage_stmt = select(RecentAssetUsageModel).where(RecentAssetUsageModel.user_id == user_id)
    if project_id is not None:
        usage_stmt = usage_stmt.where(RecentAssetUsageModel.project_id == project_id)
    usage_rows = list(db.scalars(usage_stmt.order_by(desc(RecentAssetUsageModel.last_used_at))).all())
    usage_map: dict[UUID, RecentAssetUsageModel] = {}
    for row in usage_rows:
        if row.asset_definition_id not in usage_map:
            usage_map[row.asset_definition_id] = row
    return fav_ids, usage_map


def _query_library_assets(
    db: Session,
    *,
    user_id: UUID,
    q: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    asset_type: str | None = None,
    license_filter: str | None = None,
    format_filter: str | None = None,
    quick_filter: str = "all",
    project_id: UUID | None = None,
    sort: str = "popular",
    page: int = 1,
    page_size: int = 24,
) -> LibraryAssetListResponse:
    ensure_library_seeded(db)
    fav_ids, usage_map = _load_user_favs_and_recents(db, user_id, project_id)

    filter_norm = (quick_filter or "all").strip().lower()
    if filter_norm == "user_uploads":
        all_rows = list(
            db.scalars(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.is_active.is_(True),
                    AssetDefinitionModel.source_kind == "user",
                    AssetDefinitionModel.owner_id == user_id,
                )
            ).all()
        )
    else:
        all_rows = list(
            db.scalars(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.is_active.is_(True),
                    (AssetDefinitionModel.is_public.is_(True))
                    | (
                        (AssetDefinitionModel.source_kind == "user")
                        & (AssetDefinitionModel.owner_id == user_id)
                    ),
                )
            ).all()
        )

    q_norm = (q or "").strip().lower()
    cat_norm = (category or "").strip().lower()
    sub_norm = (subcategory or "").strip().lower()
    type_norm = (asset_type or "").strip().lower()
    lic_norm = (license_filter or "").strip().lower()
    fmt_norm = (format_filter or "").strip().lower()

    filtered: list[AssetDefinitionModel] = []
    for item in all_rows:
        item_cat = (item.category_id or item.category or "").lower()
        item_sub = (item.subcategory_id or item.subcategory or "").lower()
        item_type = (item.asset_type or item.source_kind or "").lower()
        meta = item.metadata_json or {}
        lic_info = item.license_info or {}
        item_fmt = str(meta.get("sourceFormat") or "glb").lower()

        if cat_norm and cat_norm != "all" and item_cat != cat_norm:
            continue
        if sub_norm and sub_norm != "all" and item_sub != sub_norm:
            continue
        if type_norm and type_norm != "all" and item_type != type_norm:
            continue
        if lic_norm and lic_norm != "all":
            if lic_norm == "free" and not bool(lic_info.get("commercialAllowed", True)):
                continue
            elif lic_norm == "user_owned" and item.owner_id != user_id:
                continue
            elif lic_norm not in ("free", "user_owned") and (item.license_id or "").lower() != lic_norm:
                continue
        if fmt_norm and fmt_norm != "all":
            # Built-in assets export & stream as GLB; imported assets also record their original sourceFormat
            supported_fmts = {"glb", item_fmt}
            if fmt_norm not in supported_fmts:
                continue
        if filter_norm == "favorites" and item.id not in fav_ids:
            continue
        if filter_norm == "recent" and item.id not in usage_map:
            continue
        if q_norm:
            mat_terms = " ".join(
                f"{k} {v}".lower() for k, v in (item.default_material or {}).items()
            )
            haystack = " ".join(
                [
                    item.name.lower(),
                    (item.description or "").lower(),
                    item.slug.lower(),
                    item_cat,
                    item_sub,
                    mat_terms,
                    (item.source_type or "").lower(),
                    (item.license_id or "").lower(),
                    str(lic_info.get("attribution") or "").lower(),
                    " ".join(t.lower() for t in (item.tags or [])),
                ]
            )
            if q_norm not in haystack:
                continue
        filtered.append(item)

    if sort == "name_asc":
        filtered.sort(key=lambda r: r.name.lower())
    elif sort == "name_desc":
        filtered.sort(key=lambda r: r.name.lower(), reverse=True)
    elif sort == "newest" or filter_norm == "new":
        filtered.sort(key=lambda r: r.created_at, reverse=True)
    elif sort == "recently_used" or filter_norm == "recent":
        filtered.sort(
            key=lambda r: (
                1 if r.id in usage_map else 0,
                usage_map[r.id].last_used_at if r.id in usage_map else r.created_at,
            ),
            reverse=True,
        )
    elif sort == "most_used":
        filtered.sort(
            key=lambda r: (
                int(usage_map[r.id].use_count) if r.id in usage_map else 0,
                int(r.popularity_score or 0),
                r.name.lower(),
            ),
            reverse=True,
        )
    elif sort == "favorites":
        filtered.sort(
            key=lambda r: (
                1 if r.id in fav_ids else 0,
                int(r.popularity_score or 0),
            ),
            reverse=True,
        )
    else:
        filtered.sort(key=lambda r: (-int(r.popularity_score or 0), r.name.lower()))

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * page_size
    page_items = filtered[start : start + page_size]

    return LibraryAssetListResponse(
        items=[
            _to_library_asset_out(r, favorite_ids=fav_ids, usage_map=usage_map)
            for r in page_items
        ],
        total=total,
        page=safe_page,
        pageSize=page_size,
        totalPages=total_pages,
    )


@router.get(
    "/library/categories",
    response_model=LibraryCategoriesResponse,
    summary="List all 10 3D library categories and subcategories with live asset counts",
)
def list_library_categories(
    _: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LibraryCategoriesResponse:
    ensure_library_seeded(db)
    rows = list(
        db.scalars(
            select(AssetDefinitionModel).where(
                AssetDefinitionModel.is_active.is_(True),
                AssetDefinitionModel.is_public.is_(True),
            )
        ).all()
    )

    cat_counts: dict[str, int] = {}
    sub_counts: dict[tuple[str, str], int] = {}
    for row in rows:
        c = row.category_id or row.category
        s = row.subcategory_id or row.subcategory
        cat_counts[c] = cat_counts.get(c, 0) + 1
        if s:
            sub_counts[(c, s)] = sub_counts.get((c, s), 0) + 1

    categories_out: list[LibraryCategoryOut] = []
    for cat in LIBRARY_CATEGORIES:
        cid = cat["id"]
        subs_out = [
            LibrarySubcategoryOut(
                id=sub["id"],
                name=sub["name"],
                assetCount=sub_counts.get((cid, sub["id"]), 0),
            )
            for sub in cat["subcategories"]
        ]
        categories_out.append(
            LibraryCategoryOut(
                id=cid,
                name=cat["name"],
                description=cat["description"],
                assetCount=cat_counts.get(cid, 0),
                subcategories=subs_out,
            )
        )

    return LibraryCategoriesResponse(
        categories=categories_out,
        totalAssets=len(rows),
    )


@router.get(
    "/library/assets",
    response_model=LibraryAssetListResponse,
    summary="List and filter reusable 3D Elements Library assets",
)
def list_library_assets(
    category: str | None = None,
    subcategory: str | None = None,
    asset_type: str | None = None,
    license_filter: str | None = Query(default=None, alias="license"),
    format_filter: str | None = Query(default=None, alias="format"),
    q: str | None = None,
    filter: str = Query(default="all", alias="filter"),
    project_id: UUID | None = None,
    sort: str = "popular",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LibraryAssetListResponse:
    return _query_library_assets(
        db,
        user_id=current_user.id,
        q=q,
        category=category,
        subcategory=subcategory,
        asset_type=asset_type,
        license_filter=license_filter,
        format_filter=format_filter,
        quick_filter=filter,
        project_id=project_id,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/library/search",
    response_model=LibraryAssetListResponse,
    summary="Search the 3D Elements Library by name, tags, category, type, favorites, or recents",
)
def search_library_assets(
    q: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    asset_type: str | None = None,
    license_filter: str | None = Query(default=None, alias="license"),
    format_filter: str | None = Query(default=None, alias="format"),
    filter: str = Query(default="all", alias="filter"),
    project_id: UUID | None = None,
    sort: str = "popular",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LibraryAssetListResponse:
    return _query_library_assets(
        db,
        user_id=current_user.id,
        q=q,
        category=category,
        subcategory=subcategory,
        asset_type=asset_type,
        license_filter=license_filter,
        format_filter=format_filter,
        quick_filter=filter,
        project_id=project_id,
        sort=sort,
        page=page,
        page_size=page_size,
    )


def _ensure_asset_visible(model: AssetDefinitionModel, user_id: UUID) -> None:
    if model.source_kind == "user" and not model.is_public and model.owner_id != user_id:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)


@router.get(
    "/library/assets/{asset_id}",
    response_model=LibraryAssetOut,
    summary="Fetch full metadata and variants for a library asset",
)
def get_library_asset_detail(
    asset_id: UUID,
    project_id: UUID | None = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LibraryAssetOut:
    ensure_library_seeded(db)
    model = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == asset_id))
    if model is None:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    _ensure_asset_visible(model, current_user.id)
    fav_ids, usage_map = _load_user_favs_and_recents(db, current_user.id, project_id)
    return _to_library_asset_out(model, favorite_ids=fav_ids, usage_map=usage_map)


@router.get(
    "/library/assets/{asset_id}/thumbnail",
    summary="Serve isometric 3D shaded vector thumbnail for a library asset",
)
def get_library_asset_thumbnail(
    asset_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ensure_library_seeded(db)
    model = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == asset_id))
    if model is None:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    _ensure_asset_visible(model, current_user.id)

    storage = get_storage_adapter()
    key = model.thumbnail_storage_key or model.thumbnail_key
    svg_bytes: bytes | None = None
    if key:
        try:
            svg_bytes = storage.get_bytes(key)
        except FileNotFoundError:
            svg_bytes = None
    if svg_bytes is None:
        glb_bytes: bytes | None = None
        if model.model_storage_key:
            try:
                glb_bytes = storage.get_bytes(model.model_storage_key)
            except FileNotFoundError:
                glb_bytes = None
        if glb_bytes is None:
            meta_slug = (model.metadata_json or {}).get("sourceSlug") or model.slug
            glb_bytes, _ = build_library_asset_glb(meta_slug, model.default_parameters)
        svg_bytes = render_glb_isometric_svg(glb_bytes, title=model.name)

    cache_control = "public, max-age=3600" if model.is_public else "private, max-age=3600"
    return Response(
        content=svg_bytes,
        media_type="image/svg+xml",
        headers={"Cache-Control": cache_control},
    )


@router.get(
    "/library/assets/{asset_id}/model",
    summary="Serve real binary .glb 3D mesh for library asset preview",
)
def get_library_asset_model(
    asset_id: UUID,
    variant_id: str | None = None,
    lod: Literal["high", "medium", "low"] = "high",
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ensure_library_seeded(db)
    model = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == asset_id))
    if model is None:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    _ensure_asset_visible(model, current_user.id)

    variant_overrides: dict[str, Any] | None = None
    if variant_id:
        for v in model.variants or []:
            if isinstance(v, dict) and v.get("id") == variant_id:
                variant_overrides = dict(v.get("overrides") or {})
                break

    storage = get_storage_adapter()
    glb_bytes: bytes | None = None
    lod_keys = (model.metadata_json or {}).get("lodKeys") or {}
    preferred_key = lod_keys.get(lod) if isinstance(lod_keys, dict) else None
    if not variant_overrides and preferred_key:
        try:
            glb_bytes = storage.get_bytes(preferred_key)
        except FileNotFoundError:
            glb_bytes = None
    if not variant_overrides and glb_bytes is None and model.model_storage_key:
        try:
            glb_bytes = storage.get_bytes(model.model_storage_key)
        except FileNotFoundError:
            glb_bytes = None
        if glb_bytes is not None and lod in ("medium", "low"):
            from app.services.model_lod_builder import build_lod_variants_glb

            glb_bytes = build_lod_variants_glb(glb_bytes)[lod]

    if glb_bytes is None:
        meta_slug = (model.metadata_json or {}).get("sourceSlug") or model.slug
        glb_bytes, _ = build_library_asset_glb(
            meta_slug,
            model.default_parameters,
            variant_overrides=variant_overrides,
        )
        if lod in ("medium", "low"):
            from app.services.model_lod_builder import build_lod_variants_glb

            glb_bytes = build_lod_variants_glb(glb_bytes)[lod]

    cache_control = "public, max-age=3600" if model.is_public else "private, max-age=3600"
    return Response(
        content=glb_bytes,
        media_type="model/gltf-binary",
        headers={"Cache-Control": cache_control},
    )


@router.post(
    "/users/favorites",
    response_model=UserFavoriteAssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Bookmark a library asset as favorite for the signed-in user",
)
def add_user_favorite_asset(
    payload: UserFavoriteAssetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> UserFavoriteAssetResponse:
    ensure_library_seeded(db)
    asset_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.id == payload.asset_id)
    )
    if asset_def is None:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)

    existing = db.scalar(
        select(UserFavoriteAssetModel).where(
            UserFavoriteAssetModel.user_id == auth.user.id,
            UserFavoriteAssetModel.asset_definition_id == payload.asset_id,
        )
    )
    if existing is None:
        db.add(
            UserFavoriteAssetModel(
                user_id=auth.user.id,
                asset_definition_id=payload.asset_id,
            )
        )
        db.commit()

    return UserFavoriteAssetResponse(assetId=payload.asset_id, isFavorite=True)


@router.delete(
    "/users/favorites/{asset_id}",
    response_model=UserFavoriteAssetResponse,
    summary="Remove a library asset from the signed-in user's favorites",
)
def remove_user_favorite_asset(
    asset_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> UserFavoriteAssetResponse:
    existing = db.scalar(
        select(UserFavoriteAssetModel).where(
            UserFavoriteAssetModel.user_id == auth.user.id,
            UserFavoriteAssetModel.asset_definition_id == asset_id,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()

    return UserFavoriteAssetResponse(assetId=asset_id, isFavorite=False)


@router.post(
    "/projects/{project_id}/scene/instances",
    response_model=InstantiateLibraryAssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Instantiate an independent 3D scene node referencing a reusable Library Asset Definition",
)
def instantiate_library_asset_in_scene(
    project_id: UUID,
    payload: InstantiateLibraryAssetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> InstantiateLibraryAssetResponse:
    ensure_library_seeded(db)
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    asset_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.id == payload.asset_id)
    )
    if asset_def is None:
        raise AppError("Library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    _ensure_asset_visible(asset_def, auth.user.id)

    scene = _get_active_scene(db, project)

    # Resolve variant + parametric config into an independent per-instance configuration
    variant_overrides: dict[str, Any] = {}
    variant_label = ""
    if payload.variant_id:
        for v in asset_def.variants or []:
            if isinstance(v, dict) and v.get("id") == payload.variant_id:
                variant_overrides = copy.deepcopy(v.get("overrides") or {})
                variant_label = str(v.get("name") or "")
                break

    params = copy.deepcopy(asset_def.default_parameters or {})
    params.update(variant_overrides)
    if payload.parametric_config:
        params.update(payload.parametric_config)

    asset_meta = asset_def.metadata_json or {}
    effective_slug = asset_meta.get("sourceSlug") or asset_def.slug

    from app.services.parametric_engine import (
        PARAMETRIC_DEFINITIONS,
        validate_and_normalize_parameters,
    )

    if effective_slug in PARAMETRIC_DEFINITIONS:
        params = validate_and_normalize_parameters(effective_slug, params)

    mat_overrides = copy.deepcopy(payload.material_overrides or {})
    if variant_overrides and not mat_overrides:
        mat_overrides = copy.deepcopy(variant_overrides)
    if not mat_overrides and isinstance(asset_meta.get("savedMaterialOverrides"), dict):
        mat_overrides = copy.deepcopy(asset_meta.get("savedMaterialOverrides"))

    glb_bytes: bytes | None = None
    gen_meta: dict[str, Any] = {}
    tri_count = int(asset_def.polygon_count or 12)
    local_bounds = asset_meta.get("bounds") or {
        "min": {"x": -0.5, "y": -0.5, "z": -0.5},
        "max": {"x": 0.5, "y": 0.5, "z": 0.5},
    }

    if asset_def.source_kind == "user" and asset_def.geometry_type != "parametric" and asset_def.model_storage_key:
        storage = get_storage_adapter()
        lod_keys = asset_meta.get("lodKeys") or {}
        preferred_key = lod_keys.get(payload.lod) if isinstance(lod_keys, dict) else None
        if preferred_key:
            try:
                glb_bytes = storage.get_bytes(preferred_key)
                lod_tri_counts = asset_meta.get("lodTriangleCounts") or {}
                if payload.lod in lod_tri_counts:
                    tri_count = int(lod_tri_counts[payload.lod])
            except FileNotFoundError:
                glb_bytes = None
        if glb_bytes is None:
            try:
                glb_bytes = storage.get_bytes(asset_def.model_storage_key)
            except FileNotFoundError as exc:
                raise AppError(
                    "Stored asset model binary is unavailable.",
                    code="PERSONAL_ASSET_FILE_MISSING",
                    status_code=404,
                ) from exc
            if payload.lod in ("medium", "low"):
                from app.services.model_lod_builder import build_lod_variants_glb

                lod_bundle = build_lod_variants_glb(glb_bytes)
                glb_bytes = lod_bundle[payload.lod]
                tri_count = int(lod_bundle["lodTriangleCounts"][payload.lod])
    else:
        glb_bytes, gen_meta = build_library_asset_glb(
            effective_slug,
            params,
            variant_overrides=mat_overrides or None,
        )
        if payload.lod in ("medium", "low"):
            from app.services.model_lod_builder import build_lod_variants_glb

            lod_bundle = build_lod_variants_glb(glb_bytes)
            glb_bytes = lod_bundle[payload.lod]
            tri_count = int(lod_bundle["lodTriangleCounts"][payload.lod])
        else:
            tri_count = int(gen_meta.get("triangleCount") or asset_def.polygon_count or 12)
        local_bounds = gen_meta.get("bounds") or local_bounds

    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"lib_{asset_def.slug.replace('.', '_')}",
        op_tag="library_instance_create",
    )

    # Count existing instances in scene so repeated insertions number & stagger cleanly without overlap
    existing_same = list(
        db.scalars(
            select(SceneNodeModel).where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.asset_definition_id == asset_def.id,
            )
        ).all()
    )
    existing_count = len(existing_same)
    dims_y = abs(float(local_bounds["max"]["y"]) - float(local_bounds["min"]["y"]))
    base_name = (payload.name or asset_def.name).strip()
    if not payload.name and existing_count > 0:
        base_name = f"{asset_def.name} ({existing_count + 1})"

    if payload.position is not None:
        px = float(payload.position.x)
        py = float(payload.position.y)
        pz = float(payload.position.z)
    else:
        # Place neatly on the floor plane (y = height / 2) and stagger sequential placements along a ring
        ring_idx = existing_count
        px = round(((ring_idx % 4) * 1.45) - (1.45 if ring_idx >= 4 else 0.0), 3) if ring_idx > 0 else 0.0
        pz = round((ring_idx // 4) * 1.60, 3) if ring_idx > 0 else 0.0
        py = round(dims_y * 0.5, 4)

    rot_deg = payload.rotation_deg or Vector3(x=0.0, y=0.0, z=0.0)
    quat = _euler_deg_to_quat_xyzw(rot_deg.x, rot_deg.y, rot_deg.z)
    transform = Transform3D(
        translation=Vector3(x=px, y=py, z=pz),
        rotation=Quaternion(x=quat[0], y=quat[1], z=quat[2], w=quat[3]),
        scale=Vector3(x=1.0, y=1.0, z=1.0),
    ).model_dump(mode="json")

    world_bounds = {
        "min": {
            "x": round(float(local_bounds["min"]["x"]) + px, 4),
            "y": round(float(local_bounds["min"]["y"]) + py, 4),
            "z": round(float(local_bounds["min"]["z"]) + pz, 4),
        },
        "max": {
            "x": round(float(local_bounds["max"]["x"]) + px, 4),
            "y": round(float(local_bounds["max"]["y"]) + py, 4),
            "z": round(float(local_bounds["max"]["z"]) + pz, 4),
        },
    }

    inst_props = {
        "variantId": payload.variant_id,
        "variantName": variant_label or None,
        "lod": payload.lod,
        **(payload.instance_properties or {}),
    }

    node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=payload.parent_id,
        name=base_name,
        node_type="mesh",
        transform=transform,
        visible=True,
        locked=False,
        representation_id=rep.id,
        asset_definition_id=asset_def.id,
        asset_version=asset_def.version,
        geometry_type=asset_def.geometry_type,
        parametric_config=params,
        material_overrides=mat_overrides or None,
        instance_properties=inst_props,
        bounds=world_bounds,
        sort_order=25,
        metadata_json={
            "librarySlug": effective_slug,
            "categoryId": asset_def.category_id or asset_def.category,
            "subcategoryId": asset_def.subcategory_id or asset_def.subcategory,
            "assetType": asset_def.asset_type,
            "evidenceType": "library_asset",
            "format": "glb",
        },
    )
    db.add(node)
    db.flush()
    rep.node_id = node.id
    db.add(rep)

    # Record per-user & per-project recent history + popularity
    now = datetime.now(timezone.utc)
    recent_row = db.scalar(
        select(RecentAssetUsageModel).where(
            RecentAssetUsageModel.user_id == auth.user.id,
            RecentAssetUsageModel.project_id == project.id,
            RecentAssetUsageModel.asset_definition_id == asset_def.id,
        )
    )
    if recent_row is None:
        db.add(
            RecentAssetUsageModel(
                user_id=auth.user.id,
                project_id=project.id,
                asset_definition_id=asset_def.id,
                use_count=1,
                last_used_at=now,
            )
        )
    else:
        recent_row.use_count = int(recent_row.use_count or 0) + 1
        recent_row.last_used_at = now
        db.add(recent_row)

    asset_def.popularity_score = int(asset_def.popularity_score or 0) + 1
    db.add(asset_def)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"createdNodeSnapshot": _snapshot_node(node)},
        inverse_payload={"deleteCreatedNodeId": str(node.id)},
        result_geom_ref=GeometryReference(
            representationId=rep.id,
            assetId=rep.asset_id,
            elementCount=rep.element_count,
        ).model_dump(mode="json", by_alias=True),
    )
    db.commit()

    return InstantiateLibraryAssetResponse(
        insertedNodeId=node.id,
        assetDefinitionId=asset_def.id,
        sceneGraph=_build_scene_graph_response(db, project, scene),
    )
