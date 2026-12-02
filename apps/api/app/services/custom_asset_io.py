from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import struct
import tempfile
from typing import Any

import numpy as np
import open3d as o3d
from PIL import Image

from app.core.errors import AppError
from app.services.mesh_texturing import _pad4, parse_glb_chunk_data

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB limit
MAX_VERTICES = 500_000
MAX_TRIANGLES = 1_000_000
SUPPORTED_EXTENSIONS = {"glb", "gltf", "obj", "stl", "ply"}

UNIT_SCALE_TO_METERS: dict[str, float] = {
    "meter": 1.0,
    "centimeter": 0.01,
    "millimeter": 0.001,
    "foot": 0.3048,
    "inch": 0.0254,
}

_MALICIOUS_PATTERNS = [
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"\bjavascript\s*:", re.IGNORECASE),
    re.compile(r"\beval\s*\(", re.IGNORECASE),
    re.compile(r"__import__\s*\(", re.IGNORECASE),
    re.compile(r"\bos\.system\s*\(", re.IGNORECASE),
]

_COMPONENT_DTYPES: dict[int, tuple[np.dtype, int]] = {
    5120: (np.dtype("<i1"), 1),
    5121: (np.dtype("<u1"), 1),
    5122: (np.dtype("<i2"), 2),
    5123: (np.dtype("<u2"), 2),
    5125: (np.dtype("<u4"), 4),
    5126: (np.dtype("<f4"), 4),
}

_TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _pack_glb_chunk(gltf: dict[str, Any], bin_blob: bytes) -> bytes:
    json_bytes = _pad4(json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), b" ")
    bin_padded = _pad4(bin_blob, b"\x00")
    total_len = 12 + 8 + len(json_bytes) + (8 + len(bin_padded) if bin_padded else 0)
    out = bytearray()
    out.extend(struct.pack("<III", 0x46546C67, 2, total_len))
    out.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    out.extend(json_bytes)
    if bin_padded:
        out.extend(struct.pack("<II", len(bin_padded), 0x004E4942))
        out.extend(bin_padded)
    return bytes(out)


def _security_scan_text(text: str, *, allow_urls: bool = False) -> None:
    for pat in _MALICIOUS_PATTERNS:
        if pat.search(text):
            raise AppError(
                "Uploaded 3D file contains disallowed script or executable content.",
                code="MALICIOUS_MODEL_CONTENT",
                status_code=422,
            )
    if not allow_urls:
        if ".." in text and ("/" in text or "\\" in text):
            # Strict check inside URIs (handled specifically in gltf parser too)
            pass


def _decode_data_uri(uri: str) -> bytes:
    if not uri.startswith("data:"):
        raise AppError(
            "External buffer or texture URIs are not permitted; embed assets cleanly as glTF data URIs or .glb.",
            code="UNSUPPORTED_EXTERNAL_URI",
            status_code=422,
        )
    header, _, b64 = uri.partition(",")
    if ";base64" not in header.lower():
        raise AppError("Only base64-encoded data URIs are supported in glTF.", code="INVALID_GLTF_URI", status_code=422)
    return base64.b64decode(b64)


def _read_accessor_array(gltf: dict[str, Any], bin_blob: bytes, accessor_idx: int) -> np.ndarray:
    acc = (gltf.get("accessors") or [])[accessor_idx]
    comp_type = int(acc["componentType"])
    acc_type = str(acc["type"])
    count = int(acc["count"])
    dtype, comp_bytes = _COMPONENT_DTYPES[comp_type]
    n_comp = _TYPE_COUNTS[acc_type]

    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        return np.zeros((count, n_comp) if n_comp > 1 else (count,), dtype=dtype)
    bv = (gltf.get("bufferViews") or [])[int(bv_idx)]
    bv_off = int(bv.get("byteOffset", 0))
    acc_off = int(acc.get("byteOffset", 0))
    stride = int(bv.get("byteStride") or (n_comp * comp_bytes))
    elem_bytes = n_comp * comp_bytes
    start = bv_off + acc_off

    if stride == elem_bytes:
        raw = bin_blob[start : start + count * elem_bytes]
        arr = np.frombuffer(raw, dtype=dtype)
    else:
        chunks = [bin_blob[start + i * stride : start + i * stride + elem_bytes] for i in range(count)]
        arr = np.frombuffer(b"".join(chunks), dtype=dtype)

    return arr.reshape((count, n_comp)) if n_comp > 1 else arr.reshape((count,))


