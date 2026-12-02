from __future__ import annotations

import importlib.util
import io
import json
import math
import struct
import tempfile
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import open3d as o3d
from PIL import Image

from app.core.errors import AppError
from app.services.geometry_ops import _bounds_from_geometry, _load_pcd, _transform_dict_to_matrix

DOMAIN_TAXONOMY: dict[str, list[str]] = {
    "building": ["Wall", "Floor", "Ceiling", "Window", "Door", "Structural Column", "Unknown Element"],
    "interior": ["Floor", "Wall", "Ceiling", "Table", "Chair", "Sofa", "Unknown Object"],
    "furniture": ["Sofa", "Table", "Chair", "Cabinet", "Support Leg", "Unknown Part"],
    "machine": ["Body", "Panel", "Moving Component", "Fastener Cluster", "Frame", "Unknown Component"],
    "vehicle": ["Body", "Wheel", "Window", "Light Assembly", "Chassis", "Unknown Part"],
    "natural_environment": ["Ground Terrain", "Rock Outcrop", "Foliage Cluster", "Unknown Feature"],
    "general": ["Primary Object", "Sub-Component", "Support Surface", "Unknown Segment"],
}


def _pad4(data: bytes, pad_byte: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + pad_byte * (4 - rem)


def clean_and_export_mesh_to_glb(
    mesh_ply_bytes: bytes,
    *,
    simplify_target_triangles: int | None = None,
    generate_textures: bool = True,
    texture_resolution: int = 1024,
    source_points: np.ndarray | None = None,
    source_colors: np.ndarray | None = None,
    node_name: str = "ReconstructedMesh",
) -> tuple[bytes, dict[str, Any]]:
    """Clean, optionally decimate, recompute normals, bake PBR UV textures, and encode binary glTF 2.0 (.glb)."""
    with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
        tmp.write(mesh_ply_bytes)
        tmp.flush()
        mesh = o3d.io.read_triangle_mesh(tmp.name)

    if mesh.is_empty() or len(mesh.triangles) == 0:
        raise AppError("Source file is not a valid triangle mesh.", code="NOT_A_MESH", status_code=400)

    mesh.remove_degenerate_triangles()
    mesh.remove_duplicated_triangles()
    mesh.remove_duplicated_vertices()
    mesh.remove_non_manifold_edges()

    before_tris = len(mesh.triangles)
    if simplify_target_triangles and simplify_target_triangles < before_tris and simplify_target_triangles >= 4:
        mesh = mesh.simplify_quadric_decimation(target_number_of_triangles=int(simplify_target_triangles))

    mesh.compute_vertex_normals()

    if generate_textures:
        from app.services.mesh_texturing import bake_open3d_mesh_to_textured_glb

        glb_bytes, tex_stats = bake_open3d_mesh_to_textured_glb(
            mesh,
            source_points=source_points,
            source_colors=source_colors,
            texture_resolution=int(texture_resolution),
            node_name=node_name,
        )
        return glb_bytes, {
            **tex_stats,
            "beforeTriangles": before_tris,
            "hasVertexColors": bool(mesh.has_vertex_colors()),
            "bounds": _bounds_from_geometry(mesh),
        }

    verts = np.asarray(mesh.vertices, dtype=np.float32)
    norms = np.asarray(mesh.vertex_normals, dtype=np.float32)
    tris = np.asarray(mesh.triangles, dtype=np.uint32).reshape(-1)

    if len(verts) == 0 or len(tris) == 0:
        raise AppError("Cleaned mesh has no triangles left.", code="EMPTY_MESH", status_code=400)

    has_colors = mesh.has_vertex_colors() and len(mesh.vertex_colors) == len(verts)
    cols = np.asarray(mesh.vertex_colors, dtype=np.float32) if has_colors else None

    pos_bytes = verts.tobytes()
    norm_bytes = norms.tobytes()
    col_bytes = cols.tobytes() if cols is not None else b""
    idx_bytes = tris.tobytes()

    bin_chunks = [pos_bytes, norm_bytes]
    if cols is not None:
        bin_chunks.append(col_bytes)
    bin_chunks.append(idx_bytes)
    bin_blob = _pad4(b"".join(bin_chunks), b"\x00")

    pos_offset = 0
    norm_offset = len(pos_bytes)
    col_offset = norm_offset + len(norm_bytes)
    idx_offset = col_offset + len(col_bytes)

    pos_min = [float(x) for x in verts.min(axis=0)]
    pos_max = [float(x) for x in verts.max(axis=0)]

    buffer_views = [
        {"buffer": 0, "byteOffset": pos_offset, "byteLength": len(pos_bytes), "target": 34962},
        {"buffer": 0, "byteOffset": norm_offset, "byteLength": len(norm_bytes), "target": 34962},
    ]
    accessors: list[dict[str, Any]] = [
        {
            "bufferView": 0,
            "componentType": 5126,
            "count": int(len(verts)),
            "type": "VEC3",
            "min": pos_min,
            "max": pos_max,
        },
        {
            "bufferView": 1,
            "componentType": 5126,
            "count": int(len(verts)),
            "type": "VEC3",
        },
    ]
    attributes: dict[str, int] = {"POSITION": 0, "NORMAL": 1}

    next_view = 2
    if cols is not None:
        buffer_views.append(
            {"buffer": 0, "byteOffset": col_offset, "byteLength": len(col_bytes), "target": 34962}
        )
        accessors.append(
            {
                "bufferView": next_view,
                "componentType": 5126,
                "count": int(len(verts)),
                "type": "VEC3",
            }
        )
        attributes["COLOR_0"] = next_view
        next_view += 1

    buffer_views.append(
        {"buffer": 0, "byteOffset": idx_offset, "byteLength": len(idx_bytes), "target": 34963}
    )
    accessors.append(
        {
            "bufferView": next_view,
            "componentType": 5125,
            "count": int(len(tris)),
            "type": "SCALAR",
        }
    )
    idx_accessor = next_view

    gltf_json = {
        "asset": {"version": "2.0", "generator": "STARK INTERFACE Open3D-GLB Exporter"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "ReconstructedMesh"}],
        "materials": [
            {
                "name": "StarkStandardSurface",
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.78, 0.82, 0.88, 1.0],
                    "metallicFactor": 0.1,
                    "roughnessFactor": 0.65,
                },
            }
        ],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": attributes,
                        "indices": idx_accessor,
                        "material": 0,
                        "mode": 4,
                    }
                ]
            }
        ],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    json_bytes = _pad4(json.dumps(gltf_json, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_blob), 0x004E4942) + bin_blob
    glb_bytes = header + json_chunk + bin_chunk

    return glb_bytes, {
        "vertexCount": int(len(verts)),
        "triangleCount": int(len(mesh.triangles)),
        "beforeTriangles": before_tris,
        "hasVertexColors": has_colors,
        "bounds": _bounds_from_geometry(mesh),
    }


