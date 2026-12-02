from __future__ import annotations

from typing import Any

import numpy as np
import open3d as o3d

from app.services.mesh_texturing import parse_glb_chunk_data
from app.services.procedural_3d import _encode_multi_material_glb


def inspect_glb_quality(glb_bytes: bytes) -> dict[str, Any]:
    """Inspect a GLB binary for topology, normals, UVs, bounds, and material integrity."""
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    accessors = gltf.get("accessors") or []
    buffer_views = gltf.get("bufferViews") or []
    materials = gltf.get("materials") or []
    meshes = gltf.get("meshes") or []

    total_tris = 0
    total_verts = 0
    has_normals = True
    has_uvs = True
    bmin = np.array([np.inf, np.inf, np.inf], dtype=np.float64)
    bmax = np.array([-np.inf, -np.inf, -np.inf], dtype=np.float64)

    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos_acc = accessors[int(attrs["POSITION"])]
            pos_cnt = int(pos_acc["count"])
            total_verts += pos_cnt
            bv = buffer_views[int(pos_acc["bufferView"])]
            off = int(bv.get("byteOffset", 0)) + int(pos_acc.get("byteOffset", 0))
            pts = np.frombuffer(bin_blob[off : off + pos_cnt * 12], dtype=np.float32).reshape(-1, 3)
            if len(pts) > 0:
                bmin = np.minimum(bmin, pts.min(axis=0))
                bmax = np.maximum(bmax, pts.max(axis=0))

            if "NORMAL" not in attrs:
                has_normals = False
            if "TEXCOORD_0" not in attrs:
                has_uvs = False
            if "indices" in prim:
                idx_acc = accessors[int(prim["indices"])]
                total_tris += int(idx_acc["count"]) // 3

    bounds = (
        {
            "min": {"x": round(float(bmin[0]), 4), "y": round(float(bmin[1]), 4), "z": round(float(bmin[2]), 4)},
            "max": {"x": round(float(bmax[0]), 4), "y": round(float(bmax[1]), 4), "z": round(float(bmax[2]), 4)},
        }
        if np.all(np.isfinite(bmin))
        else None
    )

    return {
        "validGlb": bool(meshes and total_tris > 0 and total_verts > 0),
        "triangleCount": int(total_tris),
        "vertexCount": int(total_verts),
        "hasNormals": has_normals,
        "hasUvs": has_uvs,
        "materialCount": len(materials),
        "bounds": bounds,
        "pivot": "center",
    }


def _simplify_glb_with_ratio(glb_bytes: bytes, ratio: float) -> tuple[bytes, int]:
    """Quadric-decimate each primitive in a GLB cleanly while preserving materials and normals."""
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    accessors = gltf.get("accessors") or []
    buffer_views = gltf.get("bufferViews") or []
    materials = gltf.get("materials") or []
    meshes = gltf.get("meshes") or []

    def _read_acc(acc_idx: int, dtype: np.dtype, cols: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = buffer_views[int(acc["bufferView"])]
        off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        cnt = int(acc["count"])
        raw = bin_blob[off : off + cnt * np.dtype(dtype).itemsize * cols]
        arr = np.frombuffer(raw, dtype=dtype)
        return arr.reshape(cnt, cols) if cols > 1 else arr

    parts: list[dict[str, Any]] = []
    for mesh in meshes:
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "indices" not in prim:
                continue
            pos = _read_acc(int(attrs["POSITION"]), np.float32, 3).astype(np.float64)
            idx_acc = accessors[int(prim["indices"])]
            idx_dt = np.uint16 if int(idx_acc.get("componentType", 5125)) == 5123 else np.uint32
            tris = _read_acc(int(prim["indices"]), idx_dt, 1).astype(np.int32).reshape(-1, 3)

            if len(tris) > 48:
                o3m = o3d.geometry.TriangleMesh()
                o3m.vertices = o3d.utility.Vector3dVector(pos)
                o3m.triangles = o3d.utility.Vector3iVector(tris)
                target_tris = max(24, int(round(len(tris) * ratio)))
                if target_tris < len(tris):
                    o3m = o3m.simplify_quadric_decimation(target_tris)
                o3m.compute_vertex_normals()
                d_pos = np.asarray(o3m.vertices, dtype=np.float32)
                d_nrm = np.asarray(o3m.vertex_normals, dtype=np.float32)
                d_idx = np.asarray(o3m.triangles, dtype=np.uint32).reshape(-1)
            else:
                d_pos = pos.astype(np.float32)
                d_nrm = (
                    _read_acc(int(attrs["NORMAL"]), np.float32, 3)
                    if "NORMAL" in attrs
                    else np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(d_pos), 1))
                )
                d_idx = tris.astype(np.uint32).reshape(-1)

            mat_idx = prim.get("material")
            mat_src = materials[int(mat_idx)] if mat_idx is not None and 0 <= int(mat_idx) < len(materials) else {}
            pbr = mat_src.get("pbrMetallicRoughness") or {}
            bcf = pbr.get("baseColorFactor") or [0.7, 0.74, 0.8, 1.0]
            mat_info: dict[str, Any] = {
                "name": mat_src.get("name") or f"Mat_{p_idx}",
                "colorRgb": [float(bcf[0]), float(bcf[1]), float(bcf[2])],
                "alpha": float(bcf[3]) if len(bcf) > 3 else 1.0,
                "metallic": float(pbr.get("metallicFactor", 0.1)),
                "roughness": float(pbr.get("roughnessFactor", 0.6)),
            }
            if isinstance(mat_src.get("emissiveFactor"), list):
                mat_info["emissive"] = mat_src["emissiveFactor"]

            parts.append(
                {
                    "name": f"Part_{p_idx}",
                    "meshes": [(d_pos, d_nrm, d_idx)],
                    "material": mat_info,
                }
            )

    if not parts:
        return glb_bytes, 0
    out_bytes, _, tri_count = _encode_multi_material_glb(parts)
    return out_bytes, int(tri_count)


def build_lod_variants_glb(high_glb: bytes) -> dict[str, Any]:
    """Produce high, medium, and low LOD .glb payloads plus inspected triangle counts."""
    qual = inspect_glb_quality(high_glb)
    high_tris = int(qual["triangleCount"])
    if high_tris > 100:
        med_glb, med_tris = _simplify_glb_with_ratio(high_glb, 0.55)
        low_glb, low_tris = _simplify_glb_with_ratio(high_glb, 0.28)
    else:
        med_glb, med_tris = high_glb, high_tris
        low_glb, low_tris = high_glb, high_tris

    return {
        "high": high_glb,
        "medium": med_glb,
        "low": low_glb,
        "lodTriangleCounts": {
            "high": high_tris,
            "medium": med_tris,
            "low": low_tris,
        },
        "quality": qual,
    }
