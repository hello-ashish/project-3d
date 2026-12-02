import type {
  BoundingBox3D,
  CoordinateConventionSpec,
  ISODateTime,
  LengthUnit,
  UUID,
} from "./primitives";

export type ProjectStatus = "active" | "archived" | "deleted";

export type ProjectCategory =
  | "building"
  | "interior"
  | "furniture"
  | "machine"
  | "vehicle"
  | "natural_environment"
  | "general";

export type ProjectRole = "owner" | "editor" | "viewer";

export interface User {
  id: UUID;
  email: string;
  displayName: string;
  isActive: boolean;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}

export interface ProjectMember {
  id: UUID;
  projectId: UUID;
  userId: UUID;
  role: ProjectRole;
  createdAt: ISODateTime;
}

export interface Project {
  id: UUID;
  ownerId: UUID;
  name: string;
  description: string | null;
  category: ProjectCategory;
  unitSystem: LengthUnit;
  status: ProjectStatus;
  coordinateConvention: CoordinateConventionSpec;
  activeSceneId: UUID | null;
  activeVersionId: UUID | null;
  thumbnailUrl: string | null;
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
  deletedAt: ISODateTime | null;
}

export type AssetKind =
  | "image"
  | "video"
  | "point_cloud"
  | "point_cloud_ply"
  | "point_cloud_las"
  | "point_cloud_laz"
  | "mesh"
  | "mesh_obj"
  | "mesh_glb"
  | "gaussian_splat"
  | "camera_calibration"
  | "archive"
  | "other";

export type AssetProcessingStatus =
  | "uploading"
  | "validating"
  | "analyzing"
  | "ready"
  | "failed";

export type StorageBackendType = "local" | "s3";

export interface ImageAnalysisReport {
  sharpnessScore: number;
  blurLevel: "sharp" | "acceptable" | "soft" | "blurry";
  isBlurry: boolean;
  meanLuminance: number;
  shadowClipRatio: number;
  highlightClipRatio: number;
  exposureStatus: "underexposed" | "balanced" | "overexposed" | "low_contrast";
  megapixels: number;
  resolutionTier: "high" | "standard" | "low";
  perceptualHash: string | null;
  nearDuplicateAssetIds: UUID[];
  qualityScore: number;
  qualityGrade: "good" | "fair" | "poor";
  warnings: string[];
  analyzedAt: ISODateTime;
}

export interface CameraMetadataSummary {
  make: string | null;
  model: string | null;
  lensModel: string | null;
  focalLengthMm: number | null;
  focalLength35mm: number | null;
  apertureFNumber: number | null;
  exposureTimeSec: number | null;
  iso: number | null;
  hasGpsTags: boolean;
  poseStatus: "unknown_uncalibrated";
  disclaimer: string;
}

export interface Asset {
  id: UUID;
  projectId: UUID;
  kind: AssetKind;
  originalFilename: string;
  mimeType: string;
  fileSize: number;
  checksumSha256: string | null;
  perceptualHash: string | null;
  storageBackend: StorageBackendType;
  storageKey: string;
  thumbnailKey: string | null;
  width: number | null;
  height: number | null;
  orientationNormalized: boolean;
  exifMetadata: Record<string, unknown>;
  cameraMetadata: CameraMetadataSummary | Record<string, unknown>;
  analysisReport: ImageAnalysisReport | null;
  capturedAt: ISODateTime | null;
  processingStatus: AssetProcessingStatus;
  processingError: string | null;
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
  deletedAt: ISODateTime | null;
}

export type CaptureSetCoverageLevel =
  | "empty"
  | "insufficient"
  | "minimal"
  | "moderate"
  | "good";

export interface CaptureSetCoverageStatus {
  level: CaptureSetCoverageLevel;
  totalImages: number;
  readyImages: number;
  blurryImages: number;
  nearDuplicateImages: number;
  averageSharpness: number | null;
  averageQualityScore: number | null;
  warnings: string[];
}

