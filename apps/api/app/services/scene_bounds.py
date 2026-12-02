"""Shared 3D bounding-box transformation helpers for backend scene consistency."""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import RepresentationModel, SceneNodeModel


def _extract_vec3(raw: Any, default: tuple[float, float, float]) -> tuple[float, float, float]:
    if isinstance(raw, dict):
        return (
            float(raw.get("x", default[0])),
            float(raw.get("y", default[1])),
            float(raw.get("z", default[2])),
        )
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        return (float(raw[0]), float(raw[1]), float(raw[2]))
    return default


def _extract_quat(raw: Any) -> tuple[float, float, float, float]:
    if isinstance(raw, dict):
        qx = float(raw.get("x", 0.0))
        qy = float(raw.get("y", 0.0))
        qz = float(raw.get("z", 0.0))
        qw = float(raw.get("w", 1.0))
    elif isinstance(raw, (list, tuple)) and len(raw) >= 4:
        qx, qy, qz, qw = float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])
    else:
        return (0.0, 0.0, 0.0, 1.0)
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _rotate_vec3_by_quat(
    vx: float, vy: float, vz: float, qx: float, qy: float, qz: float, qw: float
) -> tuple[float, float, float]:
    ix = qw * vx + qy * vz - qz * vy
    iy = qw * vy + qz * vx - qx * vz
    iz = qw * vz + qx * vy - qy * vx
    iw = -qx * vx - qy * vy - qz * vz
    rx = ix * qw + iw * -qx + iy * -qz - iz * -qy
    ry = iy * qw + iw * -qy + iz * -qx - ix * -qz
    rz = iz * qw + iw * -qz + ix * -qy - iy * -qx
    return (rx, ry, rz)


def _is_valid_bounds(bounds: Any) -> bool:
    return (
        isinstance(bounds, dict)
        and isinstance(bounds.get("min"), dict)
        and isinstance(bounds.get("max"), dict)
    )


def compute_transformed_world_bounds(
    local_bounds: dict[str, Any] | None,
    transform: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Transform an object-local AABB by scale, quaternion rotation, and translation (T * R * S)."""
    if not _is_valid_bounds(local_bounds):
        return None
    bmin = local_bounds["min"]  # type: ignore[index]
    bmax = local_bounds["max"]  # type: ignore[index]
    min_x, min_y, min_z = _extract_vec3(bmin, (0.0, 0.0, 0.0))
    max_x, max_y, max_z = _extract_vec3(bmax, (0.0, 0.0, 0.0))

    xf = transform or {}
    tx, ty, tz = _extract_vec3(xf.get("translation"), (0.0, 0.0, 0.0))
    qx, qy, qz, qw = _extract_quat(xf.get("rotation"))
    sx, sy, sz = _extract_vec3(xf.get("scale"), (1.0, 1.0, 1.0))

    xs = (min_x, max_x)
    ys = (min_y, max_y)
    zs = (min_z, max_z)

    out_min = [math.inf, math.inf, math.inf]
    out_max = [-math.inf, -math.inf, -math.inf]

    for cx in xs:
        for cy in ys:
            for cz in zs:
                rx, ry, rz = _rotate_vec3_by_quat(
                    cx * sx, cy * sy, cz * sz, qx, qy, qz, qw
                )
                px, py, pz = rx + tx, ry + ty, rz + tz
                out_min[0] = min(out_min[0], px)
                out_min[1] = min(out_min[1], py)
                out_min[2] = min(out_min[2], pz)
                out_max[0] = max(out_max[0], px)
                out_max[1] = max(out_max[1], py)
                out_max[2] = max(out_max[2], pz)

    return {
        "min": {
            "x": round(out_min[0], 4),
            "y": round(out_min[1], 4),
            "z": round(out_min[2], 4),
        },
        "max": {
            "x": round(out_max[0], 4),
            "y": round(out_max[1], 4),
            "z": round(out_max[2], 4),
        },
    }


def infer_local_bounds_from_node(
    rep_bounds: dict[str, Any] | None,
    current_world_bounds: dict[str, Any] | None,
    old_transform: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Resolve un-transformed object-local bounds, preferring RepresentationModel.bounds."""
    if _is_valid_bounds(rep_bounds):
        return {
            "min": dict(rep_bounds["min"]),  # type: ignore[index]
            "max": dict(rep_bounds["max"]),  # type: ignore[index]
        }
    if not _is_valid_bounds(current_world_bounds):
        return None
    wmin = _extract_vec3(current_world_bounds["min"], (0.0, 0.0, 0.0))  # type: ignore[index]
    wmax = _extract_vec3(current_world_bounds["max"], (0.0, 0.0, 0.0))  # type: ignore[index]
    old_xf = old_transform or {}
    tx, ty, tz = _extract_vec3(old_xf.get("translation"), (0.0, 0.0, 0.0))
    sx, sy, sz = _extract_vec3(old_xf.get("scale"), (1.0, 1.0, 1.0))
    sx = sx if abs(sx) > 1e-6 else 1.0
    sy = sy if abs(sy) > 1e-6 else 1.0
    sz = sz if abs(sz) > 1e-6 else 1.0
    # Un-translate then un-scale into approximate local extents
    lx0, lx1 = (wmin[0] - tx) / sx, (wmax[0] - tx) / sx
    ly0, ly1 = (wmin[1] - ty) / sy, (wmax[1] - ty) / sy
    lz0, lz1 = (wmin[2] - tz) / sz, (wmax[2] - tz) / sz
    return {
        "min": {
            "x": round(min(lx0, lx1), 4),
            "y": round(min(ly0, ly1), 4),
            "z": round(min(lz0, lz1), 4),
        },
        "max": {
            "x": round(max(lx0, lx1), 4),
            "y": round(max(ly0, ly1), 4),
            "z": round(max(lz0, lz1), 4),
        },
    }


def recompute_node_world_bounds(
    db: Session,
    node: SceneNodeModel,
    new_transform: dict[str, Any] | None,
    old_transform: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Compute accurate transformed bounds for a scene node from its local geometry bounds."""
    rep_bounds: dict[str, Any] | None = None
    if node.representation_id is not None:
        rep = db.scalar(
            select(RepresentationModel).where(
                RepresentationModel.id == node.representation_id
            )
        )
        if rep is not None and _is_valid_bounds(rep.bounds):
            rep_bounds = rep.bounds
    local_bounds = infer_local_bounds_from_node(
        rep_bounds=rep_bounds,
        current_world_bounds=node.bounds,
        old_transform=old_transform if old_transform is not None else node.transform,
    )
    if local_bounds is None:
        return node.bounds
    return compute_transformed_world_bounds(local_bounds, new_transform)
