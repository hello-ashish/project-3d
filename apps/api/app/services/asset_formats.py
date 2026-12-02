from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AssetFormatSpec:
    extension: str
    kind: str
    mime_types: tuple[str, ...]
    supported_for_upload: bool
    status_label: str
    notes: str


ASSET_FORMAT_REGISTRY: tuple[AssetFormatSpec, ...] = (
    AssetFormatSpec(
        extension=".jpg",
        kind="image",
        mime_types=("image/jpeg", "image/jpg"),
        supported_for_upload=True,
        status_label="Supported (Phase 2)",
        notes="Standard JPEG photograph",
    ),
    AssetFormatSpec(
        extension=".jpeg",
        kind="image",
        mime_types=("image/jpeg", "image/jpg"),
        supported_for_upload=True,
        status_label="Supported (Phase 2)",
        notes="Standard JPEG photograph",
    ),
    AssetFormatSpec(
        extension=".png",
        kind="image",
        mime_types=("image/png",),
        supported_for_upload=True,
        status_label="Supported (Phase 2)",
        notes="Lossless PNG image",
    ),
    AssetFormatSpec(
        extension=".webp",
        kind="image",
        mime_types=("image/webp",),
        supported_for_upload=True,
        status_label="Supported (Phase 2)",
        notes="WebP image",
    ),
    # Future-compatible formats (explicitly not yet ingestible)
    AssetFormatSpec(
        extension=".mp4",
        kind="video",
        mime_types=("video/mp4",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="Video frame extraction scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".mov",
        kind="video",
        mime_types=("video/quicktime",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="Video frame extraction scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".ply",
        kind="point_cloud_ply",
        mime_types=("application/octet-stream", "text/plain"),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="PLY point cloud ingestion scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".las",
        kind="point_cloud_las",
        mime_types=("application/octet-stream",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="LAS LiDAR point cloud ingestion scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".laz",
        kind="point_cloud_laz",
        mime_types=("application/octet-stream",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="LAZ compressed LiDAR point cloud scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".obj",
        kind="mesh_obj",
        mime_types=("text/plain", "model/obj"),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="Wavefront OBJ mesh ingestion scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".glb",
        kind="mesh_glb",
        mime_types=("model/gltf-binary",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="Binary glTF mesh ingestion scheduled for a future phase",
    ),
    AssetFormatSpec(
        extension=".splat",
        kind="gaussian_splat",
        mime_types=("application/octet-stream",),
        supported_for_upload=False,
        status_label="Reserved (Not yet supported)",
        notes="Gaussian splat ingestion scheduled for a future phase",
    ),
)

SUPPORTED_IMAGE_EXTENSIONS = {
    spec.extension for spec in ASSET_FORMAT_REGISTRY if spec.supported_for_upload
}

FUTURE_EXTENSIONS = {
    spec.extension: spec
    for spec in ASSET_FORMAT_REGISTRY
    if not spec.supported_for_upload
}
