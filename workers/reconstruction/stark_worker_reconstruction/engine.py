from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from uuid import UUID

from stark_shared_types import (
    BoundingBox3D,
    CameraPoseRecord,
    ReconstructionQualityReport,
    ReconstructionSettings,
    ScaleMetadata,
)
from stark_storage import StorageAdapter


class ReconstructionError(Exception):
    """Domain error raised when a reconstruction stage fails."""


class ReconstructionCanceledError(Exception):
    """Raised when a job is canceled cleanly between or during stages."""


@dataclass(frozen=True)
class InputImageSpec:
    asset_id: UUID
    filename: str
    storage_key: str
    mime_type: str
    width: int | None
    height: int | None


@dataclass
class ReconstructionOutputs:
    sparse_ply_path: Path | None = None
    raw_point_cloud_ply_path: Path | None = None
    processed_point_cloud_ply_path: Path | None = None
    mesh_ply_path: Path | None = None
    mesh_glb_path: Path | None = None
    spatial_graph_json_path: Path | None = None
    gaussian_splat_ply_path: Path | None = None
    camera_poses: list[CameraPoseRecord] = field(default_factory=list)
    scale_metadata: ScaleMetadata | None = None
    bounds: BoundingBox3D | None = None
    quality_report: ReconstructionQualityReport | None = None
    sparse_point_count: int = 0
    dense_point_count: int = 0
    post_processed_point_count: int = 0
    removed_outlier_count: int = 0
    statistical_removed: int = 0
    radius_removed: int = 0
    voxel_downsampled_from: int | None = None
    voxel_downsampled_to: int | None = None
    mesh_vertex_count: int = 0
    mesh_triangle_count: int = 0
    cuda_used: bool = False
    warnings: list[str] = field(default_factory=list)
    texture_stats: dict[str, Any] = field(default_factory=dict)
    extracted_components: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ReconstructionContext:
    job_id: UUID
    run_id: UUID
    project_id: UUID
    capture_set_id: UUID | None
    workspace_dir: Path
    storage: StorageAdapter
    inputs: list[InputImageSpec]
    settings: ReconstructionSettings
    on_stage: Callable[[str, float, str], None]
    should_cancel: Callable[[], bool]
    log_lines: list[str] = field(default_factory=list)
    stage_durations_sec: dict[str, float] = field(default_factory=dict)
    valid_inputs: list[tuple[InputImageSpec, Path]] = field(default_factory=list)
    outputs: ReconstructionOutputs = field(default_factory=ReconstructionOutputs)
    started_monotonic: float = field(default_factory=time.monotonic)
    extra: dict[str, Any] = field(default_factory=dict)

    def log(self, message: str) -> None:
        self.log_lines.append(message)

    def check_canceled(self) -> None:
        if self.should_cancel():
            raise ReconstructionCanceledError("Reconstruction job was canceled by user.")


class ReconstructionEngine(ABC):
    """Modular image-to-3D reconstruction engine interface."""

    @abstractmethod
    def validate_inputs(self, ctx: ReconstructionContext) -> None:
        """Verify input count, storage presence, and hardware compatibility."""

    @abstractmethod
    def preprocess_images(self, ctx: ReconstructionContext) -> None:
        """Download, verify, and normalize orientation of source photos into workspace."""

    @abstractmethod
    def estimate_cameras_and_sparse(self, ctx: ReconstructionContext) -> None:
        """Extract features, match features, estimate camera poses, and build sparse model."""

    @abstractmethod
    def run_dense_reconstruction(self, ctx: ReconstructionContext) -> None:
        """Undistort images and run dense stereo / depth fusion where supported."""

    @abstractmethod
    def post_process_geometry(self, ctx: ReconstructionContext) -> None:
        """Load point cloud, filter outliers, transform coordinates, and optionally mesh."""

    @abstractmethod
    def evaluate_quality(self, ctx: ReconstructionContext) -> None:
        """Compute real reconstruction quality report and scale/geometry summary."""

    def execute(self, ctx: ReconstructionContext) -> ReconstructionOutputs:
        """Execute all reconstruction stages in sequence with timing and cancellation checks."""
        stages: list[tuple[str, float, str, Callable[[ReconstructionContext], None]]] = [
            ("validating", 5.0, "Validating capture set, images, and hardware profile", self.validate_inputs),
            ("preprocessing", 15.0, "Normalizing source photographs into workspace", self.preprocess_images),
            ("camera_alignment", 35.0, "Extracting and matching visual features for camera alignment", self.estimate_cameras_and_sparse),
            ("dense_reconstruction", 68.0, "Undistorting images and running dense stage where supported", self.run_dense_reconstruction),
            ("geometry_optimization", 84.0, "Post-processing point cloud with Open3D", self.post_process_geometry),
            ("quality_evaluation", 94.0, "Generating reconstruction quality report", self.evaluate_quality),
        ]

        for stage_name, pct, msg, fn in stages:
            ctx.check_canceled()
            ctx.on_stage(stage_name, pct, msg)
            t0 = time.monotonic()
            fn(ctx)
            ctx.stage_durations_sec[stage_name] = round(time.monotonic() - t0, 3)

        ctx.check_canceled()
        return ctx.outputs
