from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .primitives import BoundingBox3D, CoordinateConventionSpec, LengthUnit

ProjectStatus = Literal["active", "archived", "deleted"]

ProjectCategory = Literal[
    "building",
    "interior",
    "furniture",
    "machine",
    "vehicle",
    "natural_environment",
    "general",
]

ProjectRole = Literal["owner", "editor", "viewer"]

AssetKind = Literal[
    "image",
    "video",
    "point_cloud",
    "point_cloud_ply",
    "point_cloud_las",
    "point_cloud_laz",
    "mesh",
    "mesh_obj",
    "mesh_glb",
    "gaussian_splat",
    "camera_calibration",
    "archive",
    "other",
]

AssetProcessingStatus = Literal[
    "uploading",
    "validating",
    "analyzing",
    "ready",
    "failed",
]

CaptureSetCoverageLevel = Literal[
    "empty",
    "insufficient",
    "minimal",
    "moderate",
    "good",
]

StorageBackendType = Literal["local", "s3"]

JobStatus = Literal[
    "queued",
    "validating",
    "ai_analysis",
    "preprocessing",
    "camera_alignment",
    "sparse_reconstruction",
    "dense_reconstruction",
    "geometry_optimization",
    "quality_evaluation",
    "completed",
    "failed",
    "canceled",
    "running",
    "succeeded",
    "cancelled",
]

ReconstructionProfile = Literal["fast_cpu", "balanced_cpu", "high_quality_cuda"]
ScaleMode = Literal["arbitrary", "reference_distance", "known_metric"]
ScaleStatus = Literal["arbitrary", "reference_scaled", "calibrated_metric"]

RunStatus = Literal[
    "pending",
    "queued",
    "validating",
    "ai_analysis",
    "preprocessing",
    "camera_alignment",
    "sparse_reconstruction",
    "dense_reconstruction",
    "geometry_optimization",
    "quality_evaluation",
    "initializing",
    "executing",
    "completed",
    "failed",
    "canceled",
    "aborted",
]

RepresentationKind = Literal[
    "point_cloud",
    "triangle_mesh",
    "spatial_graph",
    "gaussian_splat",
    "nerf_field",
    "cad_brep",
    "voxel_grid",
]

ReconstructionEngineKind = Literal["colmap", "vggt", "ai_vision_depth"]

EvidenceType = Literal[
    "directly_observed",
    "photogrammetric",
    "ai_estimated",
    "ai_completed",
    "unknown",
]


class ContractBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)


class ProvenanceMetadata(ContractBase):
    evidence_type: EvidenceType = Field(alias="evidenceType")
    source_engine: str = Field(alias="sourceEngine")
    model_version: str | None = Field(default=None, alias="modelVersion")
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)


