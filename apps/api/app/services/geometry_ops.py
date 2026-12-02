from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import open3d as o3d

from app.core.errors import AppError


@dataclass
class GeometryResult:
    ply_bytes: bytes
    element_count: int
    bounds: dict[str, Any] | None
    stats: dict[str, Any]


def _bounds_from_geometry(geom: o3d.geometry.Geometry3D) -> dict[str, Any] | None:
    if geom.is_empty():
        return None
    aabb = geom.get_axis_aligned_bounding_box()
    mn = aabb.get_min_bound()
    mx = aabb.get_max_bound()
    return {
        "min": {"x": round(float(mn[0]), 5), "y": round(float(mn[1]), 5), "z": round(float(mn[2]), 5)},
        "max": {"x": round(float(mx[0]), 5), "y": round(float(mx[1]), 5), "z": round(float(mx[2]), 5)},
    }


def _load_pcd(ply_bytes: bytes) -> o3d.geometry.PointCloud:
    with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
        tmp.write(ply_bytes)
        tmp.flush()
        pcd = o3d.io.read_point_cloud(tmp.name)
    if pcd.is_empty():
        raise AppError("Source point cloud has 0 points.", code="EMPTY_POINT_CLOUD", status_code=400)
    return pcd


def _write_pcd(pcd: o3d.geometry.PointCloud) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
        o3d.io.write_point_cloud(tmp.name, pcd)
        return Path(tmp.name).read_bytes()


def _transform_dict_to_matrix(transform: dict[str, Any] | None) -> np.ndarray:
    if not transform:
        return np.eye(4, dtype=np.float64)
    tr = transform.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0}
    rot = transform.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}
    scl = transform.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}

    qx, qy, qz, qw = float(rot["x"]), float(rot["y"]), float(rot["z"]), float(rot["w"])
    R = o3d.geometry.get_rotation_matrix_from_quaternion(np.array([qw, qx, qy, qz], dtype=np.float64))
    S = np.diag([float(scl["x"]), float(scl["y"]), float(scl["z"])])

    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = R @ S
    mat[0, 3] = float(tr["x"])
    mat[1, 3] = float(tr["y"])
    mat[2, 3] = float(tr["z"])
    return mat


def delete_selected_points(
    ply_bytes: bytes,
    indices: list[int] | None = None,
    min_bound: list[float] | None = None,
    max_bound: list[float] | None = None,
) -> GeometryResult:
    pcd = _load_pcd(ply_bytes)
    total = len(pcd.points)

    if indices is not None and len(indices) > 0:
        valid_indices = sorted({int(i) for i in indices if 0 <= int(i) < total})
    elif min_bound is not None and max_bound is not None and len(min_bound) == 3 and len(max_bound) == 3:
        pts = np.asarray(pcd.points)
        mn = np.minimum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        mx = np.maximum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        inside = np.all((pts >= mn) & (pts <= mx), axis=1)
        valid_indices = np.flatnonzero(inside).tolist()
    else:
        raise AppError("No valid point indices or spatial bounds selected for deletion.", code="NO_POINTS_SELECTED", status_code=400)

    if not valid_indices:
        raise AppError("No valid points matched the deletion selection.", code="NO_POINTS_SELECTED", status_code=400)
    if len(valid_indices) >= total:
        raise AppError("Cannot delete every point in the cloud.", code="CANNOT_DELETE_ALL_POINTS", status_code=400)

    out_pcd = pcd.select_by_index(valid_indices, invert=True)
    return GeometryResult(
        ply_bytes=_write_pcd(out_pcd),
        element_count=len(out_pcd.points),
        bounds=_bounds_from_geometry(out_pcd),
        stats={"beforeCount": total, "deletedCount": len(valid_indices), "afterCount": len(out_pcd.points)},
    )


def crop_point_cloud(
    ply_bytes: bytes,
    *,
    indices: list[int] | None = None,
    min_bound: list[float] | None = None,
    max_bound: list[float] | None = None,
) -> GeometryResult:
    pcd = _load_pcd(ply_bytes)
    total = len(pcd.points)

    if indices is not None and len(indices) > 0:
        valid = sorted({int(i) for i in indices if 0 <= int(i) < total})
        if not valid:
            raise AppError("No valid points inside crop selection.", code="EMPTY_CROP_RESULT", status_code=400)
        out_pcd = pcd.select_by_index(valid)
    elif min_bound is not None and max_bound is not None and len(min_bound) == 3 and len(max_bound) == 3:
        mn = np.minimum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        mx = np.maximum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        bbox = o3d.geometry.AxisAlignedBoundingBox(min_bound=mn, max_bound=mx)
        out_pcd = pcd.crop(bbox)
    else:
        raise AppError("Provide selected point indices or min/max bounds to crop.", code="INVALID_CROP_PARAMS", status_code=400)

    if len(out_pcd.points) == 0:
        raise AppError("Crop region contains 0 points.", code="EMPTY_CROP_RESULT", status_code=400)

    return GeometryResult(
        ply_bytes=_write_pcd(out_pcd),
        element_count=len(out_pcd.points),
        bounds=_bounds_from_geometry(out_pcd),
        stats={"beforeCount": total, "afterCount": len(out_pcd.points)},
    )