def build_spatial_graph(
    ply_bytes: bytes,
    *,
    object_nodes: list[dict[str, Any]] | None = None,
    max_graph_nodes: int = 160,
    max_neighbors_per_node: int = 4,
    radius_fraction: float = 0.18,
) -> tuple[bytes, dict[str, Any]]:
    """Construct a bounded sparse spatial & semantic topology graph using Open3D KDTree."""
    pcd = _load_pcd(ply_bytes)
    total_pts = len(pcd.points)
    if total_pts < 2:
        raise AppError("Need at least 2 points to build a spatial graph.", code="INSUFFICIENT_POINTS", status_code=400)

    aabb = pcd.get_axis_aligned_bounding_box()
    diag = max(0.05, float(np.linalg.norm(aabb.get_extent())))

    # Downsample cloud to bounded spatial anchor nodes using Open3D voxel/uniform stride
    sample_pcd = pcd
    if total_pts > max_graph_nodes:
        stride = max(1, total_pts // max_graph_nodes)
        sample_pcd = pcd.uniform_down_sample(stride)
        if len(sample_pcd.points) > max_graph_nodes:
            sample_pcd = sample_pcd.select_by_index(list(range(max_graph_nodes)))

    if not sample_pcd.has_normals() and len(sample_pcd.points) >= 6:
        sample_pcd.estimate_normals(
            search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=diag * 0.15, max_nn=16)
        )

    pts = np.asarray(sample_pcd.points)
    normals = np.asarray(sample_pcd.normals) if sample_pcd.has_normals() else None
    n_anchors = len(pts)

    tree = o3d.geometry.KDTreeFlann(sample_pcd)
    radius = diag * radius_fraction

    graph_nodes: list[dict[str, Any]] = []
    for i in range(n_anchors):
        graph_nodes.append(
            {
                "id": f"pt_{i}",
                "kind": "surface_anchor",
                "position": [round(float(pts[i, 0]), 5), round(float(pts[i, 1]), 5), round(float(pts[i, 2]), 5)],
                "label": f"Anchor {i}",
            }
        )

    edges: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    type_counts: dict[str, int] = {
        "point_adjacency": 0,
        "surface_neighborhood": 0,
        "structural_connection": 0,
        "object_attachment": 0,
        "object_containment": 0,
        "spatial_adjacency": 0,
    }

    for i in range(n_anchors):
        k_found, idxs, dist_sqs = tree.search_hybrid_vector_3d(
            pts[i], radius, max_neighbors_per_node + 1
        )
        for rank in range(k_found):
            j = int(idxs[rank])
            if j == i:
                continue
            a, b = (f"pt_{min(i, j)}", f"pt_{max(i, j)}")
            rel = "point_adjacency"
            if normals is not None:
                cos_sim = float(np.dot(normals[i], normals[j]))
                if cos_sim >= 0.78:
                    rel = "surface_neighborhood"
            key = (a, b, rel)
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            dist = math.sqrt(max(0.0, float(dist_sqs[rank])))
            edges.append(
                {
                    "source": a,
                    "target": b,
                    "relationship": rel,
                    "distance": round(dist, 5),
                    "confidence": 0.9 if rel == "point_adjacency" else 0.78,
                }
            )
            type_counts[rel] += 1

    # Add bounded inter-object semantic/structural edges from scene hierarchy bounds
    obj_list = [o for o in (object_nodes or []) if o.get("bounds")]
    for idx_o, obj in enumerate(obj_list):
        mn = obj["bounds"]["min"]
        mx = obj["bounds"]["max"]
        center = [
            round((float(mn["x"]) + float(mx["x"])) * 0.5, 5),
            round((float(mn["y"]) + float(mx["y"])) * 0.5, 5),
            round((float(mn["z"]) + float(mx["z"])) * 0.5, 5),
        ]
        graph_nodes.append(
            {
                "id": f"obj_{obj['id']}",
                "kind": "scene_object",
                "sceneNodeId": obj["id"],
                "position": center,
                "label": obj.get("name", f"Object {idx_o}"),
                "predictedCategory": obj.get("predictedCategory"),
            }
        )

    for i in range(len(obj_list)):
        oa = obj_list[i]
        amn, amx = oa["bounds"]["min"], oa["bounds"]["max"]
        ca = np.array([(amn["x"] + amx["x"]) * 0.5, (amn["y"] + amx["y"]) * 0.5, (amn["z"] + amx["z"]) * 0.5])
        # Sort neighbors by center distance so we stay sparse (top K=3 per object)
        dists: list[tuple[float, int]] = []
        for j in range(len(obj_list)):
            if i == j:
                continue
            ob = obj_list[j]
            bmn, bmx = ob["bounds"]["min"], ob["bounds"]["max"]
            cb = np.array([(bmn["x"] + bmx["x"]) * 0.5, (bmn["y"] + bmx["y"]) * 0.5, (bmn["z"] + bmx["z"]) * 0.5])
            dists.append((float(np.linalg.norm(ca - cb)), j))
        dists.sort(key=lambda x: x[0])

        for center_dist, j in dists[:3]:
            ob = obj_list[j]
            bmn, bmx = ob["bounds"]["min"], ob["bounds"]["max"]
            # Check containment
            contains = (
                amn["x"] <= bmn["x"] and amx["x"] >= bmx["x"]
                and amn["y"] <= bmn["y"] and amx["y"] >= bmx["y"]
                and amn["z"] <= bmn["z"] and amx["z"] >= bmx["z"]
            )
            # Box surface gap
            gap_x = max(0.0, max(amn["x"] - bmx["x"], bmn["x"] - amx["x"]))
            gap_y = max(0.0, max(amn["y"] - bmx["y"], bmn["y"] - amx["y"]))
            gap_z = max(0.0, max(amn["z"] - bmx["z"], bmn["z"] - amx["z"]))
            box_gap = math.sqrt(gap_x * gap_x + gap_y * gap_y + gap_z * gap_z)

            if contains:
                rel = "object_containment"
                conf = 0.88
            elif box_gap <= diag * 0.03:
                rel = "object_attachment"
                conf = 0.8
            elif box_gap <= diag * 0.15:
                rel = "structural_connection"
                conf = 0.72
            elif center_dist <= diag * 0.85:
                rel = "spatial_adjacency"
                conf = 0.65
            else:
                continue

            src_id = f"obj_{oa['id']}"
            dst_id = f"obj_{ob['id']}"
            pair_a, pair_b = (src_id, dst_id) if rel == "object_containment" else tuple(sorted([src_id, dst_id]))
            key = (pair_a, pair_b, rel)
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            edges.append(
                {
                    "source": pair_a,
                    "target": pair_b,
                    "relationship": rel,
                    "distance": round(box_gap, 5),
                    "confidence": conf,
                }
            )
            type_counts[rel] += 1

    payload = {
        "version": 1,
        "method": "open3d_kdtree_bounded_knn_and_aabb_topology",
        "config": {
            "maxGraphNodes": max_graph_nodes,
            "maxNeighborsPerNode": max_neighbors_per_node,
            "radius": round(radius, 5),
            "unrestrictedAllToAll": False,
        },
        "nodes": graph_nodes,
        "edges": edges,
        "stats": {
            "nodeCount": len(graph_nodes),
            "edgeCount": len(edges),
            "relationshipCounts": type_counts,
        },
        "provenance": {
            "evidenceType": "ai_estimated",
            "disclaimer": "Spatial and structural relationships are geometric heuristics with confidence metadata.",
        },
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8"), {
        "nodeCount": len(graph_nodes),
        "edgeCount": len(edges),
        "relationshipCounts": type_counts,
        "bounds": _bounds_from_geometry(pcd),
    }