export interface CaptureSet {
  id: UUID;
  projectId: UUID;
  name: string;
  description: string | null;
  assetIds: UUID[];
  coverageStatus: CaptureSetCoverageStatus;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}

export type JobStatus =
  | "queued"
  | "validating"
  | "ai_analysis"
  | "preprocessing"
  | "camera_alignment"
  | "sparse_reconstruction"
  | "dense_reconstruction"
  | "geometry_optimization"
  | "quality_evaluation"
  | "completed"
  | "failed"
  | "canceled"
  | "running"
  | "succeeded"
  | "cancelled";

export type ReconstructionProfile =
  | "fast_cpu"
  | "balanced_cpu"
  | "high_quality_cuda";

export type ScaleMode =
  | "arbitrary"
  | "reference_distance"
  | "known_metric";

export type ScaleStatus =
  | "arbitrary"
  | "reference_scaled"
  | "calibrated_metric";

export type ReconstructionEngineKind = "colmap" | "vggt" | "ai_vision_depth";

export type EvidenceType =
  | "directly_observed"
  | "photogrammetric"
  | "ai_estimated"
  | "ai_completed"
  | "unknown";

export interface ProvenanceMetadata {
  evidenceType: EvidenceType;
  sourceEngine: string;
  modelVersion: string | null;
  confidence: number | null;
  warnings: string[];
}

export interface ReconstructionSettings {
  engine?: ReconstructionEngineKind;
  aiAnalyzeFirst?: boolean;
  profile: ReconstructionProfile;
  requireDenseCuda: boolean;
  cameraModel: "SIMPLE_RADIAL" | "OPENCV" | "PINHOLE";
  singleCamera: boolean;
  matcherType: "exhaustive" | "sequential";
  pointCloudDensity: "sparse" | "dense_when_available";
  enableStatisticalOutlierRemoval: boolean;
  statisticalNbNeighbors: number;
  statisticalStdRatio: number;
  enableRadiusOutlierRemoval: boolean;
  radiusNbPoints: number;
  radiusMeters: number;
  voxelSize: number;
  estimateNormals: boolean;
  generateMesh: boolean;
  generateGlb?: boolean;
  generateSpatialGraph?: boolean;
  generateGaussianSplat?: boolean;
  meshMethod?: "poisson" | "ball_pivoting";
  meshTargetTriangles?: number | null;
  generateTextures?: boolean;
  textureResolution?: 512 | 1024 | 2048;
  extractComponents?: boolean;
  scaleMode: ScaleMode;
  referenceDistanceMeters: number | null;
}

export type ArchitecturalMaterialType =
  | "concrete"
  | "stone"
  | "wood"
  | "glass"
  | "metal"
  | "painted_wall"
  | "roofing"
  | "terrain_grass";

export type ArchitecturalComponentType =
  | "exterior_wall"
  | "interior_wall"
  | "floor"
  | "ceiling"
  | "roof"
  | "window"
  | "door"
  | "balcony"
  | "railing"
  | "column"
  | "stairs"
  | "garage_door"
  | "terrain";

export interface ParametricComponentSpec {
  componentType: ArchitecturalComponentType;
  width: number;
  height: number;
  thickness: number;
  position: [number, number, number];
  rotationDeg: [number, number, number];
  material: ArchitecturalMaterialType;
  colorRgb?: [number, number, number] | null;
  sourceEvidence: EvidenceType;
  confidence: number;
}

export interface CameraPoseRecord {
  imageId: number;
  assetId: UUID | null;
  filename: string;
  cameraId: number;
  cameraModel: string;
  width: number;
  height: number;
  focalLengthPx: number | null;
  rotationQuaternionXYZW: [number, number, number, number];
  translation: [number, number, number];
  cameraCenter: [number, number, number];
  registered: boolean;
}

export interface ScaleMetadata {
  mode: ScaleMode;
  status: ScaleStatus;
  scaleFactor: number;
  referenceDistanceMeters: number | null;
  originalCoordinateFrame: string;
  canonicalCoordinateFrame: string;
  reconstructionTransformMatrix: number[][];
  canonicalTransformMatrix: number[][];
  notes: string;
}