def split_point_cloud(ply_bytes: bytes, indices: list[int]) -> tuple[GeometryResult, GeometryResult]:
    pcd = _load_pcd(ply_bytes)
    total = len(pcd.points)
    valid = sorted({int(i) for i in indices if 0 <= int(i) < total})
    if not valid:
        raise AppError("Select points to split into a separate segment.", code="NO_POINTS_SELECTED", status_code=400)
    if len(valid) >= total:
        raise AppError("Cannot split 100% of points; leave at least one point in remainder.", code="INVALID_SPLIT", status_code=400)

    extracted = pcd.select_by_index(valid)
    remainder = pcd.select_by_index(valid, invert=True)

    return (
        GeometryResult(
            ply_bytes=_write_pcd(extracted),
            element_count=len(extracted.points),
            bounds=_bounds_from_geometry(extracted),
            stats={"segmentCount": len(extracted.points)},
        ),
        GeometryResult(
            ply_bytes=_write_pcd(remainder),
            element_count=len(remainder.points),
            bounds=_bounds_from_geometry(remainder),
            stats={"remainderCount": len(remainder.points)},
        ),
    )


def merge_point_clouds(items: list[tuple[bytes, dict[str, Any] | None]]) -> GeometryResult:
    if len(items) < 2:
        raise AppError("Select at least 2 point-cloud nodes to merge.", code="INSUFFICIENT_MERGE_INPUTS", status_code=400)

    merged = o3d.geometry.PointCloud()
    for raw_bytes, transform in items:
        pcd = _load_pcd(raw_bytes)
        mat = _transform_dict_to_matrix(transform)
        pcd.transform(mat)
        merged += pcd

    if merged.is_empty():
        raise AppError("Merged point cloud is empty.", code="EMPTY_MERGE", status_code=400)

    return GeometryResult(
        ply_bytes=_write_pcd(merged),
        element_count=len(merged.points),
        bounds=_bounds_from_geometry(merged),
        stats={"mergedInputCount": len(items), "totalPoints": len(merged.points)},
    )


def recalculate_normals(ply_bytes: bytes) -> GeometryResult:
    pcd = _load_pcd(ply_bytes)
    if len(pcd.points) < 4:
        raise AppError("Need at least 4 points to estimate normals.", code="INSUFFICIENT_POINTS", status_code=400)

    aabb = pcd.get_axis_aligned_bounding_box()
    diag = float(np.linalg.norm(aabb.get_extent()))
    radius = max(0.02, diag * 0.03)
    pcd.estimate_normals(search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=radius, max_nn=30))
    try:
        pcd.orient_normals_consistent_tangent_plane(min(12, len(pcd.points) - 1))
    except Exception:
        pass

    return GeometryResult(
        ply_bytes=_write_pcd(pcd),
        element_count=len(pcd.points),
        bounds=_bounds_from_geometry(pcd),
        stats={"normalRadius": round(radius, 4), "pointCount": len(pcd.points)},
    )


def remove_noise_outliers(ply_bytes: bytes, nb_neighbors: int = 20, std_ratio: float = 2.0) -> GeometryResult:
    pcd = _load_pcd(ply_bytes)
    before = len(pcd.points)
    if before <= nb_neighbors:
        raise AppError("Point count too small for statistical outlier removal.", code="INSUFFICIENT_POINTS", status_code=400)

    filtered, _ = pcd.remove_statistical_outlier(nb_neighbors=nb_neighbors, std_ratio=std_ratio)
    if filtered.is_empty():
        raise AppError("Outlier filter removed all points; try a higher std ratio.", code="EMPTY_FILTER_RESULT", status_code=400)

    return GeometryResult(
        ply_bytes=_write_pcd(filtered),
        element_count=len(filtered.points),
        bounds=_bounds_from_geometry(filtered),
        stats={"beforeCount": before, "removedCount": before - len(filtered.points), "afterCount": len(filtered.points)},
    )