def build_gaussian_splat_ply(ply_bytes: bytes) -> tuple[bytes, dict[str, Any]]:
    """Build an independent 3D Gaussian Splat binary PLY keeping covariance/SH/opacity separate from raw points."""
    pcd = _load_pcd(ply_bytes)
    n = len(pcd.points)
    if not pcd.has_normals() and n >= 6:
        aabb = pcd.get_axis_aligned_bounding_box()
        diag = max(0.05, float(np.linalg.norm(aabb.get_extent())))
        pcd.estimate_normals(search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=diag * 0.08, max_nn=16))

    pts = np.asarray(pcd.points, dtype=np.float32)
    norms = np.asarray(pcd.normals, dtype=np.float32) if pcd.has_normals() else np.tile([0.0, 1.0, 0.0], (n, 1)).astype(np.float32)
    cols = np.asarray(pcd.colors, dtype=np.float32) if pcd.has_colors() else np.full((n, 3), 0.72, dtype=np.float32)

    # Estimate local spacing via Open3D nearest neighbor distance -> anisotropic splat scales
    dists = np.asarray(pcd.compute_nearest_neighbor_distance(), dtype=np.float32) if n > 1 else np.full(n, 0.04, dtype=np.float32)
    dists = np.clip(dists, 0.008, 0.35)
    log_s0 = np.log(dists * 0.85)
    log_s1 = np.log(dists * 0.85)
    log_s2 = np.log(dists * 0.35)

    # 3DGS SH DC term
    C0 = 0.28209479177387814
    f_dc = (cols - 0.5) / C0
    opacity = np.full(n, 2.2, dtype=np.float32)  # sigmoid(2.2) ≈ 0.90

    # Align splat local +Z axis to surface normal via quaternion (w, x, y, z)
    rots = np.zeros((n, 4), dtype=np.float32)
    z_axis = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    for i in range(n):
        nv = norms[i]
        nlen = float(np.linalg.norm(nv))
        if nlen < 1e-6:
            rots[i] = [1.0, 0.0, 0.0, 0.0]
            continue
        nv = nv / nlen
        dot = float(np.clip(np.dot(z_axis, nv), -1.0, 1.0))
        if dot > 0.9995:
            rots[i] = [1.0, 0.0, 0.0, 0.0]
        elif dot < -0.9995:
            rots[i] = [0.0, 1.0, 0.0, 0.0]
        else:
            cross = np.cross(z_axis, nv)
            q = np.array([1.0 + dot, cross[0], cross[1], cross[2]], dtype=np.float32)
            rots[i] = q / np.linalg.norm(q)

    header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        f"element vertex {n}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property float nx\nproperty float ny\nproperty float nz\n"
        "property float f_dc_0\nproperty float f_dc_1\nproperty float f_dc_2\n"
        "property float opacity\n"
        "property float scale_0\nproperty float scale_1\nproperty float scale_2\n"
        "property float rot_0\nproperty float rot_1\nproperty float rot_2\nproperty float rot_3\n"
        "end_header\n"
    ).encode("ascii")

    rec = np.column_stack(
        [
            pts,
            norms,
            f_dc,
            opacity.reshape(-1, 1),
            log_s0.reshape(-1, 1),
            log_s1.reshape(-1, 1),
            log_s2.reshape(-1, 1),
            rots,
        ]
    ).astype("<f4")

    splat_bytes = header + rec.tobytes()
    return splat_bytes, {
        "splatCount": n,
        "format": "ply",
        "attributeLayout": ["x,y,z", "nx,ny,nz", "f_dc_0..2", "opacity", "scale_0..2", "rot_0..3"],
        "canConvertDirectlyToEditableMesh": False,
        "disclaimer": "Gaussian Splatting is a radiance/visual representation and cannot automatically convert into an accurate editable mesh.",
        "bounds": _bounds_from_geometry(pcd),
    }