export interface ObservedVsInferredSummary {
  observedGeometry: string[];
  inferredGeometry: string[];
}

export interface AIImageViewInsight {
  assetId: UUID;
  filename: string;
  viewpoint: string;
  yawDegEstimate: number;
  pitchDegEstimate: number;
  consistencyScore: number;
  includeInReconstruction: boolean;
  detectedElements: string[];
  summary: string;
}

export interface AICaptureAnalysisReport {
  provider: string;
  model: string | null;
  subjectSummary: string;
  sceneDomain: string;
  detectedObjects: string[];
  geometricConsistency:
    | "consistent_multiview"
    | "partial_overlap"
    | "synthetic_or_inconsistent";
  recommendedEngine: ReconstructionEngineKind;
  recommendedAssetIds: UUID[];
  perImageInsights: AIImageViewInsight[];
  notes: string[];
  analyzedAt: ISODateTime;
}

export interface ReconstructionQualityReport {
  inputImageCount: number;
  validImageCount: number;
  registeredImageCount: number;
  cameraRegistrationCoverage: number;
  sparsePointCount: number;
  densePointCount: number;
  postProcessedPointCount: number;
  removedOutlierCount: number;
  meshVertexCount: number;
  meshTriangleCount: number;
  processingDurationSec: number;
  stageDurationsSec: Record<string, number>;
  filteringStats: {
    statisticalRemoved: number;
    radiusRemoved: number;
    voxelDownsampledFrom: number | null;
    voxelDownsampledTo: number | null;
  };
  scaleStatus: ScaleStatus;
  cudaUsed: boolean;
  colmapVersion: string | null;
  open3dVersion: string | null;
  observedVsInferred: ObservedVsInferredSummary;
  aiAnalysis?: AICaptureAnalysisReport | null;
  warnings: string[];
  generatedAt: ISODateTime;
}

export interface ReconstructionManifest {
  jobId: UUID;
  runId: UUID;
  projectId: UUID;
  captureSetId: UUID | null;
  generatedAt: ISODateTime;
  artifacts: {
    sparsePlyKey: string | null;
    rawPointCloudPlyKey: string | null;
    processedPointCloudPlyKey: string | null;
    meshPlyKey: string | null;
    meshGlbKey?: string | null;
    spatialGraphJsonKey?: string | null;
    gaussianSplatPlyKey?: string | null;
    camerasJsonKey: string | null;
    qualityReportJsonKey: string | null;
    logTextKey: string | null;
    manifestJsonKey: string | null;
  };
}

export interface HardwareCapabilities {
  cpuCores: number;
  cudaAvailable: boolean;
  gpuName: string | null;
  colmapAvailable: boolean;
  colmapVersion: string | null;
  open3dAvailable: boolean;
  open3dVersion: string | null;
  vggtAvailable?: boolean;
  vggtModelId?: string | null;
  aiVisionAvailable?: boolean;
  aiVisionModel?: string | null;
  aiDepthAvailable?: boolean;
  aiDepthModel?: string | null;
  sam2Available?: boolean;
  segmentationBackend?: string;
  supportsDenseStereo: boolean;
  recommendedProfile: ReconstructionProfile;
  hardwareNotes: string[];
}

export interface ReconstructionJob {
  id: UUID;
  projectId: UUID;
  sceneId: UUID | null;
  captureSetId: UUID | null;
  targetRepresentationKind: RepresentationKind;
  profile: ReconstructionProfile;
  status: JobStatus;
  stageMessage: string | null;
  priority: number;
  inputAssetIds: UUID[];
  parameters: ReconstructionSettings | Record<string, unknown>;
  cancelRequested: boolean;
  errorMessage: string | null;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
  canceledAt: ISODateTime | null;
}