def voxel_downsample_cloud(ply_bytes: bytes, voxel_size: float) -> GeometryResult:
    if voxel_size <= 0:
        raise AppError("Voxel size must be greater than 0.", code="INVALID_VOXEL_SIZE", status_code=400)
    pcd = _load_pcd(ply_bytes)
    before = len(pcd.points)
    down = pcd.voxel_down_sample(voxel_size=voxel_size)
    if down.is_empty():
        raise AppError("Voxel downsampling produced 0 points.", code="EMPTY_DOWNSAMPLE", status_code=400)

    return GeometryResult(
        ply_bytes=_write_pcd(down),
        element_count=len(down.points),
        bounds=_bounds_from_geometry(down),
        stats={"beforeCount": before, "afterCount": len(down.points), "voxelSize": voxel_size},
    )


def transform_selected_points(
    ply_bytes: bytes,
    indices: list[int],
    transform: dict[str, Any],
) -> GeometryResult:
    pcd = _load_pcd(ply_bytes)
    total = len(pcd.points)
    valid = sorted({int(i) for i in indices if 0 <= int(i) < total})
    if not valid:
        raise AppError("No valid points selected to transform.", code="NO_POINTS_SELECTED", status_code=400)

    mat = _transform_dict_to_matrix(transform)
    pts = np.asarray(pcd.points)
    subset = pts[valid]
    homog = np.hstack([subset, np.ones((len(subset), 1), dtype=np.float64)])
    transformed = (mat @ homog.T).T[:, :3]
    pts[valid] = transformed
    pcd.points = o3d.utility.Vector3dVector(pts)

    return GeometryResult(
        ply_bytes=_write_pcd(pcd),
        element_count=len(pcd.points),
        bounds=_bounds_from_geometry(pcd),
        stats={"transformedPointCount": len(valid)},
    )


def recolor_point_cloud(
    ply_bytes: bytes,
    color_rgb: list[float],
    *,
    indices: list[int] | None = None,
    min_bound: list[float] | None = None,
    max_bound: list[float] | None = None,
) -> GeometryResult:
    if len(color_rgb) != 3:
        raise AppError("colorRgb must have 3 RGB components.", code="INVALID_COLOR", status_code=400)
    pcd = _load_pcd(ply_bytes)
    total = len(pcd.points)

    rgb = np.array([float(c) for c in color_rgb], dtype=np.float64)
    if np.max(rgb) > 1.0:
        rgb = rgb / 255.0
    rgb = np.clip(rgb, 0.0, 1.0)

    if pcd.has_colors():
        cols = np.asarray(pcd.colors).copy()
    else:
        cols = np.full((total, 3), 0.7, dtype=np.float64)

    target_count = 0
    if indices is not None and len(indices) > 0:
        valid = sorted({int(i) for i in indices if 0 <= int(i) < total})
        if not valid:
            raise AppError("No valid points selected to recolor.", code="NO_POINTS_SELECTED", status_code=400)
        cols[valid] = rgb
        target_count = len(valid)
    elif min_bound is not None and max_bound is not None and len(min_bound) == 3 and len(max_bound) == 3:
        pts = np.asarray(pcd.points)
        mn = np.minimum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        mx = np.maximum(np.array(min_bound, dtype=np.float64), np.array(max_bound, dtype=np.float64))
        inside = np.all((pts >= mn) & (pts <= mx), axis=1)
        if not np.any(inside):
            raise AppError("Recolor bounds contain 0 points.", code="EMPTY_RECOLOR_REGION", status_code=400)
        cols[inside] = rgb
        target_count = int(np.sum(inside))
    else:
        cols[:] = rgb
        target_count = total

    pcd.colors = o3d.utility.Vector3dVector(cols)
    return GeometryResult(
        ply_bytes=_write_pcd(pcd),
        element_count=total,
        bounds=_bounds_from_geometry(pcd),
        stats={"recoloredPoints": target_count, "colorRgb": [round(float(x), 3) for x in rgb]},
    )


def compute_mesh_measurements(mesh_bytes: bytes) -> dict[str, Any]:
    suffix = ".glb" if mesh_bytes[:4] == b"glTF" else ".ply"
    with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:
        tmp.write(mesh_bytes)
        tmp.flush()
        mesh = o3d.io.read_triangle_mesh(tmp.name)

    if mesh.is_empty() or len(mesh.triangles) == 0:
        raise AppError("Representation is not a valid triangle mesh.", code="NOT_A_MESH", status_code=400)

    area = float(mesh.get_surface_area())
    is_watertight = bool(mesh.is_watertight())
    volume = float(mesh.get_volume()) if is_watertight else None
    bounds = _bounds_from_geometry(mesh)

    return {
        "surfaceArea": round(area, 5),
        "isWatertight": is_watertight,
        "volume": round(volume, 5) if volume is not None else None,
        "vertexCount": len(mesh.vertices),
        "triangleCount": len(mesh.triangles),
        "bounds": bounds,
    }