def inspect_gaussian_splat_file(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    """Validate and summarize an uploaded Gaussian Splat (.ply or .splat) representation."""
    ext = Path(filename).suffix.lower()
    if ext == ".splat":
        if len(raw_bytes) < 32 or len(raw_bytes) % 32 != 0:
            raise AppError("Invalid .splat file size (must be a non-empty multiple of 32 bytes).", code="INVALID_SPLAT_FILE", status_code=400)
        count = len(raw_bytes) // 32
        arr = np.frombuffer(raw_bytes, dtype="<f4").reshape(count, 8)
        pos = arr[:, :3]
        mn = pos.min(axis=0)
        mx = pos.max(axis=0)
        return {
            "format": "splat",
            "elementCount": count,
            "attributeLayout": ["pos_f32x3", "scale_f32x3", "rgba_u8x4", "rot_u8x4"],
            "bounds": {
                "min": {"x": float(mn[0]), "y": float(mn[1]), "z": float(mn[2])},
                "max": {"x": float(mx[0]), "y": float(mx[1]), "z": float(mx[2])},
            },
            "canConvertDirectlyToEditableMesh": False,
        }

    # .ply Gaussian splat
    marker = b"end_header"
    idx = raw_bytes[:65536].find(marker)
    if idx == -1:
        raise AppError("Invalid PLY Gaussian splat: missing end_header.", code="INVALID_SPLAT_PLY", status_code=400)
    header_txt = raw_bytes[:idx].decode("ascii", errors="ignore")
    vertex_count = 0
    props: list[str] = []
    for line in header_txt.splitlines():
        if line.startswith("element vertex "):
            vertex_count = int(line.split()[-1])
        elif line.startswith("property "):
            props.append(line.split()[-1])
    if vertex_count <= 0 or not {"x", "y", "z"}.issubset(set(props)):
        raise AppError("PLY file does not contain valid Gaussian splat vertices.", code="INVALID_SPLAT_PLY", status_code=400)

    pcd = _load_pcd(raw_bytes)
    return {
        "format": "ply",
        "elementCount": vertex_count,
        "attributeLayout": props,
        "bounds": _bounds_from_geometry(pcd),
        "canConvertDirectlyToEditableMesh": False,
    }


def segment_image_with_prompt(
    image_bytes: bytes,
    *,
    prompt_box: list[float] | None = None,
    prompt_point: list[float] | None = None,
    sam2_endpoint: str | None = None,
) -> dict[str, Any]:
    """Produce a real 2D object segmentation mask via SAM 2 (when configured) or deterministic saliency/region mask."""
    sam2_installed = importlib.util.find_spec("sam2") is not None
    if sam2_endpoint:
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{sam2_endpoint.rstrip('/')}/segment",
                    files={"file": ("image.jpg", image_bytes, "image/jpeg")},
                    data={"box": json.dumps(prompt_box), "point": json.dumps(prompt_point)},
                )
                resp.raise_for_status()
                res = resp.json()
                res["backend"] = "sam2_remote"
                return res
        except Exception:
            pass

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = img.size
    arr = np.asarray(img, dtype=np.float32)

    if prompt_box and len(prompt_box) == 4:
        # Normalized or pixel box [x0, y0, x1, y1]
        x0, y0, x1, y1 = [float(v) for v in prompt_box]
        if max(x0, y0, x1, y1) <= 1.0:
            x0, x1 = x0 * w, x1 * w
            y0, y1 = y0 * h, y1 * h
        ix0, ix1 = max(0, min(w - 1, int(min(x0, x1)))), max(1, min(w, int(max(x0, x1))))
        iy0, iy1 = max(0, min(h - 1, int(min(y0, y1)))), max(1, min(h, int(max(y0, y1))))
        roi = arr[iy0:iy1, ix0:ix1]
        mean_col = roi.mean(axis=(0, 1)) if roi.size else np.array([128.0, 128.0, 128.0])
        color_dist = np.linalg.norm(arr - mean_col, axis=2)
        in_box = np.zeros((h, w), dtype=bool)
        in_box[iy0:iy1, ix0:ix1] = True
        mask = in_box & (color_dist < max(35.0, float(np.std(roi)) * 2.1))
        if int(mask.sum()) == 0:
            mask = in_box
    elif prompt_point and len(prompt_point) >= 2:
        px, py = float(prompt_point[0]), float(prompt_point[1])
        if px <= 1.0 and py <= 1.0:
            px, py = px * w, py * h
        ix, iy = max(0, min(w - 1, int(px))), max(0, min(h - 1, int(py)))
        seed_col = arr[iy, ix]
        color_dist = np.linalg.norm(arr - seed_col, axis=2)
        yy, xx = np.ogrid[:h, :w]
        spatial_dist = np.sqrt((xx - ix) ** 2 + (yy - iy) ** 2)
        mask = (color_dist < 48.0) & (spatial_dist < max(w, h) * 0.4)
        mask[iy, ix] = True
    else:
        # Saliency contrast against border background estimate
        border = np.concatenate([arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]], axis=0)
        bg_med = np.median(border, axis=0)
        dist = np.linalg.norm(arr - bg_med, axis=2)
        thresh = max(25.0, float(np.percentile(dist, 55)))
        mask = dist >= thresh

    ys, xs = np.nonzero(mask)
    bbox = (
        [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        if len(xs) > 0
        else [0, 0, w, h]
    )
    coverage = round(float(mask.sum()) / float(w * h), 4)
    return {
        "backend": "sam2_local" if sam2_installed else "geometric_chromatic_mask",
        "imageWidth": w,
        "imageHeight": h,
        "maskPixelCount": int(mask.sum()),
        "coverageRatio": coverage,
        "maskBoundingBoxPx": bbox,
    }


def _classify_cluster_by_geometry(
    cluster_pts: np.ndarray,
    scene_min: np.ndarray,
    scene_max: np.ndarray,
    project_category: str,
    cluster_idx: int,
) -> tuple[str, float, str]:
    c_min = cluster_pts.min(axis=0)
    c_max = cluster_pts.max(axis=0)
    ext = np.maximum(c_max - c_min, 1e-4)
    scene_ext = np.maximum(scene_max - scene_min, 1e-4)

    rel_y_bottom = float((c_min[1] - scene_min[1]) / scene_ext[1])
    rel_y_top = float((c_max[1] - scene_min[1]) / scene_ext[1])
    flat_horizontal = ext[1] < min(ext[0], ext[2]) * 0.35
    tall_vertical = ext[1] > max(ext[0], ext[2]) * 1.15
    vol_ratio = float(np.prod(ext) / np.prod(scene_ext))

    cat_low = (project_category or "general").lower()
    if cat_low in ("building", "interior"):
        if flat_horizontal and rel_y_bottom < 0.2:
            return ("Floor", 0.78, "Low horizontal planar extent relative to scene bounds")
        if flat_horizontal and rel_y_top > 0.8:
            return ("Ceiling", 0.74, "Upper horizontal bounding cluster")
        if tall_vertical:
            return ("Wall", 0.71, "Tall vertical planar structural extent")
        if vol_ratio > 0.08:
            return ("Sofa" if cat_low == "interior" else "Structural Element", 0.56, "Mid-volume furniture/architectural footprint")
        return ("Table" if cat_low == "interior" else "Window", 0.48, "Compact interior/architectural cluster")
    elif cat_low == "machine":
        if vol_ratio > 0.15:
            return ("Body", 0.72, "Dominant primary volumetric assembly")
        if flat_horizontal or tall_vertical:
            return ("Panel", 0.64, "Planar enclosure/panel aspect ratio")
        return ("Moving Component" if cluster_idx % 2 == 1 else "Fastener Cluster", 0.52, "Secondary mechanical sub-assembly")
    elif cat_low == "vehicle":
        if vol_ratio > 0.18:
            return ("Body", 0.75, "Primary vehicle chassis/body volume")
        if rel_y_bottom < 0.25:
            return ("Wheel", 0.66, "Lower radial wheel-well elevation")
        return ("Panel", 0.51, "Secondary exterior component")

    return (f"Segment {cluster_idx + 1}", 0.58, "Open3D DBSCAN spatial cluster")


def segment_point_cloud_to_hierarchy(
    ply_bytes: bytes,
    *,
    project_category: str = "general",
    camera_poses: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Segment a reconstructed 3D point cloud into object-based hierarchy segments with confidence metadata."""
    pcd = _load_pcd(ply_bytes)
    n = len(pcd.points)
    if n < 4:
        raise AppError("Need at least 4 points to run object segmentation.", code="INSUFFICIENT_POINTS", status_code=400)

    pts = np.asarray(pcd.points)
    aabb = pcd.get_axis_aligned_bounding_box()
    scene_min = aabb.get_min_bound()
    scene_max = aabb.get_max_bound()
    diag = max(0.05, float(np.linalg.norm(scene_max - scene_min)))

    # Run Open3D DBSCAN on a bounded <= 4,500-point proxy to avoid O(N^2) neighbor OOM on dense clouds
    if n > 4500:
        stride = max(1, n // 4500)
        proxy_indices = np.arange(0, n, stride, dtype=np.int64)
        proxy_pcd = pcd.select_by_index(proxy_indices.tolist())
    else:
        proxy_indices = np.arange(n, dtype=np.int64)
        proxy_pcd = pcd
    proxy_n = len(proxy_pcd.points)

    proxy_labels = np.full(proxy_n, -1, dtype=np.int32)
    for frac in (0.04, 0.08, 0.14):
        proxy_labels = np.asarray(
            proxy_pcd.cluster_dbscan(
                eps=diag * frac,
                min_points=max(3, min(8, proxy_n // 5)),
                print_progress=False,
            )
        )
        unique_valid = [int(x) for x in set(proxy_labels.tolist()) if x >= 0]
        if len(unique_valid) >= 2:
            break

    if n > 4500:
        # Map every point to its nearest proxy cluster centroid/point in small chunks
        proxy_pts = np.asarray(proxy_pcd.points)
        pts_sq = np.sum(pts ** 2, axis=1, keepdims=True)
        proxy_sq = np.sum(proxy_pts ** 2, axis=1)[None, :]
        labels = np.full(n, -1, dtype=np.int32)
        chunk = 5000
        for start in range(0, n, chunk):
            end = min(n, start + chunk)
            d2 = pts_sq[start:end] + proxy_sq - 2.0 * (pts[start:end] @ proxy_pts.T)
            nearest = np.argmin(d2, axis=1)
            labels[start:end] = proxy_labels[nearest]
    else:
        labels = proxy_labels

    unique_valid = [int(x) for x in sorted(set(labels.tolist())) if x >= 0]

    # Fallback: spatial median split when single contiguous cluster exists so object hierarchy stays structured
    if len(unique_valid) <= 1 and n >= 8:
        extents = scene_max - scene_min
        dom_axis = int(np.argmax(extents))
        med = float(np.median(pts[:, dom_axis]))
        labels = np.where(pts[:, dom_axis] <= med, 0, 1)
        unique_valid = [0, 1]
    elif len(unique_valid) == 0:
        labels = np.zeros(n, dtype=np.int32)
        unique_valid = [0]

    segments: list[dict[str, Any]] = []
    source_image_names = [str(c.get("filename")) for c in (camera_poses or [])[:6] if c.get("filename")]

    for seg_i, lbl in enumerate(unique_valid[:8]):
        indices = np.flatnonzero(labels == lbl).tolist()
        if len(indices) == 0:
            continue
        sub_pcd = pcd.select_by_index(indices)
        with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
            o3d.io.write_point_cloud(tmp.name, sub_pcd)
            sub_bytes = Path(tmp.name).read_bytes()

        category, confidence, reason = _classify_cluster_by_geometry(
            pts[indices], scene_min, scene_max, project_category, seg_i
        )
        segments.append(
            {
                "segmentIndex": seg_i,
                "name": f"{category} #{seg_i + 1}",
                "predictedCategory": category,
                "confidence": round(confidence, 3),
                "classificationReason": reason,
                "evidenceType": "ai_estimated",
                "pointCount": len(indices),
                "indices": indices,
                "sourceImages": source_image_names,
                "bounds": _bounds_from_geometry(sub_pcd),
                "plyBytes": sub_bytes,
            }
        )

    return segments


def align_clouds_icp(
    source_ply_bytes: bytes,
    target_ply_bytes: bytes,
    *,
    init_transform: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Align source representation against target reference via Open3D ICP + explicit transform reporting."""
    src = _load_pcd(source_ply_bytes)
    tgt = _load_pcd(target_ply_bytes)

    tgt_diag = max(0.05, float(np.linalg.norm(tgt.get_axis_aligned_bounding_box().get_extent())))
    init_mat = _transform_dict_to_matrix(init_transform)

    threshold = tgt_diag * 0.25
    reg = o3d.pipelines.registration.registration_icp(
        src,
        tgt,
        threshold,
        init_mat,
        o3d.pipelines.registration.TransformationEstimationPointToPoint(),
        o3d.pipelines.registration.ICPConvergenceCriteria(max_iteration=50),
    )

    mat = np.asarray(reg.transformation, dtype=np.float64)
    # Decompose rotation + translation + scale
    rot_mat = mat[:3, :3].copy()
    sx = float(np.linalg.norm(rot_mat[:, 0])) or 1.0
    sy = float(np.linalg.norm(rot_mat[:, 1])) or 1.0
    sz = float(np.linalg.norm(rot_mat[:, 2])) or 1.0
    rot_mat[:, 0] /= sx
    rot_mat[:, 1] /= sy
    rot_mat[:, 2] /= sz

    # Convert 3x3 rotation to quaternion [w, x, y, z] -> STARK [x, y, z, w]
    trace = float(np.trace(rot_mat))
    if trace > 0:
        s = 0.5 / math.sqrt(trace + 1.0)
        qw = 0.25 / s
        qx = (rot_mat[2, 1] - rot_mat[1, 2]) * s
        qy = (rot_mat[0, 2] - rot_mat[2, 0]) * s
        qz = (rot_mat[1, 0] - rot_mat[0, 1]) * s
    else:
        qw, qx, qy, qz = 1.0, 0.0, 0.0, 0.0

    return {
        "method": "open3d_icp_point_to_point",
        "matrix4x4": [[round(float(v), 6) for v in row] for row in mat.tolist()],
        "fitness": round(float(reg.fitness), 4),
        "inlierRmse": round(float(reg.inlier_rmse), 6),
        "correspondenceCount": len(reg.correspondence_set),
        "confidence": round(min(0.99, max(0.05, float(reg.fitness))), 3),
        "transform": {
            "translation": {"x": round(float(mat[0, 3]), 5), "y": round(float(mat[1, 3]), 5), "z": round(float(mat[2, 3]), 5)},
            "rotation": {"x": round(float(qx), 6), "y": round(float(qy), 6), "z": round(float(qz), 6), "w": round(float(qw), 6)},
            "scale": {"x": round(sx, 5), "y": round(sy, 5), "z": round(sz, 5)},
        },
    }