class User(ContractBase):
    id: UUID
    email: str
    display_name: str = Field(alias="displayName")
    is_active: bool = Field(default=True, alias="isActive")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class ProjectMember(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    user_id: UUID = Field(alias="userId")
    role: ProjectRole
    created_at: datetime = Field(alias="createdAt")


class Project(ContractBase):
    id: UUID
    owner_id: UUID = Field(alias="ownerId")
    name: str
    description: str | None = None
    category: ProjectCategory = "general"
    unit_system: LengthUnit = Field(default="meter", alias="unitSystem")
    status: ProjectStatus = "active"
    coordinate_convention: CoordinateConventionSpec = Field(
        default_factory=CoordinateConventionSpec,
        alias="coordinateConvention",
    )
    active_scene_id: UUID | None = Field(default=None, alias="activeSceneId")
    active_version_id: UUID | None = Field(default=None, alias="activeVersionId")
    thumbnail_url: str | None = Field(default=None, alias="thumbnailUrl")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    deleted_at: datetime | None = Field(default=None, alias="deletedAt")


class ImageAnalysisReport(ContractBase):
    sharpness_score: float = Field(alias="sharpnessScore")
    blur_level: Literal["sharp", "acceptable", "soft", "blurry"] = Field(alias="blurLevel")
    is_blurry: bool = Field(alias="isBlurry")
    mean_luminance: float = Field(alias="meanLuminance")
    shadow_clip_ratio: float = Field(alias="shadowClipRatio")
    highlight_clip_ratio: float = Field(alias="highlightClipRatio")
    exposure_status: Literal[
        "underexposed", "balanced", "overexposed", "low_contrast"
    ] = Field(alias="exposureStatus")
    megapixels: float
    resolution_tier: Literal["high", "standard", "low"] = Field(alias="resolutionTier")
    perceptual_hash: str | None = Field(default=None, alias="perceptualHash")
    near_duplicate_asset_ids: list[UUID] = Field(
        default_factory=list, alias="nearDuplicateAssetIds"
    )
    quality_score: int = Field(ge=0, le=100, alias="qualityScore")
    quality_grade: Literal["good", "fair", "poor"] = Field(alias="qualityGrade")
    warnings: list[str] = Field(default_factory=list)
    analyzed_at: datetime = Field(alias="analyzedAt")


class CameraMetadataSummary(ContractBase):
    make: str | None = None
    model: str | None = None
    lens_model: str | None = Field(default=None, alias="lensModel")
    focal_length_mm: float | None = Field(default=None, alias="focalLengthMm")
    focal_length_35mm: float | None = Field(default=None, alias="focalLength35mm")
    aperture_f_number: float | None = Field(default=None, alias="apertureFNumber")
    exposure_time_sec: float | None = Field(default=None, alias="exposureTimeSec")
    iso: int | None = None
    has_gps_tags: bool = Field(default=False, alias="hasGpsTags")
    pose_status: Literal["unknown_uncalibrated"] = Field(
        default="unknown_uncalibrated", alias="poseStatus"
    )
    disclaimer: str = (
        "Exact 6DoF camera positions and calibrated intrinsics cannot be determined "
        "from ordinary image EXIF metadata alone; Structure-from-Motion calibration is required."
    )


class Asset(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    kind: AssetKind
    original_filename: str = Field(alias="originalFilename")
    mime_type: str = Field(alias="mimeType")
    file_size: int = Field(ge=0, alias="fileSize")
    checksum_sha256: str | None = Field(default=None, alias="checksumSha256")
    perceptual_hash: str | None = Field(default=None, alias="perceptualHash")
    storage_backend: StorageBackendType = Field(default="local", alias="storageBackend")
    storage_key: str = Field(alias="storageKey")
    thumbnail_key: str | None = Field(default=None, alias="thumbnailKey")
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    orientation_normalized: bool = Field(default=False, alias="orientationNormalized")
    exif_metadata: dict[str, Any] = Field(default_factory=dict, alias="exifMetadata")
    camera_metadata: CameraMetadataSummary | dict[str, Any] = Field(
        default_factory=dict, alias="cameraMetadata"
    )
    analysis_report: ImageAnalysisReport | None = Field(
        default=None, alias="analysisReport"
    )
    captured_at: datetime | None = Field(default=None, alias="capturedAt")
    processing_status: AssetProcessingStatus = Field(
        default="ready", alias="processingStatus"
    )
    processing_error: str | None = Field(default=None, alias="processingError")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    deleted_at: datetime | None = Field(default=None, alias="deletedAt")


class CaptureSetCoverageStatus(ContractBase):
    level: CaptureSetCoverageLevel
    total_images: int = Field(alias="totalImages")
    ready_images: int = Field(alias="readyImages")
    blurry_images: int = Field(alias="blurryImages")
    near_duplicate_images: int = Field(alias="nearDuplicateImages")
    average_sharpness: float | None = Field(default=None, alias="averageSharpness")
    average_quality_score: float | None = Field(default=None, alias="averageQualityScore")
    warnings: list[str] = Field(default_factory=list)


class CaptureSet(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    name: str
    description: str | None = None
    asset_ids: list[UUID] = Field(default_factory=list, alias="assetIds")
    coverage_status: CaptureSetCoverageStatus = Field(alias="coverageStatus")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class ReconstructionSettings(ContractBase):
    engine: ReconstructionEngineKind = "colmap"
    ai_analyze_first: bool = Field(default=True, alias="aiAnalyzeFirst")
    profile: ReconstructionProfile = "balanced_cpu"
    require_dense_cuda: bool = Field(default=False, alias="requireDenseCuda")
    camera_model: Literal["SIMPLE_RADIAL", "OPENCV", "PINHOLE"] = Field(
        default="SIMPLE_RADIAL", alias="cameraModel"
    )
    single_camera: bool = Field(default=True, alias="singleCamera")
    matcher_type: Literal["exhaustive", "sequential"] = Field(
        default="exhaustive", alias="matcherType"
    )
    point_cloud_density: Literal["sparse", "dense_when_available"] = Field(
        default="dense_when_available", alias="pointCloudDensity"
    )
    enable_statistical_outlier_removal: bool = Field(
        default=True, alias="enableStatisticalOutlierRemoval"
    )
    statistical_nb_neighbors: int = Field(default=20, ge=4, le=100, alias="statisticalNbNeighbors")
    statistical_std_ratio: float = Field(default=2.0, ge=0.5, le=5.0, alias="statisticalStdRatio")
    enable_radius_outlier_removal: bool = Field(
        default=False, alias="enableRadiusOutlierRemoval"
    )
    radius_nb_points: int = Field(default=6, ge=2, le=50, alias="radiusNbPoints")
    radius_meters: float = Field(default=0.25, gt=0.0, le=50.0, alias="radiusMeters")
    voxel_size: float = Field(default=0.0, ge=0.0, le=5.0, alias="voxelSize")
    estimate_normals: bool = Field(default=True, alias="estimateNormals")
    generate_mesh: bool = Field(default=False, alias="generateMesh")
    generate_glb: bool = Field(default=True, alias="generateGlb")
    generate_spatial_graph: bool = Field(default=True, alias="generateSpatialGraph")
    generate_gaussian_splat: bool = Field(default=True, alias="generateGaussianSplat")
    mesh_method: Literal["poisson", "ball_pivoting"] = Field(
        default="poisson", alias="meshMethod"
    )
    mesh_target_triangles: int | None = Field(
        default=25000, ge=100, alias="meshTargetTriangles"
    )
    generate_textures: bool = Field(default=True, alias="generateTextures")
    texture_resolution: Literal[512, 1024, 2048] = Field(
        default=1024, alias="textureResolution"
    )
    extract_components: bool = Field(default=True, alias="extractComponents")
    scale_mode: ScaleMode = Field(default="arbitrary", alias="scaleMode")
    reference_distance_meters: float | None = Field(
        default=None, gt=0.0, alias="referenceDistanceMeters"
    )


ArchitecturalMaterialType = Literal[
    "concrete",
    "stone",
    "wood",
    "glass",
    "metal",
    "painted_wall",
    "roofing",
    "terrain_grass",
]

ArchitecturalComponentType = Literal[
    "exterior_wall",
    "interior_wall",
    "floor",
    "ceiling",
    "roof",
    "window",
    "door",
    "balcony",
    "railing",
    "column",
    "stairs",
    "garage_door",
    "terrain",
]


class ParametricComponentSpec(ContractBase):
    component_type: ArchitecturalComponentType = Field(alias="componentType")
    width: float = Field(gt=0.02)
    height: float = Field(gt=0.02)
    thickness: float = Field(gt=0.01)
    position: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation_deg: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], alias="rotationDeg")
    material: ArchitecturalMaterialType = "painted_wall"
    color_rgb: list[float] | None = Field(default=None, alias="colorRgb")
    source_evidence: EvidenceType = Field(default="ai_estimated", alias="sourceEvidence")
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class CameraPoseRecord(ContractBase):
    image_id: int = Field(alias="imageId")
    asset_id: UUID | None = Field(default=None, alias="assetId")
    filename: str
    camera_id: int = Field(alias="cameraId")
    camera_model: str = Field(alias="cameraModel")
    width: int
    height: int
    focal_length_px: float | None = Field(default=None, alias="focalLengthPx")
    rotation_quaternion_xyzw: list[float] = Field(alias="rotationQuaternionXYZW")
    translation: list[float]
    camera_center: list[float] = Field(alias="cameraCenter")
    registered: bool = True


class ScaleMetadata(ContractBase):
    mode: ScaleMode
    status: ScaleStatus
    scale_factor: float = Field(alias="scaleFactor")
    reference_distance_meters: float | None = Field(default=None, alias="referenceDistanceMeters")
    original_coordinate_frame: str = Field(alias="originalCoordinateFrame")
    canonical_coordinate_frame: str = Field(alias="canonicalCoordinateFrame")
    reconstruction_transform_matrix: list[list[float]] = Field(
        alias="reconstructionTransformMatrix"
    )
    canonical_transform_matrix: list[list[float]] = Field(alias="canonicalTransformMatrix")
    notes: str


class ObservedVsInferredSummary(ContractBase):
    observed_geometry: list[str] = Field(default_factory=list, alias="observedGeometry")
    inferred_geometry: list[str] = Field(default_factory=list, alias="inferredGeometry")


class FilteringStats(ContractBase):
    statistical_removed: int = Field(default=0, alias="statisticalRemoved")
    radius_removed: int = Field(default=0, alias="radiusRemoved")
    voxel_downsampled_from: int | None = Field(default=None, alias="voxelDownsampledFrom")
    voxel_downsampled_to: int | None = Field(default=None, alias="voxelDownsampledTo")


class AIImageViewInsight(ContractBase):
    asset_id: UUID = Field(alias="assetId")
    filename: str
    viewpoint: str = "unknown"
    yaw_deg_estimate: float = Field(default=0.0, alias="yawDegEstimate")
    pitch_deg_estimate: float = Field(default=0.0, alias="pitchDegEstimate")
    consistency_score: float = Field(default=1.0, ge=0.0, le=1.0, alias="consistencyScore")
    include_in_reconstruction: bool = Field(default=True, alias="includeInReconstruction")
    detected_elements: list[str] = Field(default_factory=list, alias="detectedElements")
    summary: str = ""


class AICaptureAnalysisReport(ContractBase):
    provider: str
    model: str | None = None
    subject_summary: str = Field(alias="subjectSummary")
    scene_domain: str = Field(default="general", alias="sceneDomain")
    detected_objects: list[str] = Field(default_factory=list, alias="detectedObjects")
    geometric_consistency: Literal[
        "consistent_multiview", "partial_overlap", "synthetic_or_inconsistent"
    ] = Field(default="partial_overlap", alias="geometricConsistency")
    recommended_engine: ReconstructionEngineKind = Field(
        default="ai_vision_depth", alias="recommendedEngine"
    )
    recommended_asset_ids: list[UUID] = Field(
        default_factory=list, alias="recommendedAssetIds"
    )
    per_image_insights: list[AIImageViewInsight] = Field(
        default_factory=list, alias="perImageInsights"
    )
    notes: list[str] = Field(default_factory=list)
    analyzed_at: datetime = Field(alias="analyzedAt")


class ReconstructionQualityReport(ContractBase):
    input_image_count: int = Field(alias="inputImageCount")
    valid_image_count: int = Field(alias="validImageCount")
    registered_image_count: int = Field(alias="registeredImageCount")
    camera_registration_coverage: float = Field(alias="cameraRegistrationCoverage")
    sparse_point_count: int = Field(alias="sparsePointCount")
    dense_point_count: int = Field(alias="densePointCount")
    post_processed_point_count: int = Field(alias="postProcessedPointCount")
    removed_outlier_count: int = Field(alias="removedOutlierCount")
    mesh_vertex_count: int = Field(default=0, alias="meshVertexCount")
    mesh_triangle_count: int = Field(default=0, alias="meshTriangleCount")
    processing_duration_sec: float = Field(alias="processingDurationSec")
    stage_durations_sec: dict[str, float] = Field(default_factory=dict, alias="stageDurationsSec")
    filtering_stats: FilteringStats = Field(alias="filteringStats")
    scale_status: ScaleStatus = Field(alias="scaleStatus")
    cuda_used: bool = Field(alias="cudaUsed")
    colmap_version: str | None = Field(default=None, alias="colmapVersion")
    open3d_version: str | None = Field(default=None, alias="open3dVersion")
    observed_vs_inferred: ObservedVsInferredSummary = Field(alias="observedVsInferred")
    ai_analysis: AICaptureAnalysisReport | None = Field(default=None, alias="aiAnalysis")
    warnings: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(alias="generatedAt")


class ReconstructionArtifacts(ContractBase):
    sparse_ply_key: str | None = Field(default=None, alias="sparsePlyKey")
    raw_point_cloud_ply_key: str | None = Field(default=None, alias="rawPointCloudPlyKey")
    processed_point_cloud_ply_key: str | None = Field(
        default=None, alias="processedPointCloudPlyKey"
    )
    mesh_ply_key: str | None = Field(default=None, alias="meshPlyKey")
    mesh_glb_key: str | None = Field(default=None, alias="meshGlbKey")
    spatial_graph_json_key: str | None = Field(default=None, alias="spatialGraphJsonKey")
    gaussian_splat_ply_key: str | None = Field(default=None, alias="gaussianSplatPlyKey")
    cameras_json_key: str | None = Field(default=None, alias="camerasJsonKey")
    quality_report_json_key: str | None = Field(default=None, alias="qualityReportJsonKey")
    log_text_key: str | None = Field(default=None, alias="logTextKey")
    manifest_json_key: str | None = Field(default=None, alias="manifestJsonKey")


class ReconstructionManifest(ContractBase):
    job_id: UUID = Field(alias="jobId")
    run_id: UUID = Field(alias="runId")
    project_id: UUID = Field(alias="projectId")
    capture_set_id: UUID | None = Field(default=None, alias="captureSetId")
    generated_at: datetime = Field(alias="generatedAt")
    artifacts: ReconstructionArtifacts


class HardwareCapabilities(ContractBase):
    cpu_cores: int = Field(alias="cpuCores")
    cuda_available: bool = Field(alias="cudaAvailable")
    gpu_name: str | None = Field(default=None, alias="gpuName")
    colmap_available: bool = Field(alias="colmapAvailable")
    colmap_version: str | None = Field(default=None, alias="colmapVersion")
    open3d_available: bool = Field(alias="open3dAvailable")
    open3d_version: str | None = Field(default=None, alias="open3dVersion")
    vggt_available: bool = Field(default=False, alias="vggtAvailable")
    vggt_model_id: str | None = Field(default=None, alias="vggtModelId")
    ai_vision_available: bool = Field(default=False, alias="aiVisionAvailable")
    ai_vision_model: str | None = Field(default=None, alias="aiVisionModel")
    ai_depth_available: bool = Field(default=False, alias="aiDepthAvailable")
    ai_depth_model: str | None = Field(default=None, alias="aiDepthModel")
    sam2_available: bool = Field(default=False, alias="sam2Available")
    segmentation_backend: str = Field(
        default="geometric_multiview_region", alias="segmentationBackend"
    )
    supports_dense_stereo: bool = Field(alias="supportsDenseStereo")
    recommended_profile: ReconstructionProfile = Field(alias="recommendedProfile")
    hardware_notes: list[str] = Field(default_factory=list, alias="hardwareNotes")


class ReconstructionJob(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID | None = Field(default=None, alias="sceneId")
    capture_set_id: UUID | None = Field(default=None, alias="captureSetId")
    target_representation_kind: RepresentationKind = Field(alias="targetRepresentationKind")
    profile: ReconstructionProfile = "balanced_cpu"
    status: JobStatus = "queued"
    stage_message: str | None = Field(default=None, alias="stageMessage")
    priority: int = 0
    input_asset_ids: list[UUID] = Field(default_factory=list, alias="inputAssetIds")
    parameters: dict[str, Any] = Field(default_factory=dict)
    cancel_requested: bool = Field(default=False, alias="cancelRequested")
    error_message: str | None = Field(default=None, alias="errorMessage")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    canceled_at: datetime | None = Field(default=None, alias="canceledAt")


class ReconstructionRun(ContractBase):
    id: UUID
    job_id: UUID = Field(alias="jobId")
    attempt_number: int = Field(ge=1, alias="attemptNumber")
    worker_id: str | None = Field(default=None, alias="workerId")
    celery_task_id: str | None = Field(default=None, alias="celeryTaskId")
    status: RunStatus = "pending"
    current_stage: str = Field(default="queued", alias="currentStage")
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0, alias="progressPercent")
    stage_progress: dict[str, Any] = Field(default_factory=dict, alias="stageProgress")
    metrics: dict[str, float | int | str | bool] = Field(default_factory=dict)
    quality_report: ReconstructionQualityReport | None = Field(
        default=None, alias="qualityReport"
    )
    manifest: ReconstructionManifest | None = None
    camera_poses: list[CameraPoseRecord] = Field(default_factory=list, alias="cameraPoses")
    scale_metadata: ScaleMetadata | None = Field(default=None, alias="scaleMetadata")
    log_storage_key: str | None = Field(default=None, alias="logStorageKey")
    duration_sec: float | None = Field(default=None, alias="durationSec")
    started_at: datetime | None = Field(default=None, alias="startedAt")
    finished_at: datetime | None = Field(default=None, alias="finishedAt")
    error_detail: str | None = Field(default=None, alias="errorDetail")
    created_at: datetime = Field(alias="createdAt")


class Representation(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    node_id: UUID | None = Field(default=None, alias="nodeId")
    source_run_id: UUID | None = Field(default=None, alias="sourceRunId")
    asset_id: UUID = Field(alias="assetId")
    kind: RepresentationKind
    format: str
    coordinate_convention: CoordinateConventionSpec = Field(
        default_factory=CoordinateConventionSpec,
        alias="coordinateConvention",
    )
    bounds: BoundingBox3D | None = None
    element_count: int | None = Field(default=None, ge=0, alias="elementCount")
    is_primary: bool = Field(default=False, alias="isPrimary")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class ProjectVersion(ContractBase):
    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    parent_version_id: UUID | None = Field(default=None, alias="parentVersionId")
    version_number: int = Field(ge=1, alias="versionNumber")
    label: str | None = None
    commit_message: str | None = Field(default=None, alias="commitMessage")
    snapshot_uri: str | None = Field(default=None, alias="snapshotUri")
    operation_ids: list[UUID] = Field(default_factory=list, alias="operationIds")
    created_by: str | None = Field(default=None, alias="createdBy")
    created_at: datetime = Field(alias="createdAt")


AssetSourceKind = Literal[
    "primitive",
    "procedural",
    "parametric",
    "static_mesh",
    "imported",
    "built_in",
    "user_created",
]

AssetCatalogCategory = Literal[
    "shapes",
    "architecture",
    "furniture",
    "household",
    "machines",
    "vehicles",
    "nature",
    "people",
    "construction",
    "decorative",
    "primitive",
    "architectural",
    "vehicle",
    "mechanical",
    "scale_figure",
]

AssetGeometryType = Literal[
    "parametric",
    "procedural",
    "mesh_glb",
    "mesh_ply",
    "point_cloud",
    "gaussian_splat",
    "spatial_graph",
]

AssetParameterFieldType = Literal["number", "integer", "string", "boolean", "enum", "color"]


class AssetParameterFieldSpec(ContractBase):
    key: str
    label: str
    field_type: AssetParameterFieldType = Field(alias="fieldType")
    default_value: Any = Field(alias="defaultValue")
    min_value: float | None = Field(default=None, alias="minValue")
    max_value: float | None = Field(default=None, alias="maxValue")
    step: float | None = None
    unit: str | None = None
    options: list[str] = Field(default_factory=list)
    affects_geometry: bool = Field(default=True, alias="affectsGeometry")


class AssetLicenseInfo(ContractBase):
    license_id: str = Field(default="STARK-BuiltIn-1.0", alias="licenseId")
    attribution: str | None = None
    source_url: str | None = Field(default=None, alias="sourceUrl")
    commercial_allowed: bool = Field(default=True, alias="commercialAllowed")


class AssetDefinitionSpec(ContractBase):
    id: UUID
    slug: str
    name: str
    source_kind: AssetSourceKind = Field(alias="sourceKind")
    category: AssetCatalogCategory
    subcategory: str | None = None
    geometry_type: AssetGeometryType = Field(alias="geometryType")
    version: int = Field(default=1, ge=1)
    owner_id: UUID | None = Field(default=None, alias="ownerId")
    project_id: UUID | None = Field(default=None, alias="projectId")
    source_asset_id: UUID | None = Field(default=None, alias="sourceAssetId")
    parameter_schema: list[AssetParameterFieldSpec] = Field(
        default_factory=list, alias="parameterSchema"
    )
    default_parameters: dict[str, Any] = Field(default_factory=dict, alias="defaultParameters")
    default_material: dict[str, Any] = Field(default_factory=dict, alias="defaultMaterial")
    thumbnail_key: str | None = Field(default=None, alias="thumbnailKey")
    license_info: AssetLicenseInfo = Field(
        default_factory=AssetLicenseInfo, alias="licenseInfo"
    )
    is_public: bool = Field(default=True, alias="isPublic")
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