def _gltf_json_to_glb(raw_bytes: bytes) -> bytes:
    text = raw_bytes.decode("utf-8", errors="strict")
    _security_scan_text(text)
    try:
        gltf = json.loads(text)
    except Exception as exc:
        raise AppError(f"Invalid glTF JSON: {exc}", code="INVALID_GLTF", status_code=422) from exc

    if not isinstance(gltf, dict) or not gltf.get("meshes"):
        raise AppError("glTF file does not contain valid mesh definitions.", code="EMPTY_GEOMETRY", status_code=422)

    buffers_raw: list[bytes] = []
    for buf in gltf.get("buffers") or []:
        uri = str(buf.get("uri") or "")
        if not uri:
            raise AppError("Standalone .gltf buffer missing embedded data URI.", code="INVALID_GLTF_BUFFER", status_code=422)
        if not uri.startswith("data:"):
            raise AppError(
                f"External buffer URI '{uri}' is not supported; upload self-contained .glb or embedded .gltf.",
                code="UNSUPPORTED_EXTERNAL_URI",
                status_code=422,
            )
        buffers_raw.append(_decode_data_uri(uri))

    buf_offsets: list[int] = []
    cur = 0
    for b in buffers_raw:
        buf_offsets.append(cur)
        cur += len(b)
    merged_bin = bytearray(b"".join(buffers_raw))

    new_bvs: list[dict[str, Any]] = []
    for bv in gltf.get("bufferViews") or []:
        nbv = dict(bv)
        old_buf = int(nbv.get("buffer", 0))
        nbv["buffer"] = 0
        nbv["byteOffset"] = int(nbv.get("byteOffset", 0)) + buf_offsets[old_buf]
        new_bvs.append(nbv)
    gltf["bufferViews"] = new_bvs

    # Convert embedded data: image URIs cleanly into binary bufferViews
    for im in gltf.get("images") or []:
        uri = im.get("uri")
        if isinstance(uri, str) and uri:
            if not uri.startswith("data:"):
                raise AppError(
                    f"External texture URI '{uri}' is not supported; use embedded textures or .glb.",
                    code="UNSUPPORTED_EXTERNAL_URI",
                    status_code=422,
                )
            img_bytes = _decode_data_uri(uri)
            mime = "image/png" if "png" in uri[:40].lower() else "image/jpeg"
            while len(merged_bin) % 4 != 0:
                merged_bin.append(0)
            off = len(merged_bin)
            merged_bin.extend(img_bytes)
            bv_idx = len(gltf["bufferViews"])
            gltf["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(img_bytes)})
            im.pop("uri", None)
            im["bufferView"] = bv_idx
            im["mimeType"] = mime

    gltf["buffers"] = [{"byteLength": len(merged_bin)}]
    return _pack_glb_chunk(gltf, bytes(merged_bin))


def _compute_smooth_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    norms = np.zeros_like(verts, dtype=np.float32)
    if len(tris) == 0 or len(verts) == 0:
        norms[:, 1] = 1.0
        return norms
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(norms, tris[:, 0], fn)
    np.add.at(norms, tris[:, 1], fn)
    np.add.at(norms, tris[:, 2], fn)
    lengths = np.linalg.norm(norms, axis=1, keepdims=True)
    valid = (lengths[:, 0] > 1e-8)
    norms[valid] /= lengths[valid]
    norms[~valid] = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    return norms


def _encode_clean_glb(
    parts: list[dict[str, Any]],
    *,
    root_name: str = "ImportedModel",
) -> bytes:
    """Encode one or more mesh primitives {name, verts, norms, uvs, tris, material} into canonical .glb."""
    chunks: list[bytes] = []
    cursor = 0
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    primitives: list[dict[str, Any]] = []

    def _add_bv(data: bytes, target: int) -> int:
        nonlocal cursor
        padded = _pad4(data, b"\x00")
        idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cursor, "byteLength": len(data), "target": target})
        chunks.append(padded)
        cursor += len(padded)
        return idx

    for idx, p in enumerate(parts):
        verts = np.asarray(p["verts"], dtype=np.float32)
        tris = np.asarray(p["tris"], dtype=np.uint32).reshape(-1, 3)
        norms = np.asarray(p["norms"], dtype=np.float32) if p.get("norms") is not None else _compute_smooth_normals(verts, tris)
        uvs = np.asarray(p["uvs"], dtype=np.float32) if p.get("uvs") is not None else np.zeros((len(verts), 2), dtype=np.float32)

        bv_pos = _add_bv(verts.tobytes(), 34962)
        bv_nrm = _add_bv(norms.tobytes(), 34962)
        bv_uv = _add_bv(uvs.tobytes(), 34962)
        bv_idx = _add_bv(tris.reshape(-1).tobytes(), 34963)

        vmin = [float(x) for x in verts.min(axis=0)]
        vmax = [float(x) for x in verts.max(axis=0)]

        acc_pos = len(accessors)
        accessors.append({"bufferView": bv_pos, "componentType": 5126, "count": int(len(verts)), "type": "VEC3", "min": vmin, "max": vmax})
        acc_nrm = len(accessors)
        accessors.append({"bufferView": bv_nrm, "componentType": 5126, "count": int(len(norms)), "type": "VEC3"})
        acc_uv = len(accessors)
        accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": int(len(uvs)), "type": "VEC2"})
        acc_idx = len(accessors)
        accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": int(len(tris) * 3), "type": "SCALAR"})

        mat_def = p.get("material") or {
            "name": str(p.get("name") or f"Material_{idx + 1}"),
            "doubleSided": True,
            "pbrMetallicRoughness": {"baseColorFactor": [0.78, 0.80, 0.84, 1.0], "roughnessFactor": 0.55, "metallicFactor": 0.08},
        }
        mat_i = len(materials)
        materials.append(mat_def)

        primitives.append(
            {
                "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm, "TEXCOORD_0": acc_uv},
                "indices": acc_idx,
                "material": mat_i,
                "mode": 4,
            }
        )

    bin_blob = b"".join(chunks)
    gltf = {
        "asset": {"version": "2.0", "generator": "STARK CustomAssetIO"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": root_name, "mesh": 0}],
        "meshes": [{"name": root_name, "primitives": primitives}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }
    return _pack_glb_chunk(gltf, bin_blob)


def _parse_obj_to_parts(raw_bytes: bytes) -> tuple[list[dict[str, Any]], bool]:
    text = raw_bytes.decode("utf-8", errors="replace")
    _security_scan_text(text)

    positions: list[list[float]] = []
    texcoords: list[list[float]] = []
    normals: list[list[float]] = []
    groups: dict[str, list[tuple[tuple[int, int | None, int | None], ...]]] = {}
    cur_mtl = "Default"
    has_file_normals = False

    def _resolve_idx(val: str, cur_len: int) -> int:
        i = int(val)
        return (cur_len + i) if i < 0 else (i - 1)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        cmd = parts[0]
        if cmd == "v" and len(parts) >= 4:
            positions.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif cmd == "vt" and len(parts) >= 3:
            texcoords.append([float(parts[1]), float(parts[2])])
        elif cmd == "vn" and len(parts) >= 4:
            has_file_normals = True
            normals.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif cmd == "usemtl" and len(parts) >= 2:
            cur_mtl = parts[1]
        elif cmd == "f" and len(parts) >= 4:
            face_verts: list[tuple[int, int | None, int | None]] = []
            for tok in parts[1:]:
                segs = tok.split("/")
                vi = _resolve_idx(segs[0], len(positions))
                ti = _resolve_idx(segs[1], len(texcoords)) if len(segs) > 1 and segs[1] else None
                ni = _resolve_idx(segs[2], len(normals)) if len(segs) > 2 and segs[2] else None
                face_verts.append((vi, ti, ni))
            # Fan triangulate polygon cleanly
            bucket = groups.setdefault(cur_mtl, [])
            for k in range(1, len(face_verts) - 1):
                bucket.append((face_verts[0], face_verts[k], face_verts[k + 1]))

    if not positions or not any(groups.values()):
        raise AppError("OBJ file contains no valid vertices or faces.", code="EMPTY_GEOMETRY", status_code=422)

    out_parts: list[dict[str, Any]] = []
    for mtl_name, tri_tuples in groups.items():
        if not tri_tuples:
            continue
        v_map: dict[tuple[int, int | None, int | None], int] = {}
        out_v: list[list[float]] = []
        out_uv: list[list[float]] = []
        out_n: list[list[float]] = []
        out_tris: list[list[int]] = []

        for tri in tri_tuples:
            tri_idx: list[int] = []
            for key in tri:
                if key not in v_map:
                    vi, ti, ni = key
                    if vi < 0 or vi >= len(positions):
                        raise AppError("OBJ face references out-of-bounds vertex index.", code="INVALID_OBJ", status_code=422)
                    v_map[key] = len(out_v)
                    out_v.append(positions[vi])
                    out_uv.append(texcoords[ti] if (ti is not None and 0 <= ti < len(texcoords)) else [0.0, 0.0])
                    out_n.append(normals[ni] if (ni is not None and 0 <= ni < len(normals)) else [0.0, 0.0, 0.0])
                tri_idx.append(v_map[key])
            out_tris.append(tri_idx)

        verts_np = np.asarray(out_v, dtype=np.float32)
        tris_np = np.asarray(out_tris, dtype=np.uint32)
        norms_np = np.asarray(out_n, dtype=np.float32) if has_file_normals else _compute_smooth_normals(verts_np, tris_np)
        out_parts.append(
            {
                "name": mtl_name,
                "verts": verts_np,
                "norms": norms_np,
                "uvs": np.asarray(out_uv, dtype=np.float32),
                "tris": tris_np,
                "material": {
                    "name": mtl_name,
                    "doubleSided": True,
                    "pbrMetallicRoughness": {"baseColorFactor": [0.76, 0.79, 0.84, 1.0], "roughnessFactor": 0.58, "metallicFactor": 0.06},
                },
            }
        )

    return out_parts, has_file_normals


def _parse_stl_to_parts(raw_bytes: bytes) -> tuple[list[dict[str, Any]], bool]:
    # Detect binary vs ASCII STL reliably
    is_ascii = raw_bytes[:5].lower() == b"solid" and b"\x00" not in raw_bytes[:512] and b"facet" in raw_bytes[:1024].lower()
    raw_verts: list[list[float]] = []

    if is_ascii:
        text = raw_bytes.decode("utf-8", errors="replace")
        _security_scan_text(text)
        for line in text.splitlines():
            s = line.strip().split()
            if len(s) >= 4 and s[0].lower() == "vertex":
                raw_verts.append([float(s[1]), float(s[2]), float(s[3])])
    else:
        if len(raw_bytes) < 84:
            raise AppError("STL file is truncated or corrupt.", code="INVALID_STL", status_code=422)
        tri_count = struct.unpack_from("<I", raw_bytes, 80)[0]
        expected_size = 84 + tri_count * 50
        if tri_count == 0 or len(raw_bytes) < expected_size:
            raise AppError("Binary STL triangle buffer does not match declared triangle count.", code="INVALID_STL", status_code=422)
        arr = np.frombuffer(raw_bytes[84:expected_size], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")]))
        raw_verts = arr["v"].reshape(-1, 3).tolist()

    if len(raw_verts) < 3 or len(raw_verts) % 3 != 0:
        raise AppError("STL file contains no valid triangles.", code="EMPTY_GEOMETRY", status_code=422)

    pts = np.asarray(raw_verts, dtype=np.float32)
    # Weld identical vertices cleanly while keeping vertex count compact
    rounded = np.round(pts, 5)
    _, inv = np.unique(rounded, axis=0, return_inverse=True)
    # Use first index per unique vertex
    uniq_idx, first_pos = np.unique(rounded, axis=0, return_index=True)
    welded_verts = pts[np.sort(first_pos)]
    # Remap inv cleanly via sort order
    order = np.argsort(first_pos)
    remap = np.empty_like(order)
    remap[order] = np.arange(len(order))
    tris = remap[inv].reshape(-1, 3).astype(np.uint32)
    norms = _compute_smooth_normals(welded_verts, tris)
    uvs = np.zeros((len(welded_verts), 2), dtype=np.float32)
    return [
        {
            "name": "STL_Surface",
            "verts": welded_verts,
            "norms": norms,
            "uvs": uvs,
            "tris": tris,
        }
    ], False


def _parse_ply_file(raw_bytes: bytes) -> tuple[str, bytes, dict[str, Any]]:
    """Parse PLY as either triangle_mesh (-> canonical GLB) or point_cloud (-> validated PLY)."""
    head_text = raw_bytes[:2048].decode("latin1", errors="ignore")
    if not head_text.startswith("ply"):
        raise AppError("Invalid PLY header.", code="INVALID_PLY", status_code=422)
    _security_scan_text(head_text)
    has_faces = "element face" in head_text

    with tempfile.NamedTemporaryFile(suffix=".ply", delete=True) as tmp:
        tmp.write(raw_bytes)
        tmp.flush()
        if has_faces:
            mesh = o3d.io.read_triangle_mesh(tmp.name)
            if len(mesh.vertices) > 0 and len(mesh.triangles) > 0:
                verts = np.asarray(mesh.vertices, dtype=np.float32)
                tris = np.asarray(mesh.triangles, dtype=np.uint32)
                has_n = mesh.has_vertex_normals()
                if not has_n:
                    mesh.compute_vertex_normals()
                norms = np.asarray(mesh.vertex_normals, dtype=np.float32)
                uvs = np.zeros((len(verts), 2), dtype=np.float32)
                glb = _encode_clean_glb([{"name": "PLY_Mesh", "verts": verts, "norms": norms, "uvs": uvs, "tris": tris}], root_name="PLY_Mesh")
                return "mesh", glb, {"hasNormals": has_n, "vertexCount": int(len(verts)), "triangleCount": int(len(tris))}

        pcd = o3d.io.read_point_cloud(tmp.name)
        pts = np.asarray(pcd.points, dtype=np.float32)
        if len(pts) == 0:
            raise AppError("PLY file contains zero valid vertices or points.", code="EMPTY_GEOMETRY", status_code=422)
        if not np.all(np.isfinite(pts)):
            raise AppError("PLY contains NaN or infinite coordinates.", code="INVALID_GEOMETRY", status_code=422)
        mn = pts.min(axis=0)
        mx = pts.max(axis=0)
        return "point_cloud", raw_bytes, {
            "hasNormals": pcd.has_normals(),
            "vertexCount": int(len(pts)),
            "triangleCount": 0,
            "bounds": {"min": {"x": float(mn[0]), "y": float(mn[1]), "z": float(mn[2])}, "max": {"x": float(mx[0]), "y": float(mx[1]), "z": float(mx[2])}},
        }


def inspect_uploaded_model_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
) -> dict[str, Any]:
    """Validate uploaded 3D file and return full geometry, material, texture, and normal diagnostics."""
    if not raw_bytes:
        raise AppError("Uploaded file is empty.", code="EMPTY_FILE", status_code=422)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise AppError("File exceeds 50 MB maximum upload limit.", code="FILE_TOO_LARGE", status_code=422)

    ext = os.path.splitext(filename.lower())[1].lstrip(".")
    if ext not in SUPPORTED_EXTENSIONS:
        raise AppError(
            f"Unsupported 3D format '.{ext or 'unknown'}'. Supported formats: GLB, glTF, OBJ, STL, PLY.",
            code="UNSUPPORTED_FORMAT",
            status_code=422,
        )

    rep_kind = "mesh"
    warnings: list[str] = []
    canonical_glb: bytes | None = None
    has_normals = True
    invalid_normal_count = 0

    if ext == "glb":
        canonical_glb = raw_bytes
    elif ext == "gltf":
        canonical_glb = _gltf_json_to_glb(raw_bytes)
    elif ext == "obj":
        parts, has_normals = _parse_obj_to_parts(raw_bytes)
        canonical_glb = _encode_clean_glb(parts, root_name=os.path.splitext(filename)[0] or "OBJ_Model")
    elif ext == "stl":
        parts, has_normals = _parse_stl_to_parts(raw_bytes)
        canonical_glb = _encode_clean_glb(parts, root_name=os.path.splitext(filename)[0] or "STL_Model")
    elif ext == "ply":
        rep_kind, payload_bytes, ply_meta = _parse_ply_file(raw_bytes)
        if rep_kind == "mesh":
            canonical_glb = payload_bytes
            has_normals = bool(ply_meta.get("hasNormals"))
        else:
            b = ply_meta["bounds"]
            dims = {
                "width": round(max(0.001, b["max"]["x"] - b["min"]["x"]), 4),
                "height": round(max(0.001, b["max"]["y"] - b["min"]["y"]), 4),
                "depth": round(max(0.001, b["max"]["z"] - b["min"]["z"]), 4),
            }
            if not ply_meta.get("hasNormals"):
                warnings.append("Point cloud does not include vertex normals.")
            return {
                "filename": filename,
                "format": ext,
                "representationKind": "point_cloud",
                "fileSizeBytes": len(raw_bytes),
                "meshCount": 1,
                "vertexCount": int(ply_meta["vertexCount"]),
                "triangleCount": 0,
                "materialCount": 0,
                "textureCount": 0,
                "hasTextures": False,
                "hasNormals": bool(ply_meta.get("hasNormals")),
                "invalidNormalCount": 0,
                "dimensions": dims,
                "bounds": b,
                "warnings": warnings,
                "valid": True,
                "canonicalBytes": payload_bytes,
            }

    assert canonical_glb is not None
    try:
        gltf, bin_blob = parse_glb_chunk_data(canonical_glb)
    except Exception as exc:
        raise AppError(f"Malformed GLB container: {exc}", code="INVALID_GLB", status_code=422) from exc

    mesh_list = gltf.get("meshes") or []
    if not mesh_list:
        raise AppError("Model contains no meshes.", code="EMPTY_GEOMETRY", status_code=422)

    all_mins: list[np.ndarray] = []
    all_maxs: list[np.ndarray] = []
    total_verts = 0
    total_tris = 0

    for ms in mesh_list:
        for pr in ms.get("primitives") or []:
            attrs = pr.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = _read_accessor_array(gltf, bin_blob, int(attrs["POSITION"])).astype(np.float64)
            if len(pos) == 0 or not np.all(np.isfinite(pos)):
                raise AppError("Mesh contains empty or non-finite vertex positions.", code="INVALID_GEOMETRY", status_code=422)
            total_verts += len(pos)
            all_mins.append(pos.min(axis=0))
            all_maxs.append(pos.max(axis=0))

            if "NORMAL" in attrs:
                nrm = _read_accessor_array(gltf, bin_blob, int(attrs["NORMAL"])).astype(np.float64)
                nl = np.linalg.norm(nrm, axis=1)
                invalid_normal_count += int(np.sum((~np.isfinite(nl)) | (nl < 1e-4)))
            else:
                has_normals = False

            if "indices" in pr:
                idx_arr = _read_accessor_array(gltf, bin_blob, int(pr["indices"]))
                total_tris += len(idx_arr) // 3
            else:
                total_tris += len(pos) // 3

    if total_verts == 0 or not all_mins:
        raise AppError("Uploaded model has zero vertices.", code="EMPTY_GEOMETRY", status_code=422)
    if total_verts > MAX_VERTICES or total_tris > MAX_TRIANGLES:
        raise AppError(
            f"Model geometry exceeds resource limits ({total_verts:,} vertices / {total_tris:,} tris).",
            code="GEOMETRY_LIMIT_EXCEEDED",
            status_code=422,
        )

    mn = np.min(np.vstack(all_mins), axis=0)
    mx = np.max(np.vstack(all_maxs), axis=0)
    dims = {
        "width": round(float(mx[0] - mn[0]), 4),
        "height": round(float(mx[1] - mn[1]), 4),
        "depth": round(float(mx[2] - mn[2]), 4),
    }
    bounds = {
        "min": {"x": round(float(mn[0]), 4), "y": round(float(mn[1]), 4), "z": round(float(mn[2]), 4)},
        "max": {"x": round(float(mx[0]), 4), "y": round(float(mx[1]), 4), "z": round(float(mx[2]), 4)},
    }

    mat_count = len(gltf.get("materials") or [])
    tex_count = len(gltf.get("images") or [])
    if not has_normals:
        warnings.append("Model is missing vertex normals; automatic normal generation is recommended.")
    if invalid_normal_count > 0:
        warnings.append(f"Detected {invalid_normal_count} invalid/zero-length vertex normals.")
    if mat_count == 0:
        warnings.append("No embedded materials found; a default PBR surface material will be applied.")
    if tex_count == 0 and ext in ("obj", "stl"):
        warnings.append("Format uploaded without embedded image textures.")
    max_span = max(dims["width"], dims["height"], dims["depth"])
    if max_span > 250.0 or max_span < 0.01:
        warnings.append(f"Unusual model dimensions ({dims['width']}×{dims['height']}×{dims['depth']}m); adjust Unit/Scale before insertion.")

    return {
        "filename": filename,
        "format": ext,
        "representationKind": rep_kind,
        "fileSizeBytes": len(raw_bytes),
        "meshCount": len(mesh_list),
        "vertexCount": int(total_verts),
        "triangleCount": int(total_tris),
        "materialCount": int(mat_count),
        "textureCount": int(tex_count),
        "hasTextures": tex_count > 0,
        "hasNormals": has_normals,
        "invalidNormalCount": int(invalid_normal_count),
        "dimensions": dims,
        "bounds": bounds,
        "warnings": warnings,
        "valid": True,
        "canonicalBytes": canonical_glb,
    }


def _axis_vec(code: str) -> np.ndarray:
    mapping = {
        "+X": np.array([1.0, 0.0, 0.0]),
        "-X": np.array([-1.0, 0.0, 0.0]),
        "+Y": np.array([0.0, 1.0, 0.0]),
        "-Y": np.array([0.0, -1.0, 0.0]),
        "+Z": np.array([0.0, 0.0, 1.0]),
        "-Z": np.array([0.0, 0.0, -1.0]),
    }
    return mapping.get(code, np.array([0.0, 1.0, 0.0]))


def _build_orientation_matrix(forward_axis: str, up_axis: str) -> np.ndarray:
    up = _axis_vec(up_axis)
    fwd = _axis_vec(forward_axis)
    if abs(np.dot(up, fwd)) > 0.9:
        fwd = np.array([0.0, 0.0, 1.0]) if abs(up[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    right = np.cross(up, fwd)
    right /= max(1e-8, float(np.linalg.norm(right)))
    fwd = np.cross(right, up)
    # Maps source basis (right, up, fwd) -> target canonical (+X, +Y, +Z)
    return np.vstack([right, up, fwd]).astype(np.float64)


def _extract_merged_primitives_from_glb(glb_bytes: bytes) -> list[dict[str, Any]]:
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    mats = gltf.get("materials") or []
    scenes = gltf.get("scenes") or []

    def _node_local_mat(nd: dict[str, Any]) -> np.ndarray:
        if "matrix" in nd and len(nd["matrix"]) == 16:
            return np.asarray(nd["matrix"], dtype=np.float64).reshape(4, 4).T
        t = nd.get("translation") or [0.0, 0.0, 0.0]
        r = nd.get("rotation") or [0.0, 0.0, 0.0, 1.0]
        s = nd.get("scale") or [1.0, 1.0, 1.0]
        qx, qy, qz, qw = float(r[0]), float(r[1]), float(r[2]), float(r[3])
        rot3 = np.array([
            [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw), 2*(qx*qz + qy*qw)],
            [2*(qx*qy + qz*qw), 1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw)],
            [2*(qx*qz - qy*qw), 2*(qy*qz + qx*qw), 1 - 2*(qx*qx + qy*qy)],
        ], dtype=np.float64)
        mat4 = np.eye(4, dtype=np.float64)
        mat4[:3, :3] = rot3 @ np.diag([float(s[0]), float(s[1]), float(s[2])])
        mat4[:3, 3] = [float(t[0]), float(t[1]), float(t[2])]
        return mat4

    out_parts: list[dict[str, Any]] = []

    def _walk(node_idx: int, parent_mat: np.ndarray) -> None:
        nd = nodes[node_idx]
        cur_mat = parent_mat @ _node_local_mat(nd)
        if "mesh" in nd:
            ms = meshes[int(nd["mesh"])]
            for pr in ms.get("primitives") or []:
                attrs = pr.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                v_loc = _read_accessor_array(gltf, bin_blob, int(attrs["POSITION"])).astype(np.float64)
                v_w = (v_loc @ cur_mat[:3, :3].T) + cur_mat[:3, 3]
                if "NORMAL" in attrs:
                    n_loc = _read_accessor_array(gltf, bin_blob, int(attrs["NORMAL"])).astype(np.float64)
                    n_mat = np.linalg.inv(cur_mat[:3, :3]).T if abs(np.linalg.det(cur_mat[:3, :3])) > 1e-8 else np.eye(3)
                    n_w = n_loc @ n_mat.T
                    nl = np.linalg.norm(n_w, axis=1, keepdims=True)
                    n_w = np.where(nl > 1e-8, n_w / np.maximum(nl, 1e-8), np.array([0.0, 1.0, 0.0]))
                else:
                    n_w = None
                uvs = (
                    _read_accessor_array(gltf, bin_blob, int(attrs["TEXCOORD_0"])).astype(np.float32)
                    if "TEXCOORD_0" in attrs
                    else np.zeros((len(v_w), 2), dtype=np.float32)
                )
                if "indices" in pr:
                    tris = _read_accessor_array(gltf, bin_blob, int(pr["indices"])).astype(np.uint32).reshape(-1, 3)
                else:
                    tris = np.arange(len(v_w), dtype=np.uint32).reshape(-1, 3)
                if n_w is None:
                    n_w = _compute_smooth_normals(v_w.astype(np.float32), tris)
                mat_def = mats[int(pr["material"])] if "material" in pr and int(pr["material"]) < len(mats) else None
                out_parts.append(
                    {
                        "name": str((mat_def or {}).get("name") or ms.get("name") or "Surface"),
                        "verts": v_w.astype(np.float32),
                        "norms": n_w.astype(np.float32),
                        "uvs": uvs,
                        "tris": tris,
                        "material": mat_def,
                    }
                )
        for ch in nd.get("children") or []:
            _walk(int(ch), cur_mat)

    if scenes:
        roots = scenes[0].get("nodes") or []
        for r_idx in roots:
            _walk(int(r_idx), np.eye(4, dtype=np.float64))
    else:
        for i in range(len(nodes)):
            _walk(i, np.eye(4, dtype=np.float64))
    return out_parts


def process_and_optimize_glb(
    canonical_glb: bytes,
    *,
    name: str,
    unit_system: str = "meter",
    scale: float = 1.0,
    forward_axis: str = "+Z",
    up_axis: str = "+Y",
    pivot_mode: str = "center",
    preserve_materials: bool = True,
    preserve_textures: bool = True,
    repair_normals: bool = False,
    remove_duplicates: bool = False,
    simplify_ratio: float | None = None,
    compress_textures: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    """Transform, normalize, and optionally optimize a GLB model cleanly."""
    unit_factor = UNIT_SCALE_TO_METERS.get(unit_system, 1.0) * max(1e-4, float(scale))
    rot_mat = _build_orientation_matrix(forward_axis, up_axis)
    gltf, bin_blob = parse_glb_chunk_data(canonical_glb)

    # Fast-path when keeping embedded glTF textures/hierarchy untouched (just apply transform or compress textures)
    needs_geometry_rebuild = (
        not preserve_materials
        or not preserve_textures
        or repair_normals
        or remove_duplicates
        or (simplify_ratio is not None and simplify_ratio < 0.99)
    )

    if not needs_geometry_rebuild and preserve_textures and len(gltf.get("images") or []) > 0:
        # Transform baked vertices directly inside existing glTF structure so all PBR textures & hierarchy stay 100% intact
        parts_tmp = _extract_merged_primitives_from_glb(canonical_glb)
        all_v = np.vstack([p["verts"] for p in parts_tmp]) * unit_factor
        all_v = all_v @ rot_mat.T
        mn = all_v.min(axis=0)
        mx = all_v.max(axis=0)
        if pivot_mode == "center":
            offset = -(mn + mx) * 0.5
        elif pivot_mode == "bottom_center":
            offset = np.array([-(mn[0] + mx[0]) * 0.5, -mn[1], -(mn[2] + mx[2]) * 0.5])
        else:
            offset = np.zeros(3)

        new_gltf = json.loads(json.dumps(gltf))
        if compress_textures and new_gltf.get("images"):
            new_bin_parts = [bin_blob]
            cur_len = len(bin_blob)
            for im in new_gltf.get("images") or []:
                if "bufferView" in im:
                    bv = new_gltf["bufferViews"][int(im["bufferView"])]
                    off0 = int(bv.get("byteOffset", 0))
                    len0 = int(bv.get("byteLength", 0))
                    raw_img = bin_blob[off0 : off0 + len0]
                    try:
                        pil_im = Image.open(io.BytesIO(raw_img))
                        if max(pil_im.size) > 1024:
                            pil_im.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        pil_im.convert("RGBA" if pil_im.mode == "RGBA" else "RGB").save(buf, format="PNG", optimize=True)
                        comp_bytes = _pad4(buf.getvalue())
                        while cur_len % 4 != 0:
                            new_bin_parts.append(b"\x00")
                            cur_len += 1
                        bv["byteOffset"] = cur_len
                        bv["byteLength"] = len(buf.getvalue())
                        new_bin_parts.append(comp_bytes)
                        cur_len += len(comp_bytes)
                        im["mimeType"] = "image/png"
                    except Exception:
                        pass
            bin_blob = b"".join(new_bin_parts)
            new_gltf["buffers"] = [{"byteLength": len(bin_blob)}]

        # Wrap existing scene root nodes under a normalized transform node cleanly
        root_ids = list((new_gltf.get("scenes") or [{"nodes": []}])[0].get("nodes") or [])
        q_mat = np.eye(4)
        q_mat[:3, :3] = rot_mat * unit_factor
        q_mat[:3, 3] = offset
        wrapper_idx = len(new_gltf["nodes"])
        new_gltf.setdefault("nodes", []).append(
            {
                "name": name,
                "children": root_ids,
                "matrix": [round(float(x), 6) for x in q_mat.T.reshape(-1)],
            }
        )
        new_gltf["scenes"] = [{"nodes": [wrapper_idx]}]
        out_glb = _pack_glb_chunk(new_gltf, bin_blob)

        all_v_shifted = all_v + offset
        mn2 = all_v_shifted.min(axis=0)
        mx2 = all_v_shifted.max(axis=0)
        bounds = {
            "min": {"x": round(float(mn2[0]), 4), "y": round(float(mn2[1]), 4), "z": round(float(mn2[2]), 4)},
            "max": {"x": round(float(mx2[0]), 4), "y": round(float(mx2[1]), 4), "z": round(float(mx2[2]), 4)},
        }
        dims = {
            "width": round(float(mx2[0] - mn2[0]), 4),
            "height": round(float(mx2[1] - mn2[1]), 4),
            "depth": round(float(mx2[2] - mn2[2]), 4),
        }
        tris_cnt = sum(len(p["tris"]) for p in parts_tmp)
        mats = [str(m.get("name") or f"Material_{i + 1}") for i, m in enumerate(new_gltf.get("materials") or [])]
        return out_glb, {"bounds": bounds, "dimensions": dims, "triangleCount": int(tris_cnt), "materialSlots": mats}

    # Rebuild geometry cleanly with axis/unit/pivot & Open3D optimization
    parts = _extract_merged_primitives_from_glb(canonical_glb)
    all_v = np.vstack([p["verts"] for p in parts]) * unit_factor
    all_v = all_v @ rot_mat.T
    mn = all_v.min(axis=0)
    mx = all_v.max(axis=0)
    if pivot_mode == "center":
        offset = -(mn + mx) * 0.5
    elif pivot_mode == "bottom_center":
        offset = np.array([-(mn[0] + mx[0]) * 0.5, -mn[1], -(mn[2] + mx[2]) * 0.5])
    else:
        offset = np.zeros(3)

    transformed_parts: list[dict[str, Any]] = []
    for p in parts:
        v = (p["verts"].astype(np.float64) * unit_factor) @ rot_mat.T + offset
        n = p["norms"].astype(np.float64) @ rot_mat.T
        tris = p["tris"]
        uvs = p["uvs"]

        if remove_duplicates or (simplify_ratio is not None and simplify_ratio < 0.99) or repair_normals:
            o3m = o3d.geometry.TriangleMesh()
            o3m.vertices = o3d.utility.Vector3dVector(v)
            o3m.triangles = o3d.utility.Vector3iVector(tris)
            if remove_duplicates:
                o3m.remove_duplicated_vertices()
                o3m.remove_duplicated_triangles()
                o3m.remove_unreferenced_vertices()
            if simplify_ratio is not None and simplify_ratio < 0.99 and len(o3m.triangles) > 8:
                target_t = max(4, int(len(o3m.triangles) * float(simplify_ratio)))
                o3m = o3m.simplify_quadric_decimation(target_t)
            o3m.compute_vertex_normals()
            v = np.asarray(o3m.vertices, dtype=np.float32)
            tris = np.asarray(o3m.triangles, dtype=np.uint32)
            n = np.asarray(o3m.vertex_normals, dtype=np.float32)
            uvs = np.zeros((len(v), 2), dtype=np.float32)

        mat_def = copy_mat_clean(p.get("material"), preserve_materials=preserve_materials)
        transformed_parts.append(
            {
                "name": p["name"],
                "verts": v.astype(np.float32),
                "norms": n.astype(np.float32),
                "uvs": uvs,
                "tris": tris,
                "material": mat_def,
            }
        )

    out_glb = _encode_clean_glb(transformed_parts, root_name=name)
    all_v2 = np.vstack([p["verts"] for p in transformed_parts])
    mn2 = all_v2.min(axis=0)
    mx2 = all_v2.max(axis=0)
    bounds = {
        "min": {"x": round(float(mn2[0]), 4), "y": round(float(mn2[1]), 4), "z": round(float(mn2[2]), 4)},
        "max": {"x": round(float(mx2[0]), 4), "y": round(float(mx2[1]), 4), "z": round(float(mx2[2]), 4)},
    }
    dims = {
        "width": round(float(mx2[0] - mn2[0]), 4),
        "height": round(float(mx2[1] - mn2[1]), 4),
        "depth": round(float(mx2[2] - mn2[2]), 4),
    }
    tris_cnt = sum(len(p["tris"]) for p in transformed_parts)
    mat_slots = [str((p.get("material") or {}).get("name") or p["name"]) for p in transformed_parts]
    return out_glb, {"bounds": bounds, "dimensions": dims, "triangleCount": int(tris_cnt), "materialSlots": mat_slots}


def copy_mat_clean(mat: dict[str, Any] | None, *, preserve_materials: bool) -> dict[str, Any] | None:
    if not preserve_materials or not mat:
        return None
    out = json.loads(json.dumps(mat))
    pbr = out.get("pbrMetallicRoughness") or {}
    # Texture indices wouldn't match rebuilt single-mesh buffer unless copied
    pbr.pop("baseColorTexture", None)
    pbr.pop("metallicRoughnessTexture", None)
    out.pop("normalTexture", None)
    out.pop("occlusionTexture", None)
    out.pop("emissiveTexture", None)
    out["pbrMetallicRoughness"] = pbr
    return out


def export_glb_to_format(glb_bytes: bytes, fmt: str) -> tuple[bytes, str]:
    """Convert canonical GLB bytes into target export format (glb, gltf, obj, stl, ply)."""
    f = fmt.lower().strip()
    if f == "glb":
        return glb_bytes, "model/gltf-binary"

    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)

    if f == "gltf":
        embedded_gltf = json.loads(json.dumps(gltf))
        b64_bin = base64.b64encode(bin_blob).decode("ascii")
        embedded_gltf["buffers"] = [{"byteLength": len(bin_blob), "uri": f"data:application/octet-stream;base64,{b64_bin}"}]
        # Convert binary bufferView images cleanly into embedded data URIs so .gltf is 100% self-contained
        for im in embedded_gltf.get("images") or []:
            if "bufferView" in im:
                bv = embedded_gltf["bufferViews"][int(im["bufferView"])]
                off = int(bv.get("byteOffset", 0))
                ln = int(bv.get("byteLength", 0))
                mime = im.get("mimeType") or "image/png"
                im_b64 = base64.b64encode(bin_blob[off : off + ln]).decode("ascii")
                im.pop("bufferView", None)
                im["uri"] = f"data:{mime};base64,{im_b64}"
        return json.dumps(embedded_gltf, indent=2).encode("utf-8"), "model/gltf+json"

    parts = _extract_merged_primitives_from_glb(glb_bytes)
    if not parts:
        raise AppError("No exportable triangles found in geometry.", code="EMPTY_GEOMETRY", status_code=422)

    if f == "obj":
        lines = ["# Exported from STARK INTERFACE"]
        v_off = 1
        vt_off = 1
        vn_off = 1
        for idx, p in enumerate(parts):
            safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", p["name"]) or f"Part_{idx + 1}"
            lines.append(f"o {safe_name}")
            lines.append(f"usemtl {safe_name}")
            for vx, vy, vz in p["verts"]:
                lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
            for u, v in p["uvs"]:
                lines.append(f"vt {u:.6f} {v:.6f}")
            for nx, ny, nz in p["norms"]:
                lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
            for a, b, c in p["tris"]:
                ia, ib, ic = int(a), int(b), int(c)
                lines.append(
                    f"f {ia + v_off}/{ia + vt_off}/{ia + vn_off} "
                    f"{ib + v_off}/{ib + vt_off}/{ib + vn_off} "
                    f"{ic + v_off}/{ic + vt_off}/{ic + vn_off}"
                )
            v_off += len(p["verts"])
            vt_off += len(p["uvs"])
            vn_off += len(p["norms"])
        return ("\n".join(lines) + "\n").encode("utf-8"), "text/plain"

    if f == "stl":
        all_tris_v: list[np.ndarray] = []
        for p in parts:
            all_tris_v.append(p["verts"][p["tris"]])
        tri_verts = np.vstack(all_tris_v).astype(np.float32)  # (N, 3, 3)
        n_tris = len(tri_verts)
        buf = bytearray(84 + n_tris * 50)
        buf[:80] = b"STARK INTERFACE Binary STL Export".ljust(80, b"\x00")
        struct.pack_into("<I", buf, 80, n_tris)
        v0, v1, v2 = tri_verts[:, 0], tri_verts[:, 1], tri_verts[:, 2]
        fn = np.cross(v1 - v0, v2 - v0)
        fl = np.linalg.norm(fn, axis=1, keepdims=True)
        fn = np.where(fl > 1e-8, fn / np.maximum(fl, 1e-8), np.array([0.0, 1.0, 0.0], dtype=np.float32))
        rec_dtype = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        rec = np.zeros(n_tris, dtype=rec_dtype)
        rec["n"] = fn
        rec["v"] = tri_verts
        buf[84:] = rec.tobytes()
        return bytes(buf), "model/stl"

    if f == "ply":
        all_v: list[np.ndarray] = []
        all_n: list[np.ndarray] = []
        all_t: list[np.ndarray] = []
        v_cursor = 0
        for p in parts:
            all_v.append(p["verts"])
            all_n.append(p["norms"])
            all_t.append(p["tris"] + v_cursor)
            v_cursor += len(p["verts"])
        verts = np.vstack(all_v).astype(np.float64)
        norms = np.vstack(all_n).astype(np.float64)
        tris = np.vstack(all_t).astype(np.int32)
        mesh = o3d.geometry.TriangleMesh()
        mesh.vertices = o3d.utility.Vector3dVector(verts)
        mesh.vertex_normals = o3d.utility.Vector3dVector(norms)
        mesh.triangles = o3d.utility.Vector3iVector(tris)
        with tempfile.NamedTemporaryFile(suffix=".ply", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            o3d.io.write_triangle_mesh(tmp_path, mesh)
            with open(tmp_path, "rb") as fh:
                return fh.read(), "application/octet-stream"
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    raise AppError(f"Unsupported export format '{fmt}'. Supported: glb, gltf, obj, stl, ply.", code="UNSUPPORTED_EXPORT_FORMAT", status_code=400)