export type RunStatus =
  | "pending"
  | "queued"
  | "validating"
  | "preprocessing"
  | "camera_alignment"
  | "sparse_reconstruction"
  | "dense_reconstruction"
  | "geometry_optimization"
  | "quality_evaluation"
  | "initializing"
  | "executing"
  | "completed"
  | "failed"
  | "canceled"
  | "aborted";

export interface ReconstructionRun {
  id: UUID;
  jobId: UUID;
  attemptNumber: number;
  workerId: string | null;
  celeryTaskId: string | null;
  status: RunStatus;
  currentStage: string;
  progressPercent: number;
  stageProgress: Record<string, unknown>;
  metrics: Record<string, number | string | boolean>;
  qualityReport: ReconstructionQualityReport | null;
  manifest: ReconstructionManifest | null;
  cameraPoses: CameraPoseRecord[];
  scaleMetadata: ScaleMetadata | null;
  logStorageKey: string | null;
  durationSec: number | null;
  startedAt: ISODateTime | null;
  finishedAt: ISODateTime | null;
  errorDetail: string | null;
  createdAt: ISODateTime;
}

export type RepresentationKind =
  | "point_cloud"
  | "triangle_mesh"
  | "spatial_graph"
  | "gaussian_splat"
  | "nerf_field"
  | "cad_brep"
  | "voxel_grid";

export interface Representation {
  id: UUID;
  projectId: UUID;
  sceneId: UUID;
  nodeId: UUID | null;
  sourceRunId: UUID | null;
  assetId: UUID;
  kind: RepresentationKind;
  format: string;
  coordinateConvention: CoordinateConventionSpec;
  bounds: BoundingBox3D | null;
  elementCount: number | null;
  isPrimary: boolean;
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}

export interface ProjectVersion {
  id: UUID;
  projectId: UUID;
  sceneId: UUID;
  parentVersionId: UUID | null;
  versionNumber: number;
  label: string | null;
  commitMessage: string | null;
  snapshotUri: string | null;
  operationIds: UUID[];
  createdBy: string | null;
  createdAt: ISODateTime;
}

export type AssetSourceKind =
  | "primitive"
  | "procedural"
  | "parametric"
  | "static_mesh"
  | "imported"
  | "built_in"
  | "user_created";

export type AssetCatalogCategory =
  | "shapes"
  | "architecture"
  | "furniture"
  | "household"
  | "machines"
  | "vehicles"
  | "nature"
  | "people"
  | "construction"
  | "decorative"
  | "primitive"
  | "architectural"
  | "vehicle"
  | "mechanical"
  | "scale_figure";

export type AssetGeometryType =
  | "parametric"
  | "procedural"
  | "mesh_glb"
  | "mesh_ply"
  | "point_cloud"
  | "gaussian_splat"
  | "spatial_graph";

export type AssetParameterFieldType =
  | "number"
  | "integer"
  | "string"
  | "boolean"
  | "enum"
  | "color";

export interface AssetParameterFieldSpec {
  key: string;
  label: string;
  fieldType: AssetParameterFieldType;
  defaultValue: unknown;
  minValue?: number | null;
  maxValue?: number | null;
  step?: number | null;
  unit?: string | null;
  options?: string[];
  affectsGeometry?: boolean;
}

export interface AssetLicenseInfo {
  licenseId: string;
  attribution?: string | null;
  sourceUrl?: string | null;
  commercialAllowed?: boolean;
}

export interface AssetDefinitionSpec {
  id: UUID;
  slug: string;
  name: string;
  sourceKind: AssetSourceKind;
  category: AssetCatalogCategory;
  subcategory: string | null;
  geometryType: AssetGeometryType;
  version: number;
  ownerId: UUID | null;
  projectId: UUID | null;
  sourceAssetId: UUID | null;
  parameterSchema: AssetParameterFieldSpec[];
  defaultParameters: Record<string, unknown>;
  defaultMaterial: Record<string, unknown>;
  thumbnailKey: string | null;
  licenseInfo: AssetLicenseInfo;
  isPublic: boolean;
  tags: string[];
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}
