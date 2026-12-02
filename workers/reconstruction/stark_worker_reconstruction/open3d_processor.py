from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import open3d as o3d
from stark_shared_types import (
    BoundingBox3D,
    ReconstructionSettings,
    ScaleMetadata,
    Vector3,
)


@dataclass
class Open3DPostProcessResult:
    raw_point_count: int
    processed_point_count: int
    statistical_removed: int
    radius_removed: int
    voxel_downsampled_from: int | None
    voxel_downsampled_to: int | None
    mesh_vertex_count: int
    mesh_triangle_count: int
    bounds: BoundingBox3D | None
    scale_metadata: ScaleMetadata
    processed_ply_path: Path
    mesh_ply_path: Path | None
    mesh_glb_path: Path | None
    spatial_graph_json_path: Path | None
    gaussian_splat_ply_path: Path | None
    warnings: list[str]
    texture_stats: dict[str, Any] = field(default_factory=dict)
    extracted_components: list[dict[str, Any]] = field(default_factory=list)


def post_process_point_cloud(
    *,
    raw_ply_path: Path,
    output_dir: Path,
    settings: ReconstructionSettings,
    camera_views: list[dict[str, Any]] | None = None,
) -> Open3DPostProcessResult:
    """Load unmodified COLMAP PLY in Open3D, filter, normalize coordinates, and optionally mesh."""
    warnings: list[str] = []
    pcd = o3d.io.read_point_cloud(str(raw_ply_path))
    raw_count = len(pcd.points)

    if raw_count == 0:
        raise ValueError("COLMAP produced an empty point cloud with 0 points.")

    # COLMAP (+X right, +Y down, +Z forward) -> STARK canonical (+X right, +Y up, -Z forward)
    colmap_to_stark = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, -1.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    pcd.transform(colmap_to_stark)

    # Scale handling (arbitrary vs reference distance vs known metric)
    scale_factor = 1.0
    if settings.scale_mode == "arbitrary":
        scale_status = "arbitrary"
        scale_notes = (
            "Structure-from-Motion reconstruction scale is arbitrary (up to an unknown global scale factor). "
            "No synthetic metric measurements were invented."
        )
    elif settings.scale_mode == "known_metric":
        scale_status = "calibrated_metric"
        scale_notes = "Scale treated as calibrated metric (1.0 world unit = 1.0 m)."
    else:
        # reference_distance
        if settings.reference_distance_meters and settings.reference_distance_meters > 0:
            bbox = pcd.get_axis_aligned_bounding_box()
            extents = bbox.get_extent()
            max_extent = float(np.max(extents)) if len(extents) == 3 else 0.0
            if max_extent > 1e-6:
                scale_factor = float(settings.reference_distance_meters) / max_extent
                pcd.scale(scale_factor, center=(0.0, 0.0, 0.0))
                scale_status = "reference_scaled"
                scale_notes = (
                    f"Uniformly scaled bounding-box span to reference distance "
                    f"{settings.reference_distance_meters} m (factor={scale_factor:.5f})."
                )
            else:
                scale_status = "arbitrary"
                scale_notes = "Point cloud extent too small for reference scaling; kept arbitrary scale."
                warnings.append(scale_notes)
        else:
            scale_status = "arbitrary"
            scale_notes = "Reference distance mode selected without a distance value; kept arbitrary scale."
            warnings.append(scale_notes)

    canonical_transform = np.diag([scale_factor, scale_factor, scale_factor, 1.0]) @ colmap_to_stark
    scale_metadata = ScaleMetadata(
        mode=settings.scale_mode,
        status=scale_status,  # type: ignore[arg-type]
        scaleFactor=round(scale_factor, 6),
        referenceDistanceMeters=settings.reference_distance_meters,
        originalCoordinateFrame="colmap_right_handed_y_down_z_forward",
        canonicalCoordinateFrame="stark_right_handed_y_up_neg_z_forward_meters",
        reconstructionTransformMatrix=colmap_to_stark.tolist(),
        canonicalTransformMatrix=canonical_transform.tolist(),
        notes=scale_notes,
    )

    # Transform COLMAP-frame camera views into STARK canonical coordinates so texture baking & normal orientation align
    M_c2s = colmap_to_stark[:3, :3]
    stark_camera_views: list[dict[str, Any]] = []
    if camera_views:
        for view in camera_views:
            v_copy = dict(view)
            R_c = view.get("rotationMatrix")
            cc_c = view.get("cameraCenterVec")
            if R_c is not None:
                v_copy["rotationMatrix"] = (np.asarray(R_c, dtype=np.float64) @ M_c2s.T) / max(scale_factor, 1e-6)
            if cc_c is not None:
                v_copy["cameraCenterVec"] = (M_c2s @ np.asarray(cc_c, dtype=np.float64)) * scale_factor
            stark_camera_views.append(v_copy)

    # 1. Statistical outlier removal
    stat_removed = 0
    if (
        settings.enable_statistical_outlier_removal
        and len(pcd.points) >= settings.statistical_nb_neighbors
    ):
        before = len(pcd.points)
        filtered_pcd, _ = pcd.remove_statistical_outlier(
            nb_neighbors=settings.statistical_nb_neighbors,
            std_ratio=settings.statistical_std_ratio,
        )
        if len(filtered_pcd.points) > 0:
            stat_removed = before - len(filtered_pcd.points)
            pcd = filtered_pcd
        else:
            warnings.append("Statistical outlier filter would remove all points; kept unfiltered cloud.")

    # 2. Radius outlier removal
    rad_removed = 0
    if settings.enable_radius_outlier_removal and len(pcd.points) > 0:
        before = len(pcd.points)
        filtered_pcd, _ = pcd.remove_radius_outlier(
            nb_points=settings.radius_nb_points,
            radius=settings.radius_meters,
        )
        if len(filtered_pcd.points) > 0:
            rad_removed = before - len(filtered_pcd.points)
            pcd = filtered_pcd
        else:
            warnings.append("Radius outlier filter would remove all points; kept prior cloud.")

    # 3. Voxel downsampling
    voxel_from: int | None = None
    voxel_to: int | None = None
    if settings.voxel_size > 0.0 and len(pcd.points) > 0:
        voxel_from = len(pcd.points)
        down = pcd.voxel_down_sample(voxel_size=settings.voxel_size)
        if len(down.points) > 0:
            pcd = down
            voxel_to = len(pcd.points)
        else:
            warnings.append("Voxel downsampling produced 0 points at requested voxel size; skipped.")

    # 4. Normal estimation & camera-consistent outward orientation
    if settings.estimate_normals and len(pcd.points) >= 10:
        if not pcd.has_normals():
            bbox = pcd.get_axis_aligned_bounding_box()
            diag = float(np.linalg.norm(bbox.get_extent()))
            search_radius = max(0.02, diag * 0.03)
            pcd.estimate_normals(
                search_param=o3d.geometry.KDTreeSearchParamHybrid(
                    radius=search_radius,
                    max_nn=30,
                )
            )
            cam_centers = [
                np.asarray(v["cameraCenterVec"], dtype=np.float64)
                for v in stark_camera_views
                if v.get("cameraCenterVec") is not None
            ]
            if cam_centers:
                pts_cur = np.asarray(pcd.points, dtype=np.float64)
                nrms_cur = np.asarray(pcd.normals, dtype=np.float64)
                cams_arr = np.vstack(cam_centers)
                mean_cam = cams_arr.mean(axis=0)
                to_cam = mean_cam[None, :] - pts_cur
                if len(cams_arr) > 1 and len(pts_cur) <= 150000:
                    # Point each normal toward its nearest registered camera
                    d2 = np.sum((pts_cur[:, None, :] - cams_arr[None, :, :]) ** 2, axis=2)
                    nearest_c = cams_arr[np.argmin(d2, axis=1)]
                    to_cam = nearest_c - pts_cur
                flip_mask = np.sum(nrms_cur * to_cam, axis=1) < 0.0
                nrms_cur[flip_mask] *= -1.0
                pcd.normals = o3d.utility.Vector3dVector(nrms_cur)
            else:
                try:
                    pcd.orient_normals_consistent_tangent_plane(min(12, len(pcd.points) - 1))
                except Exception:
                    pass

    # 5. Bounding box
    final_count = len(pcd.points)
    bounds: BoundingBox3D | None = None
    if final_count > 0:
        aabb = pcd.get_axis_aligned_bounding_box()
        mn = aabb.get_min_bound()
        mx = aabb.get_max_bound()
        bounds = BoundingBox3D(
            min=Vector3(x=round(float(mn[0]), 5), y=round(float(mn[1]), 5), z=round(float(mn[2]), 5)),
            max=Vector3(x=round(float(mx[0]), 5), y=round(float(mx[1]), 5), z=round(float(mx[2]), 5)),
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    processed_ply_path = output_dir / "processed_point_cloud.ply"
    o3d.io.write_point_cloud(str(processed_ply_path), pcd)
    processed_ply_bytes = processed_ply_path.read_bytes()

    # 6. Surface mesh reconstruction (depth=8 Poisson + cleanup + UV texture baking + component extraction)
    mesh_ply_path: Path | None = None
    mesh_glb_path: Path | None = None
    mesh_vertices = 0
    mesh_triangles = 0
    texture_stats: dict[str, Any] = {}
    extracted_components: list[dict[str, Any]] = []
    if settings.generate_mesh:
        if final_count < 60 or not pcd.has_normals():
            warnings.append(
                "Surface mesh reconstruction skipped: requires at least 60 oriented points with normals."
            )
        else:
            try:
                if getattr(settings, "mesh_method", "poisson") == "ball_pivoting":
                    dists = np.asarray(pcd.compute_nearest_neighbor_distance())
                    avg_dist = float(np.mean(dists)) if len(dists) > 0 else 0.05
                    radii = [avg_dist * 1.5, avg_dist * 3.0]
                    mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(
                        pcd, o3d.utility.DoubleVector(radii)
                    )
                else:
                    poisson_depth = 8 if final_count >= 2500 else 7
                    mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
                        pcd, depth=poisson_depth
                    )
                    densities_arr = np.asarray(densities)
                    if len(densities_arr) > 0:
                        threshold = float(np.quantile(densities_arr, 0.11))
                        mesh.remove_vertices_by_mask(densities_arr < threshold)

                mesh.remove_degenerate_triangles()
                mesh.remove_duplicated_triangles()
                mesh.remove_duplicated_vertices()
                mesh.remove_non_manifold_edges()

                # Prune tiny isolated floater clusters (< 1.5% of largest connected component)
                if len(mesh.triangles) > 200:
                    tri_clusters, cluster_n_tris, _ = mesh.cluster_connected_triangles()
                    cluster_sizes = np.asarray(cluster_n_tris, dtype=np.int64)
                    if len(cluster_sizes) > 1:
                        max_c = int(cluster_sizes.max())
                        tiny_cids = set(np.where(cluster_sizes < max(16, int(max_c * 0.015)))[0].tolist())
                        if tiny_cids:
                            tri_c_arr = np.asarray(tri_clusters, dtype=np.int64)
                            mesh.remove_triangles_by_mask(np.isin(tri_c_arr, list(tiny_cids)))
                            mesh.remove_unreferenced_vertices()

                target_tris = getattr(settings, "mesh_target_triangles", 25000) or 25000
                if target_tris and len(mesh.triangles) > target_tris >= 4:
                    mesh = mesh.simplify_quadric_decimation(target_number_of_triangles=int(target_tris))
                mesh.compute_vertex_normals()

                mesh_vertices = len(mesh.vertices)
                mesh_triangles = len(mesh.triangles)
                if mesh_triangles > 0:
                    mesh_ply_path = output_dir / "mesh.ply"
                    o3d.io.write_triangle_mesh(str(mesh_ply_path), mesh)
                    if getattr(settings, "generate_glb", True):
                        gen_tex = bool(getattr(settings, "generate_textures", True))
                        tex_res = int(getattr(settings, "texture_resolution", 1024) or 1024)
                        if gen_tex:
                            from app.services.mesh_texturing import bake_open3d_mesh_to_textured_glb

                            glb_bytes, texture_stats = bake_open3d_mesh_to_textured_glb(
                                mesh,
                                source_points=np.asarray(pcd.points, dtype=np.float64),
                                source_colors=np.asarray(pcd.colors, dtype=np.float64) if pcd.has_colors() else None,
                                camera_views=stark_camera_views or None,
                                texture_resolution=tex_res,
                                node_name="ReconstructedBuilding",
                            )
                        else:
                            from app.services.multi_rep import clean_and_export_mesh_to_glb

                            glb_bytes, texture_stats = clean_and_export_mesh_to_glb(
                                mesh_ply_path.read_bytes(), generate_textures=False
                            )
                        mesh_glb_path = output_dir / "mesh.glb"
                        mesh_glb_path.write_bytes(glb_bytes)

                    if getattr(settings, "extract_components", True) and mesh_triangles >= 80:
                        try:
                            from app.services.architectural_components import (
                                extract_architectural_components_from_mesh,
                            )

                            comps = extract_architectural_components_from_mesh(
                                mesh,
                                texture_resolution=int(getattr(settings, "texture_resolution", 1024) or 1024),
                            )
                            for c_idx, comp in enumerate(comps):
                                c_glb = output_dir / f"component_{c_idx + 1}_{comp['componentType']}.glb"
                                c_glb.write_bytes(comp.pop("glbBytes"))
                                comp["glbPath"] = str(c_glb)
                                extracted_components.append(comp)
                        except Exception as comp_exc:
                            warnings.append(f"Semantic architectural component extraction skipped: {comp_exc}")
                else:
                    warnings.append("Surface reconstruction yielded 0 triangles.")
            except Exception as exc:
                warnings.append(f"Surface mesh reconstruction failed: {exc}")

    # 7. Optional bounded Spatial Graph generation
    spatial_graph_json_path: Path | None = None
    if getattr(settings, "generate_spatial_graph", True) and final_count >= 2:
        try:
            from app.services.multi_rep import build_spatial_graph

            graph_bytes, _ = build_spatial_graph(processed_ply_bytes)
            spatial_graph_json_path = output_dir / "spatial_graph.json"
            spatial_graph_json_path.write_bytes(graph_bytes)
        except Exception as exc:
            warnings.append(f"Spatial graph generation skipped: {exc}")

    # 8. Optional independent Gaussian Splat PLY generation
    gaussian_splat_ply_path: Path | None = None
    if getattr(settings, "generate_gaussian_splat", True) and final_count >= 2:
        try:
            from app.services.multi_rep import build_gaussian_splat_ply

            splat_bytes, _ = build_gaussian_splat_ply(processed_ply_bytes)
            gaussian_splat_ply_path = output_dir / "gaussian_splat.ply"
            gaussian_splat_ply_path.write_bytes(splat_bytes)
        except Exception as exc:
            warnings.append(f"Gaussian splat export skipped: {exc}")

    return Open3DPostProcessResult(
        raw_point_count=raw_count,
        processed_point_count=final_count,
        statistical_removed=stat_removed,
        radius_removed=rad_removed,
        voxel_downsampled_from=voxel_from,
        voxel_downsampled_to=voxel_to,
        mesh_vertex_count=mesh_vertices,
        mesh_triangle_count=mesh_triangles,
        bounds=bounds,
        scale_metadata=scale_metadata,
        processed_ply_path=processed_ply_path,
        mesh_ply_path=mesh_ply_path,
        mesh_glb_path=mesh_glb_path,
        spatial_graph_json_path=spatial_graph_json_path,
        gaussian_splat_ply_path=gaussian_splat_ply_path,
        warnings=warnings,
        texture_stats=texture_stats,
        extracted_components=extracted_components,
    )
