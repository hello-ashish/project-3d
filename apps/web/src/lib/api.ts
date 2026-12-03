import type {
  AIConversationMessage,
  AIProposal,
  EditOperation,
} from "@stark/operation-schema";
import type { Scene, SceneNode } from "@stark/scene-schema";
import type {
  AICaptureAnalysisReport,
  ArchitecturalComponentType,
  ArchitecturalMaterialType,
  Asset,
  CaptureSet,
  ErrorEnvelope,
  HardwareCapabilities,
  HealthResponse,
  LengthUnit,
  Project,
  ProjectCategory,
  ProjectRole,
  ReconstructionJob,
  ReconstructionRun,
  ReconstructionSettings,
  Representation,
  Transform3D,
  User,
  Vector3,
} from "@stark/shared-types";

import { getClientEnv, getServerApiBaseUrl } from "./env";

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
  }
}

export interface AuthSessionPayload {
  user: User;
  csrfToken: string;
  expiresAt: string;
}

export interface ProjectListPayload {
  items: Project[];
  total: number;
}

export interface ProjectDetailPayload {
  project: Project;
  activeScene: Scene | null;
  sceneCount: number;
  nodeCount: number;
  role: ProjectRole;
}

export interface CreateProjectInput {
  name: string;
  description?: string | null;
  category: ProjectCategory;
  unitSystem: LengthUnit;
  templateId?: string | null;
}

export interface UpdateProjectInput {
  name?: string;
  description?: string | null;
  category?: ProjectCategory;
  status?: "active" | "archived";
}

export interface ProjectCaptureQualitySummary {
  totalAssets: number;
  readyAssets: number;
  blurryCount: number;
  nearDuplicateCount: number;
  exposureIssueCount: number;
  averageSharpness: number | null;
  averageQualityScore: number | null;
  warnings: string[];
}

export interface AssetListPayload {
  items: Asset[];
  total: number;
  qualitySummary: ProjectCaptureQualitySummary;
}

export interface AssetFormatInfo {
  extension: string;
  kind: string;
  mimeTypes: string[];
  supportedForUpload: boolean;
  statusLabel: string;
  notes: string;
}

export interface CaptureSetListPayload {
  items: CaptureSet[];
  total: number;
}

export interface ReconstructionJobDetailPayload {
  job: ReconstructionJob;
  latestRun: ReconstructionRun | null;
  representations: Representation[];
}

export interface ReconstructionJobListPayload {
  items: ReconstructionJobDetailPayload[];
  total: number;
}

export interface PointCloudPreviewPayload {
  totalPoints: number;
  sampledPoints: number;
  points: [number, number, number][];
  colors: [number, number, number][];
}

export interface SceneGraphPayload {
  scene: Scene;
  nodes: SceneNode[];
  representations: Representation[];
  operations: EditOperation[];
  canUndo: boolean;
  canRedo: boolean;
}

export interface UpdateSceneNodeInput {
  name?: string;
  visible?: boolean;
  locked?: boolean;
  parentId?: string | null;
  clearParent?: boolean;
  transform?: Transform3D;
  sortOrder?: number;
}

export type GeometryEditOperationKind =
  | "delete_points"
  | "hide_points"
  | "reveal_points"
  | "crop"
  | "duplicate"
  | "merge"
  | "split"
  | "recalculate_normals"
  | "remove_noise"
  | "voxel_downsample"
  | "transform_points"
  | "recolor";

export interface GeometryEditInput {
  operation: GeometryEditOperationKind;
  nodeId?: string | null;
  nodeIds?: string[];
  indices?: number[];
  minBound?: number[];
  maxBound?: number[];
  nbNeighbors?: number;
  stdRatio?: number;
  voxelSize?: number;
  transform?: Transform3D;
  colorRgb?: number[];
  newName?: string;
}

export interface AIStatusPayload {
  enabled: boolean;
  provider: string;
  model: string | null;
  externalLlmConfigured: boolean;
  reason: string | null;
}

export interface AIHistoryPayload {
  messages: AIConversationMessage[];
  proposals: AIProposal[];
}

export interface AIProposalActionPayload {
  proposal: AIProposal;
  message: AIConversationMessage;
  sceneGraph: SceneGraphPayload | null;
  selectedNodeIds: string[];
  measurementResult: Record<string, unknown> | null;
}

export interface MeshMeasurementsPayload {
  surfaceArea: number;
  isWatertight: boolean;
  volume: number | null;
  vertexCount: number;
  triangleCount: number;
  unitSystem: LengthUnit;
  scaleStatus: string;
}

export function resolveApiUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${getApiBaseUrl()}${path}`;
}

function getApiBaseUrl(): string {
  return typeof window === "undefined"
    ? getServerApiBaseUrl()
    : getClientEnv().apiUrl;
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

let inMemoryCsrfToken: string | null = null;

export function setCsrfTokenHint(token: string | null): void {
  inMemoryCsrfToken = token;
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = readCookie("stark_csrf") ?? inMemoryCsrfToken;
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = `Request failed with status ${res.status}`;
    try {
      const errBody = (await res.json()) as Partial<ErrorEnvelope>;
      if (errBody.error) {
        code = errBody.error.code ?? code;
        message = errBody.error.message ?? message;
      }
    } catch {
      // Ignore JSON parse failures on non-JSON error responses
    }
    throw new ApiClientError(res.status, code, message);
  }

  return (await res.json()) as T;
}

export async function fetchSystemHealth(): Promise<{
  data: HealthResponse | null;
  error: string | null;
}> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/health`, {
      cache: "no-store",
      credentials: "include",
      headers: { Accept: "application/json" },
    });
    const json = (await res.json()) as HealthResponse;
    return { data: json, error: null };
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Unable to reach backend API";
    return { data: null, error: message };
  }
}

export async function registerAccount(input: {
  email: string;
  displayName: string;
  password: string;
}): Promise<AuthSessionPayload> {
  const data = await apiFetch<AuthSessionPayload>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  setCsrfTokenHint(data.csrfToken);
  return data;
}

export async function loginAccount(input: {
  email: string;
  password: string;
}): Promise<AuthSessionPayload> {
  const data = await apiFetch<AuthSessionPayload>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  setCsrfTokenHint(data.csrfToken);
  return data;
}

export async function logoutAccount(): Promise<void> {
  try {
    await apiFetch<{ status: string }>("/api/v1/auth/logout", {
      method: "POST",
    });
  } finally {
    setCsrfTokenHint(null);
  }
}

export async function fetchCurrentSession(): Promise<AuthSessionPayload> {
  const data = await apiFetch<AuthSessionPayload>("/api/v1/auth/me");
  setCsrfTokenHint(data.csrfToken);
  return data;
}

export async function fetchProjects(params: {
  search?: string;
  sortBy?: "name" | "updated_at" | "created_at";
  sortOrder?: "asc" | "desc";
  status?: "active" | "archived" | "all";
}): Promise<ProjectListPayload> {
  const qs = new URLSearchParams();
  if (params.search?.trim()) qs.set("search", params.search.trim());
  if (params.sortBy) qs.set("sortBy", params.sortBy);
  if (params.sortOrder) qs.set("sortOrder", params.sortOrder);
  if (params.status) qs.set("status", params.status);
  const query = qs.toString();
  return apiFetch<ProjectListPayload>(
    `/api/v1/projects${query ? `?${query}` : ""}`
  );
}

export async function fetchProjectDetail(
  projectId: string
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>(`/api/v1/projects/${projectId}`);
}

export async function createProject(
  input: CreateProjectInput
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>("/api/v1/projects", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateProject(
  projectId: string,
  input: UpdateProjectInput
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>(`/api/v1/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await apiFetch<{ status: string; projectId: string }>(
    `/api/v1/projects/${projectId}`,
    { method: "DELETE" }
  );
}

export async function duplicateProject(
  projectId: string
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>(
    `/api/v1/projects/${projectId}/duplicate`,
    { method: "POST" }
  );
}

export async function fetchAssetFormats(
  projectId: string
): Promise<AssetFormatInfo[]> {
  return apiFetch<AssetFormatInfo[]>(
    `/api/v1/projects/${projectId}/assets/formats`
  );
}

export async function fetchAssets(
  projectId: string,
  params: {
    search?: string;
    captureSetId?: string | null;
    qualityFilter?: "all" | "good" | "issues";
    sortBy?: "created_at" | "filename" | "file_size" | "sharpness" | "quality_score";
    sortOrder?: "asc" | "desc";
  }
): Promise<AssetListPayload> {
  const qs = new URLSearchParams();
  if (params.search?.trim()) qs.set("search", params.search.trim());
  if (params.captureSetId) qs.set("captureSetId", params.captureSetId);
  if (params.qualityFilter) qs.set("qualityFilter", params.qualityFilter);
  if (params.sortBy) qs.set("sortBy", params.sortBy);
  if (params.sortOrder) qs.set("sortOrder", params.sortOrder);
  const query = qs.toString();
  return apiFetch<AssetListPayload>(
    `/api/v1/projects/${projectId}/assets${query ? `?${query}` : ""}`
  );
}

export function uploadAssetWithProgress(params: {
  projectId: string;
  file: File;
  captureSetId?: string | null;
  allowDuplicate?: boolean;
  onProgress: (percent: number) => void;
}): { promise: Promise<Asset>; abort: () => void } {
  const xhr = new XMLHttpRequest();

  const promise = new Promise<Asset>((resolve, reject) => {
    const qs = params.allowDuplicate ? "?allowDuplicate=true" : "";
    const url = `${getApiBaseUrl()}/api/v1/projects/${params.projectId}/assets${qs}`;

    xhr.open("POST", url, true);
    xhr.withCredentials = true;

    const csrf = readCookie("stark_csrf") ?? inMemoryCsrfToken;
    if (csrf) {
      xhr.setRequestHeader("X-CSRF-Token", csrf);
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
        params.onProgress(pct);
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as Asset);
        } catch {
          reject(new ApiClientError(xhr.status, "PARSE_ERROR", "Invalid JSON response."));
        }
        return;
      }

      let code = `HTTP_${xhr.status}`;
      let message = `Upload failed with status ${xhr.status}`;
      try {
        const body = JSON.parse(xhr.responseText) as Partial<ErrorEnvelope>;
        if (body.error) {
          code = body.error.code ?? code;
          message = body.error.message ?? message;
        }
      } catch {
        // Ignore parse errors
      }
      reject(new ApiClientError(xhr.status, code, message));
    };

    xhr.onerror = () => {
      reject(new ApiClientError(0, "NETWORK_ERROR", "Network error during upload."));
    };

    xhr.onabort = () => {
      reject(new ApiClientError(0, "UPLOAD_CANCELLED", "Upload cancelled by user."));
    };

    const formData = new FormData();
    formData.append("file", params.file);
    if (params.captureSetId) {
      formData.append("captureSetId", params.captureSetId);
    }
    xhr.send(formData);
  });

  return {
    promise,
    abort: () => xhr.abort(),
  };
}

export async function deleteAsset(
  projectId: string,
  assetId: string
): Promise<void> {
  await apiFetch<{ status: string; assetId: string }>(
    `/api/v1/projects/${projectId}/assets/${assetId}`,
    { method: "DELETE" }
  );
}

export async function batchDeleteAssets(
  projectId: string,
  assetIds: string[]
): Promise<{ deletedCount: number }> {
  return apiFetch<{ deletedCount: number }>(
    `/api/v1/projects/${projectId}/assets/batch-delete`,
    {
      method: "POST",
      body: JSON.stringify({ assetIds }),
    }
  );
}

export async function fetchCaptureSets(
  projectId: string
): Promise<CaptureSetListPayload> {
  return apiFetch<CaptureSetListPayload>(
    `/api/v1/projects/${projectId}/capture-sets`
  );
}

export async function createCaptureSet(
  projectId: string,
  input: { name: string; description?: string | null; assetIds?: string[] }
): Promise<CaptureSet> {
  return apiFetch<CaptureSet>(`/api/v1/projects/${projectId}/capture-sets`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateCaptureSet(
  projectId: string,
  captureSetId: string,
  input: { name?: string; description?: string | null }
): Promise<CaptureSet> {
  return apiFetch<CaptureSet>(
    `/api/v1/projects/${projectId}/capture-sets/${captureSetId}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export async function addAssetsToCaptureSet(
  projectId: string,
  captureSetId: string,
  assetIds: string[]
): Promise<CaptureSet> {
  return apiFetch<CaptureSet>(
    `/api/v1/projects/${projectId}/capture-sets/${captureSetId}/assets`,
    {
      method: "POST",
      body: JSON.stringify({ assetIds }),
    }
  );
}

export async function removeAssetsFromCaptureSet(
  projectId: string,
  captureSetId: string,
  assetIds: string[]
): Promise<CaptureSet> {
  return apiFetch<CaptureSet>(
    `/api/v1/projects/${projectId}/capture-sets/${captureSetId}/assets`,
    {
      method: "DELETE",
      body: JSON.stringify({ assetIds }),
    }
  );
}

export async function deleteCaptureSet(
  projectId: string,
  captureSetId: string
): Promise<void> {
  await apiFetch<{ status: string; captureSetId: string }>(
    `/api/v1/projects/${projectId}/capture-sets/${captureSetId}`,
    { method: "DELETE" }
  );
}

export async function analyzeCaptureSetWithAI(
  projectId: string,
  captureSetId: string
): Promise<AICaptureAnalysisReport> {
  return apiFetch<AICaptureAnalysisReport>(
    `/api/v1/projects/${projectId}/capture-sets/${captureSetId}/ai-analyze`,
    { method: "POST" }
  );
}

export async function fetchReconstructionCapabilities(): Promise<HardwareCapabilities> {
  return apiFetch<HardwareCapabilities>("/api/v1/reconstruction/capabilities");
}

export async function fetchReconstructions(
  projectId: string
): Promise<ReconstructionJobListPayload> {
  return apiFetch<ReconstructionJobListPayload>(
    `/api/v1/projects/${projectId}/reconstructions`
  );
}

export async function startReconstruction(
  projectId: string,
  input: {
    captureSetId?: string | null;
    assetIds?: string[];
    settings: Partial<ReconstructionSettings>;
  }
): Promise<ReconstructionJobDetailPayload> {
  return apiFetch<ReconstructionJobDetailPayload>(
    `/api/v1/projects/${projectId}/reconstructions`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function cancelReconstruction(
  projectId: string,
  jobId: string
): Promise<ReconstructionJobDetailPayload> {
  return apiFetch<ReconstructionJobDetailPayload>(
    `/api/v1/projects/${projectId}/reconstructions/${jobId}/cancel`,
    { method: "POST" }
  );
}

export async function retryReconstruction(
  projectId: string,
  jobId: string
): Promise<ReconstructionJobDetailPayload> {
  return apiFetch<ReconstructionJobDetailPayload>(
    `/api/v1/projects/${projectId}/reconstructions/${jobId}/retry`,
    { method: "POST" }
  );
}

export async function fetchReconstructionLogs(
  projectId: string,
  jobId: string
): Promise<{ logText: string }> {
  return apiFetch<{ logText: string }>(
    `/api/v1/projects/${projectId}/reconstructions/${jobId}/logs`
  );
}

export async function fetchReconstructionPreviewPoints(
  projectId: string,
  jobId: string
): Promise<PointCloudPreviewPayload> {
  return apiFetch<PointCloudPreviewPayload>(
    `/api/v1/projects/${projectId}/reconstructions/${jobId}/preview-points`
  );
}

export function getReconstructionEventsUrl(
  projectId: string,
  jobId: string
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/reconstructions/${jobId}/events`;
}

export function getReconstructionArtifactUrl(
  projectId: string,
  jobId: string,
  artifactName:
    | "sparse_ply"
    | "raw_point_cloud"
    | "processed_point_cloud"
    | "mesh_ply"
    | "mesh_glb"
    | "spatial_graph"
    | "gaussian_splat"
    | "cameras"
    | "quality_report"
    | "manifest"
    | "log"
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/reconstructions/${jobId}/artifacts/${artifactName}`;
}

export async function fetchSceneGraph(
  projectId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(`/api/v1/projects/${projectId}/scene`);
}

export async function updateSceneNode(
  projectId: string,
  nodeId: string,
  input: UpdateSceneNodeInput
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export async function undoSceneOperation(
  projectId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/undo`,
    { method: "POST" }
  );
}

export async function redoSceneOperation(
  projectId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/redo`,
    { method: "POST" }
  );
}

export function getRepresentationContentUrl(
  projectId: string,
  repId: string
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/representations/${repId}/content`;
}

export async function createSceneGroup(
  projectId: string,
  input: { name: string; parentId?: string | null }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(`/api/v1/projects/${projectId}/scene/groups`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function createAnnotationNode(
  projectId: string,
  input: {
    label: string;
    note?: string | null;
    position: { x: number; y: number; z: number };
    parentId?: string | null;
    scaleStatus?: string | null;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/annotations`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function deleteSceneNode(
  projectId: string,
  nodeId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}`,
    { method: "DELETE" }
  );
}

export async function executeGeometryEdit(
  projectId: string,
  input: GeometryEditInput
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/geometry/edit`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function fetchRepresentationMeasurements(
  projectId: string,
  repId: string
): Promise<MeshMeasurementsPayload> {
  return apiFetch<MeshMeasurementsPayload>(
    `/api/v1/projects/${projectId}/representations/${repId}/measurements`
  );
}

export async function fetchAIStatus(projectId: string): Promise<AIStatusPayload> {
  return apiFetch<AIStatusPayload>(`/api/v1/projects/${projectId}/ai/status`);
}

export async function fetchAIHistory(projectId: string): Promise<AIHistoryPayload> {
  return apiFetch<AIHistoryPayload>(`/api/v1/projects/${projectId}/ai/history`);
}

export async function proposeAIOperation(
  projectId: string,
  input: {
    prompt: string;
    selectedNodeIds?: string[];
    selectedPointIndices?: number[];
    clarifyNodeIds?: string[];
    contextScope?: string;
    autoApprove?: boolean;
  }
): Promise<AIProposalActionPayload> {
  return apiFetch<AIProposalActionPayload>(
    `/api/v1/projects/${projectId}/ai/propose`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function streamProposeAIOperation(
  projectId: string,
  input: {
    prompt: string;
    selectedNodeIds?: string[];
    selectedPointIndices?: number[];
    clarifyNodeIds?: string[];
    contextScope?: string;
    autoApprove?: boolean;
  },
  onStage?: (stage: string, message: string) => void
): Promise<AIProposalActionPayload> {
  const headers = new Headers({
    Accept: "application/x-ndjson",
    "Content-Type": "application/json",
  });
  const csrf = readCookie("stark_csrf") ?? inMemoryCsrfToken;
  if (csrf) {
    headers.set("X-CSRF-Token", csrf);
  }
  const res = await fetch(`${getApiBaseUrl()}/api/v1/projects/${projectId}/ai/propose/stream`, {
    method: "POST",
    headers,
    body: JSON.stringify(input),
    credentials: "include",
    cache: "no-store",
  });
  if (!res.ok || !res.body) {
    return proposeAIOperation(projectId, input);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: AIProposalActionPayload | null = null;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const evt = JSON.parse(trimmed) as {
          stage?: string;
          message?: string;
          result?: AIProposalActionPayload;
        };
        if (evt.stage && evt.message && onStage) {
          onStage(evt.stage, evt.message);
        }
        if (evt.stage === "complete" && evt.result) {
          finalResult = evt.result;
        }
      } catch {
        // Ignore partial chunk JSON lines
      }
    }
  }
  if (!finalResult) {
    throw new ApiClientError(500, "AI_STREAM_INCOMPLETE", "AI stream ended before returning a proposal.");
  }
  return finalResult;
}

export async function resetAIConversation(
  projectId: string
): Promise<{ reset: boolean; sceneId: string }> {
  return apiFetch<{ reset: boolean; sceneId: string }>(
    `/api/v1/projects/${projectId}/ai/reset`,
    { method: "POST" }
  );
}

export async function approveAIProposal(
  projectId: string,
  proposalId: string,
  operationIndices?: number[],
  variationIndex?: number
): Promise<AIProposalActionPayload> {
  const bodyObj: Record<string, unknown> = {};
  if (operationIndices !== undefined) {
    bodyObj.operationIndices = operationIndices;
  }
  if (variationIndex !== undefined) {
    bodyObj.variationIndex = variationIndex;
  }
  return apiFetch<AIProposalActionPayload>(
    `/api/v1/projects/${projectId}/ai/proposals/${proposalId}/approve`,
    {
      method: "POST",
      body: Object.keys(bodyObj).length > 0 ? JSON.stringify(bodyObj) : undefined,
    }
  );
}

export async function reapplyAIProposal(
  projectId: string,
  proposalId: string
): Promise<AIProposalActionPayload> {
  return apiFetch<AIProposalActionPayload>(
    `/api/v1/projects/${projectId}/ai/proposals/${proposalId}/reapply`,
    { method: "POST" }
  );
}

export async function rejectAIProposal(
  projectId: string,
  proposalId: string
): Promise<AIProposalActionPayload> {
  return apiFetch<AIProposalActionPayload>(
    `/api/v1/projects/${projectId}/ai/proposals/${proposalId}/reject`,
    { method: "POST" }
  );
}

export interface ReconstructionBenchmarkPayload {
  projectId: string;
  totalBenchmarkedRuns: number;
  runs: Array<{
    jobId: string;
    runId: string;
    engine: string;
    profile: string;
    status: string;
    durationSec: number | null;
    registeredImages: number | null;
    validImages: number | null;
    cameraCoverage: number | null;
    sparsePoints: number | null;
    densePoints: number | null;
    processedPoints: number | null;
    meshTriangles: number | null;
    scaleStatus: string | null;
    colmapVersion: string | null;
    createdAt: string;
  }>;
}

export async function fetchReconstructionBenchmark(
  projectId: string
): Promise<ReconstructionBenchmarkPayload> {
  return apiFetch<ReconstructionBenchmarkPayload>(
    `/api/v1/projects/${projectId}/reconstructions/benchmark`
  );
}

export async function fetchProjectTaxonomy(
  projectId: string
): Promise<{ projectCategory: string; categories: string[] }> {
  return apiFetch<{ projectCategory: string; categories: string[] }>(
    `/api/v1/projects/${projectId}/representations/taxonomy`
  );
}

export async function generateRepresentation(
  projectId: string,
  input: {
    sourceNodeId: string;
    targetKind: "triangle_mesh" | "spatial_graph" | "gaussian_splat";
    meshMethod?: "poisson" | "ball_pivoting";
    simplifyTargetTriangles?: number;
    maxGraphNeighbors?: number;
    generateTextures?: boolean;
    textureResolution?: 512 | 1024 | 2048;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/representations/generate`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function importRepresentationFile(
  projectId: string,
  file: File,
  kind: "gaussian_splat" | "triangle_mesh" | "point_cloud",
  name?: string
): Promise<SceneGraphPayload> {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", kind);
  if (name) form.append("name", name);
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/representations/import`,
    {
      method: "POST",
      body: form,
    }
  );
}

export async function segmentProjectScene(
  projectId: string,
  input: {
    nodeId?: string | null;
    assetId?: string | null;
    promptBox?: number[] | null;
    promptPoint?: number[] | null;
    extractComponents?: boolean;
    textureResolution?: 512 | 1024 | 2048;
  }
): Promise<{
  sceneGraph: SceneGraphPayload;
  imageMaskPreview: Record<string, unknown> | null;
  createdSegments: number;
  taxonomyChoices: string[];
}> {
  return apiFetch(
    `/api/v1/projects/${projectId}/representations/segment`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function correctSegmentNode(
  projectId: string,
  nodeId: string,
  input: { predictedCategory: string; newName?: string; note?: string }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/representations/segments/${nodeId}/correct`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export async function alignRepresentationNodes(
  projectId: string,
  input: {
    sourceNodeId: string;
    targetNodeId: string;
    mode?: "icp" | "explicit";
    transform?: Transform3D;
  }
): Promise<{ sceneGraph: SceneGraphPayload; alignment: Record<string, unknown> }> {
  return apiFetch(
    `/api/v1/projects/${projectId}/representations/align`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function createArchitecturalComponent(
  projectId: string,
  input: {
    componentType: ArchitecturalComponentType;
    name?: string;
    width?: number;
    height?: number;
    thickness?: number;
    position?: Vector3;
    rotationDeg?: Vector3;
    material?: ArchitecturalMaterialType;
    colorRgb?: number[];
    parentId?: string | null;
    variant?: string;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/components`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function updateArchitecturalComponent(
  projectId: string,
  nodeId: string,
  input: {
    componentType?: ArchitecturalComponentType;
    name?: string;
    width?: number;
    height?: number;
    thickness?: number;
    position?: Vector3;
    rotationDeg?: Vector3;
    material?: ArchitecturalMaterialType;
    colorRgb?: number[];
    variant?: string;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/components/${nodeId}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export function getSceneExportGlbUrl(projectId: string): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/scene/export/glb`;
}

export async function downloadAuthenticatedFile(
  url: string,
  fallbackFilename: string
): Promise<void> {
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) {
    let msg = `Download failed (${res.status})`;
    try {
      const payload = await res.json();
      msg = payload?.error?.message || msg;
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") ?? "";
  const match = /filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i.exec(cd);
  const filename = match?.[1]?.trim() || fallbackFilename;
  const objUrl = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(objUrl), 2500);
  }
}

// ---------- Phase 1: STARK 3D Elements Library ----------

export interface LibrarySubcategory {
  id: string;
  name: string;
  assetCount: number;
}

export interface LibraryCategory {
  id: string;
  name: string;
  description: string;
  assetCount: number;
  subcategories: LibrarySubcategory[];
}

export interface LibraryCategoriesPayload {
  categories: LibraryCategory[];
  totalAssets: number;
}

export interface LibraryAssetVariant {
  id: string;
  name: string;
  overrides: Record<string, unknown>;
}

export interface LibraryAssetItem {
  id: string;
  slug: string;
  name: string;
  description: string;
  categoryId: string;
  subcategoryId: string | null;
  assetType: string;
  geometryType: string;
  version: number;
  defaultDimensions: Record<string, number>;
  parameterSchema: Array<Record<string, unknown>>;
  defaultParameters: Record<string, unknown>;
  defaultMaterial: Record<string, unknown>;
  materialSlots: Array<Record<string, unknown>>;
  variants: LibraryAssetVariant[];
  polygonCount: number;
  lodLevels?: string[];
  lodTriangleCounts?: Record<string, number>;
  pivot?: string;
  boundingBox?: Record<string, unknown> | null;
  quality?: Record<string, unknown>;
  sourceType: string;
  licenseId: string;
  licenseInfo?: Record<string, unknown>;
  popularityScore: number;
  tags: string[];
  thumbnailUrl: string;
  modelUrl: string;
  isFavorite: boolean;
  recentUseCount: number;
  lastUsedAt: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface LibraryAssetListPayload {
  items: LibraryAssetItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface InstantiateLibraryAssetInput {
  assetId: string;
  name?: string;
  parentId?: string | null;
  variantId?: string | null;
  lod?: "high" | "medium" | "low";
  position?: Vector3;
  rotationDeg?: Vector3;
  parametricConfig?: Record<string, unknown>;
  materialOverrides?: Record<string, unknown>;
  instanceProperties?: Record<string, unknown>;
}

export interface InstantiateLibraryAssetPayload {
  insertedNodeId: string;
  assetDefinitionId: string;
  sceneGraph: SceneGraphPayload;
}

export function getLibraryAssetThumbnailUrl(assetId: string): string {
  return `${getApiBaseUrl()}/api/v1/library/assets/${assetId}/thumbnail`;
}

export function getLibraryAssetModelUrl(
  assetId: string,
  variantId?: string | null,
  lod: "high" | "medium" | "low" = "high"
): string {
  const qs = new URLSearchParams();
  if (variantId) qs.set("variant_id", variantId);
  if (lod && lod !== "high") qs.set("lod", lod);
  const query = qs.toString();
  const base = `${getApiBaseUrl()}/api/v1/library/assets/${assetId}/model`;
  return query ? `${base}?${query}` : base;
}

export async function fetchLibraryCategories(): Promise<LibraryCategoriesPayload> {
  return apiFetch<LibraryCategoriesPayload>("/api/v1/library/categories");
}

export async function fetchLibraryAssets(params: {
  q?: string;
  category?: string | null;
  subcategory?: string | null;
  assetType?: string | null;
  license?: string | null;
  format?: string | null;
  filter?: "all" | "favorites" | "recent" | "popular" | "new" | "user_uploads";
  projectId?: string | null;
  sort?:
    | "popular"
    | "recently_used"
    | "most_used"
    | "favorites"
    | "name_asc"
    | "name_desc"
    | "newest";
  page?: number;
  pageSize?: number;
}): Promise<LibraryAssetListPayload> {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.category && params.category !== "all")
    qs.set("category", params.category);
  if (params.subcategory && params.subcategory !== "all")
    qs.set("subcategory", params.subcategory);
  if (params.assetType && params.assetType !== "all")
    qs.set("asset_type", params.assetType);
  if (params.license && params.license !== "all")
    qs.set("license", params.license);
  if (params.format && params.format !== "all")
    qs.set("format", params.format);
  if (params.filter) qs.set("filter", params.filter);
  if (params.projectId) qs.set("project_id", params.projectId);
  if (params.sort) qs.set("sort", params.sort);
  if (params.page) qs.set("page", String(params.page));
  if (params.pageSize) qs.set("page_size", String(params.pageSize));
  const path = params.q ? "/api/v1/library/search" : "/api/v1/library/assets";
  return apiFetch<LibraryAssetListPayload>(`${path}?${qs.toString()}`);
}

export async function fetchLibraryAssetDetail(
  assetId: string,
  projectId?: string | null
): Promise<LibraryAssetItem> {
  const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
  return apiFetch<LibraryAssetItem>(`/api/v1/library/assets/${assetId}${qs}`);
}

export async function addLibraryFavorite(
  assetId: string
): Promise<{ assetId: string; isFavorite: boolean }> {
  return apiFetch(`/api/v1/users/favorites`, {
    method: "POST",
    body: JSON.stringify({ assetId }),
  });
}

export async function removeLibraryFavorite(
  assetId: string
): Promise<{ assetId: string; isFavorite: boolean }> {
  return apiFetch(`/api/v1/users/favorites/${assetId}`, {
    method: "DELETE",
  });
}

export async function instantiateLibraryAsset(
  projectId: string,
  input: InstantiateLibraryAssetInput
): Promise<InstantiateLibraryAssetPayload> {
  return apiFetch<InstantiateLibraryAssetPayload>(
    `/api/v1/projects/${projectId}/scene/instances`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

// ---------- Phase 2: Parametric Object Parameter Updates & Wall Openings ----------

export async function updateNodeParameters(
  projectId: string,
  nodeId: string,
  input: {
    parametricConfig: Record<string, unknown>;
    materialOverrides?: Record<string, unknown>;
    name?: string;
    transform?: Transform3D;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/parameters`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export interface AddWallOpeningInput {
  type: "door" | "window" | "opening";
  xOffset: number;
  sillHeight?: number;
  width: number;
  height: number;
  panes?: number;
  frameThickness?: number;
  openingDirection?: string;
}

export async function addWallOpening(
  projectId: string,
  nodeId: string,
  input: AddWallOpeningInput
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/openings`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function deleteWallOpening(
  projectId: string,
  nodeId: string,
  openingId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/openings/${openingId}`,
    {
      method: "DELETE",
    }
  );
}

// ---------- Phase 3: Arrangement, Grouping, Batch Transform & Alignment ----------

export type AlignDistributeMode =
  | "left"
  | "right"
  | "front"
  | "back"
  | "top"
  | "bottom"
  | "center_x"
  | "center_y"
  | "center_z"
  | "distribute_x"
  | "distribute_y"
  | "distribute_z";

export async function duplicateSceneNode(
  projectId: string,
  nodeId: string,
  input?: { offset?: Vector3; name?: string }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/duplicate`,
    {
      method: "POST",
      body: JSON.stringify(input ?? {}),
    }
  );
}

export async function groupSceneNodes(
  projectId: string,
  input: { nodeIds: string[]; name?: string }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(`/api/v1/projects/${projectId}/scene/group`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function ungroupSceneNode(
  projectId: string,
  groupNodeId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/ungroup`,
    {
      method: "POST",
      body: JSON.stringify({ groupNodeId }),
    }
  );
}

export async function batchTransformNodes(
  projectId: string,
  updates: Array<{ nodeId: string; transform: Transform3D }>
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/batch-transform`,
    {
      method: "POST",
      body: JSON.stringify({ updates }),
    }
  );
}

export async function alignDistributeNodes(
  projectId: string,
  nodeIds: string[],
  mode: AlignDistributeMode
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(`/api/v1/projects/${projectId}/scene/align`, {
    method: "POST",
    body: JSON.stringify({ nodeIds, mode }),
  });
}

export interface PasteNodeSnapshotInput {
  sourceId?: string | null;
  parentId?: string | null;
  name: string;
  nodeType: string;
  transform: Transform3D;
  visible?: boolean;
  locked?: boolean;
  representationId?: string | null;
  assetDefinitionId?: string | null;
  assetVersion?: number | null;
  geometryType?: string | null;
  parametricConfig?: Record<string, unknown> | null;
  materialOverrides?: Record<string, unknown> | null;
  instanceProperties?: Record<string, unknown> | null;
  bounds?: Record<string, unknown> | null;
  sortOrder?: number;
  metadata?: Record<string, unknown>;
}

export function nodeToPasteSnapshot(n: SceneNode): PasteNodeSnapshotInput {
  return {
    sourceId: n.id,
    parentId: n.parentId ?? null,
    name: n.name,
    nodeType: n.nodeType,
    transform: n.transform ?? {
      translation: { x: 0, y: 0, z: 0 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      scale: { x: 1, y: 1, z: 1 },
    },
    visible: n.visible,
    locked: false,
    representationId: n.representationId ?? null,
    assetDefinitionId: n.assetDefinitionId ?? null,
    assetVersion: n.assetVersion ?? null,
    geometryType: n.geometryType ?? null,
    parametricConfig: n.parametricConfig ?? null,
    materialOverrides: n.materialOverrides ?? null,
    instanceProperties: n.instanceProperties ?? null,
    bounds: (n.bounds as Record<string, unknown> | null) ?? null,
    sortOrder: n.sortOrder ?? 25,
    metadata: n.metadata ?? {},
  };
}

export async function pasteSceneNodes(
  projectId: string,
  items: PasteNodeSnapshotInput[],
  offset?: Vector3
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/paste`,
    {
      method: "POST",
      body: JSON.stringify({
        items,
        ...(offset ? { offset } : {}),
      }),
    }
  );
}

export async function replaceNodeAsset(
  projectId: string,
  nodeId: string,
  input: {
    libraryAssetId: string;
    preserveName?: boolean;
    preserveMaterials?: boolean;
    variantId?: string | null;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/replace-asset`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function makeComponentUnique(
  projectId: string,
  nodeId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/make-unique`,
    { method: "POST" }
  );
}

export async function syncComponentInstances(
  projectId: string,
  nodeId: string,
  overridePolicy: "preserve_instance_materials" | "sync_all" = "preserve_instance_materials"
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/sync-instances`,
    {
      method: "POST",
      body: JSON.stringify({ overridePolicy }),
    }
  );
}

export async function switchComponentVariant(
  projectId: string,
  nodeId: string,
  input: {
    variantId: string;
    preserveCustomMaterial?: boolean;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/switch-variant`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function resetInstanceToMaster(
  projectId: string,
  nodeId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/nodes/${nodeId}/reset-to-master`,
    { method: "POST" }
  );
}

export interface ComponentPartSpec {
  id: string;
  parentId?: string | null;
  name: string;
  visible?: boolean;
  librarySlug?: string | null;
  transform?: Record<string, unknown>;
  materialOverrides?: Record<string, unknown>;
}

export interface ComponentMasterDetailPayload {
  id: string;
  slug: string;
  name: string;
  description: string;
  categoryId: string;
  geometryType: string;
  sourceKind: string;
  sourceType: string;
  version: number;
  isOwner: boolean;
  isPublic: boolean;
  licenseId: string;
  provenance: Record<string, unknown>;
  defaultDimensions: Record<string, number>;
  parameterSchema: Array<Record<string, unknown>>;
  defaultParameters: Record<string, unknown>;
  defaultMaterial: Record<string, unknown>;
  materialSlots: Array<Record<string, unknown>>;
  variants: LibraryAssetVariant[];
  componentParts: ComponentPartSpec[];
  thumbnailUrl: string;
  createdAt: string;
  updatedAt: string;
}

export interface UpdateMasterComponentInput {
  name?: string;
  description?: string;
  defaultParameters?: Record<string, unknown>;
  defaultMaterial?: Record<string, unknown>;
  variants?: LibraryAssetVariant[];
  componentParts?: ComponentPartSpec[];
  addPrimitivePart?: {
    primitiveType?: string;
    name?: string;
    offset?: { x: number; y: number; z: number };
    scale?: { x: number; y: number; z: number };
    colorHex?: string;
  };
  removePartId?: string;
  propagateToScene?: boolean;
  overridePolicy?: "preserve_instance_materials" | "sync_all";
}

export async function fetchMasterComponentDetail(
  projectId: string,
  assetDefId: string
): Promise<ComponentMasterDetailPayload> {
  return apiFetch<ComponentMasterDetailPayload>(
    `/api/v1/projects/${projectId}/components/${encodeURIComponent(assetDefId)}`
  );
}

export async function updateMasterComponent(
  projectId: string,
  assetDefId: string,
  input: UpdateMasterComponentInput
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/components/${encodeURIComponent(assetDefId)}/update-master`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function replaceAllComponentInstances(
  projectId: string,
  input: {
    sourceAssetDefinitionId: string;
    targetLibraryAssetId: string;
    preserveMaterials?: boolean;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/components/replace-all`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function createFloorplanWall(
  projectId: string,
  input: {
    ax: number;
    az: number;
    bx: number;
    bz: number;
    height?: number;
    thickness?: number;
    interior?: boolean;
    material?: string;
    elevation?: number;
    floorLevel?: number;
    name?: string;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/floorplan/wall`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function splitFloorplanWall(
  projectId: string,
  nodeId: string,
  input: { splitT: number }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/floorplan/wall/${nodeId}/split`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function createFloorplanRoom(
  projectId: string,
  input: {
    centerX?: number;
    centerZ?: number;
    width?: number;
    depth?: number;
    wallHeight?: number;
    wallThickness?: number;
    elevation?: number;
    floorLevel?: number;
    roomType?: string;
    floorMaterial?: string;
    wallMaterial?: string;
    includeCeiling?: boolean;
    polygonPoints?: Array<{ x: number; z: number }>;
    name?: string;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/floorplan/room`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function executeBooleanCsg(
  projectId: string,
  input: {
    primaryNodeId: string;
    secondaryNodeId: string;
    operation: "union" | "subtract" | "intersect";
    deleteInputs?: boolean;
    name?: string;
  }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/boolean`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

// ---------- Phase 10: Collaboration, Comments, Views, Renders & Share Links ----------

export interface ProjectMemberItem {
  id: string;
  userId: string;
  email: string;
  displayName: string;
  role: ProjectRole;
  createdAt: string;
}

export interface ProjectCommentItem {
  id: string;
  projectId: string;
  sceneId: string;
  nodeId: string | null;
  parentCommentId: string | null;
  authorId: string;
  authorName: string;
  anchorPosition: Vector3 | null;
  body: string;
  resolved: boolean;
  createdAt: string;
}

export interface CameraViewItem {
  id: string;
  projectId: string;
  sceneId: string;
  name: string;
  description?: string | null;
  position: Vector3;
  target: Vector3;
  fov: number;
  cameraMode: string;
  renderMode: string;
  sortOrder: number;
  createdAt: string;
}

export interface ProjectShareItem {
  id: string;
  projectId: string;
  token: string;
  label: string;
  role: ProjectRole;
  allowEmbed: boolean;
  allowDownload: boolean;
  revoked: boolean;
  createdAt: string;
}

export interface ProjectRenderItem {
  id: string;
  projectId: string;
  sceneId: string;
  title: string;
  width: number;
  height: number;
  imageUrl: string;
  createdAt: string;
}

export interface PresenceParticipantItem {
  userId: string;
  displayName: string;
  color: string;
  cursorPosition: Vector3 | null;
  selectedNodeIds: string[];
  updatedAt: string;
}

export interface PublicSharedViewerPayload {
  share: ProjectShareItem;
  projectName: string;
  unitSystem: LengthUnit;
  scene: SceneGraphPayload;
  views: CameraViewItem[];
  comments: ProjectCommentItem[];
}

export async function fetchProjectMembers(
  projectId: string
): Promise<ProjectMemberItem[]> {
  return apiFetch<ProjectMemberItem[]>(
    `/api/v1/projects/${projectId}/members`
  );
}

export async function inviteProjectMember(
  projectId: string,
  input: { email: string; role: ProjectRole }
): Promise<ProjectMemberItem> {
  return apiFetch<ProjectMemberItem>(
    `/api/v1/projects/${projectId}/members`,
    { method: "POST", body: JSON.stringify(input) }
  );
}

export async function updateProjectMemberRole(
  projectId: string,
  memberId: string,
  role: ProjectRole
): Promise<ProjectMemberItem> {
  return apiFetch<ProjectMemberItem>(
    `/api/v1/projects/${projectId}/members/${memberId}`,
    { method: "PATCH", body: JSON.stringify({ role }) }
  );
}

export async function removeProjectMember(
  projectId: string,
  memberId: string
): Promise<void> {
  await apiFetch<void>(`/api/v1/projects/${projectId}/members/${memberId}`, {
    method: "DELETE",
  });
}

export async function fetchProjectComments(
  projectId: string
): Promise<ProjectCommentItem[]> {
  return apiFetch<ProjectCommentItem[]>(
    `/api/v1/projects/${projectId}/comments`
  );
}

export async function createProjectComment(
  projectId: string,
  input: {
    nodeId?: string | null;
    parentCommentId?: string | null;
    anchorPosition?: Vector3 | null;
    body: string;
  }
): Promise<ProjectCommentItem> {
  return apiFetch<ProjectCommentItem>(
    `/api/v1/projects/${projectId}/comments`,
    { method: "POST", body: JSON.stringify(input) }
  );
}

export async function updateProjectComment(
  projectId: string,
  commentId: string,
  input: { body?: string; resolved?: boolean }
): Promise<ProjectCommentItem> {
  return apiFetch<ProjectCommentItem>(
    `/api/v1/projects/${projectId}/comments/${commentId}`,
    { method: "PATCH", body: JSON.stringify(input) }
  );
}

export async function deleteProjectComment(
  projectId: string,
  commentId: string
): Promise<void> {
  await apiFetch<void>(
    `/api/v1/projects/${projectId}/comments/${commentId}`,
    { method: "DELETE" }
  );
}

export async function fetchCameraViews(
  projectId: string
): Promise<CameraViewItem[]> {
  return apiFetch<CameraViewItem[]>(`/api/v1/projects/${projectId}/views`);
}

export async function createCameraView(
  projectId: string,
  input: {
    name: string;
    description?: string | null;
    position: Vector3;
    target: Vector3;
    fov?: number;
    cameraMode?: string;
    renderMode?: string;
  }
): Promise<CameraViewItem> {
  return apiFetch<CameraViewItem>(`/api/v1/projects/${projectId}/views`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function deleteCameraView(
  projectId: string,
  viewId: string
): Promise<void> {
  await apiFetch<void>(`/api/v1/projects/${projectId}/views/${viewId}`, {
    method: "DELETE",
  });
}

export async function fetchProjectRenders(
  projectId: string
): Promise<ProjectRenderItem[]> {
  return apiFetch<ProjectRenderItem[]>(
    `/api/v1/projects/${projectId}/renders`
  );
}

export async function createProjectRender(
  projectId: string,
  input: { title: string; width: number; height: number; imageDataUrl: string }
): Promise<ProjectRenderItem> {
  return apiFetch<ProjectRenderItem>(`/api/v1/projects/${projectId}/renders`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getProjectRenderImageUrl(
  projectId: string,
  renderId: string
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/renders/${renderId}/image`;
}

export async function deleteProjectRender(
  projectId: string,
  renderId: string
): Promise<void> {
  await apiFetch<void>(`/api/v1/projects/${projectId}/renders/${renderId}`, {
    method: "DELETE",
  });
}

export async function fetchProjectShares(
  projectId: string
): Promise<ProjectShareItem[]> {
  return apiFetch<ProjectShareItem[]>(`/api/v1/projects/${projectId}/shares`);
}

export async function createProjectShare(
  projectId: string,
  input: { label?: string; allowEmbed?: boolean; allowDownload?: boolean }
): Promise<ProjectShareItem> {
  return apiFetch<ProjectShareItem>(`/api/v1/projects/${projectId}/shares`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function revokeProjectShare(
  projectId: string,
  shareId: string
): Promise<void> {
  await apiFetch<void>(`/api/v1/projects/${projectId}/shares/${shareId}`, {
    method: "DELETE",
  });
}

export async function fetchPublicSharedProject(
  token: string
): Promise<PublicSharedViewerPayload> {
  return apiFetch<PublicSharedViewerPayload>(
    `/api/v1/public/shares/${encodeURIComponent(token)}`
  );
}

export function getPublicSharedRepresentationUrl(
  token: string,
  repId: string
): string {
  return `${getApiBaseUrl()}/api/v1/public/shares/${encodeURIComponent(token)}/representations/${repId}/content`;
}

export async function sendPresenceHeartbeat(
  projectId: string,
  input: { cursorPosition?: Vector3 | null; selectedNodeIds?: string[] }
): Promise<PresenceParticipantItem[]> {
  return apiFetch<PresenceParticipantItem[]>(
    `/api/v1/projects/${projectId}/presence`,
    { method: "POST", body: JSON.stringify(input) }
  );
}

export async function fetchProjectPresence(
  projectId: string
): Promise<PresenceParticipantItem[]> {
  return apiFetch<PresenceParticipantItem[]>(
    `/api/v1/projects/${projectId}/presence`
  );
}

// ---------- Phase 5: Materials, PBR Textures & Appearance Editor ----------

export interface MaterialCategoryItem {
  id: string;
  name: string;
  count: number;
}

export interface MaterialItem {
  id: string;
  name: string;
  category: string;
  baseColorHex: string;
  baseColorRgb: number[];
  roughness: number;
  metallic: number;
  opacity: number;
  pattern: string;
  normalStrength: number;
  emissiveHex: string;
  emissiveIntensity: number;
  defaultUvScale: number[];
  tags: string[];
  thumbnailUrl: string;
  maps: {
    albedo: string;
    normal: string;
    roughness: string;
    ao: string;
  };
}

export interface MaterialListPayload {
  categories: MaterialCategoryItem[];
  items: MaterialItem[];
  total: number;
}

export interface CustomMaterialLayer {
  id: string;
  name: string;
  enabled: boolean;
  blendWeight: number;
  colorHex?: string | null;
  roughness?: number | null;
  metallic?: number | null;
  opacity?: number | null;
}

export interface CustomMaterialPreset {
  id: string;
  name: string;
  baseColorHex: string;
  roughness: number;
  metallic: number;
  opacity: number;
  emissiveHex: string;
  emissiveIntensity: number;
  normalScale?: number;
  aoIntensity?: number;
  doubleSided?: boolean;
  materialId?: string | null;
  useTextures: boolean;
  uvScale: number[];
  uvRotationDeg: number;
  customTextures?: Record<string, string>;
  layers: CustomMaterialLayer[];
}

export interface MaterialOverrideValues {
  materialId?: string;
  materialName?: string;
  baseColorHex?: string;
  baseColorRgb?: number[];
  roughness?: number;
  metallic?: number;
  opacity?: number;
  emissiveHex?: string;
  emissiveIntensity?: number;
  normalScale?: number;
  aoIntensity?: number;
  doubleSided?: boolean;
  useTextures?: boolean;
  uvScale?: number[];
  uvRotationDeg?: number;
  uvOffset?: number[];
  uvRepeat?: number[];
  wrapMode?: "repeat" | "clamp" | "mirrored";
  customTextures?: Record<string, string>;
  layers?: CustomMaterialLayer[];
  slotOverrides?: Record<string, MaterialOverrideValues>;
}

export interface ApplyMaterialOverrideInput {
  nodeIds: string[];
  materialId?: string | null;
  slotName?: string;
  restoreOriginal?: boolean;
  overrides?: Partial<MaterialOverrideValues>;
}

export interface ProjectColorPaletteEntry {
  id: string;
  name: string;
  colors: string[];
}

export interface ProjectPalettesPayload {
  customColors: string[];
  palettes: ProjectColorPaletteEntry[];
  customMaterials?: CustomMaterialPreset[];
}

export function getMaterialThumbnailUrl(materialId: string): string {
  return `${getApiBaseUrl()}/api/v1/materials/${encodeURIComponent(materialId)}/thumbnail`;
}

export function getMaterialMapUrl(
  materialId: string,
  mapType: "albedo" | "normal" | "roughness" | "ao"
): string {
  return `${getApiBaseUrl()}/api/v1/materials/${encodeURIComponent(materialId)}/maps/${mapType}`;
}

export async function fetchMaterials(params?: {
  category?: string | null;
  q?: string;
}): Promise<MaterialListPayload> {
  const qs = new URLSearchParams();
  if (params?.category && params.category !== "all") {
    qs.set("category", params.category);
  }
  if (params?.q && params.q.trim()) {
    qs.set("q", params.q.trim());
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<MaterialListPayload>(`/api/v1/materials${suffix}`);
}

export async function fetchMaterialDetail(
  materialId: string
): Promise<MaterialItem> {
  return apiFetch<MaterialItem>(
    `/api/v1/materials/${encodeURIComponent(materialId)}`
  );
}

export async function applyMaterialToNodes(
  projectId: string,
  input: ApplyMaterialOverrideInput
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/scene/materials/apply`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function fetchProjectPalettes(
  projectId: string
): Promise<ProjectPalettesPayload> {
  return apiFetch<ProjectPalettesPayload>(
    `/api/v1/projects/${projectId}/palettes`
  );
}

export async function updateProjectPalettes(
  projectId: string,
  input: Partial<ProjectPalettesPayload>
): Promise<ProjectPalettesPayload> {
  return apiFetch<ProjectPalettesPayload>(
    `/api/v1/projects/${projectId}/palettes`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export interface CustomTextureUploadPayload {
  textureId: string;
  url: string;
  filename: string;
  format: string;
  width: number;
  height: number;
}

export async function uploadCustomTexture(file: File): Promise<CustomTextureUploadPayload> {
  const formData = new FormData();
  formData.append("file", file);
  const headers = new Headers();
  const csrf = readCookie("stark_csrf") ?? inMemoryCsrfToken;
  if (csrf) {
    headers.set("X-CSRF-Token", csrf);
  }
  const res = await fetch(`${getApiBaseUrl()}/api/v1/materials/custom-textures`, {
    method: "POST",
    body: formData,
    headers,
    credentials: "include",
  });
  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = `Texture upload failed with status ${res.status}`;
    try {
      const errBody = (await res.json()) as Partial<ErrorEnvelope>;
      if (errBody.error) {
        code = errBody.error.code ?? code;
        message = errBody.error.message ?? message;
      }
    } catch {
      // Ignore JSON parse failures
    }
    throw new ApiClientError(res.status, code, message);
  }
  return (await res.json()) as CustomTextureUploadPayload;
}

export interface DesignKitEntry {
  id: string;
  name: string;
  description: string;
  isBuiltIn: boolean;
  paletteColors: string[];
  wallMaterialId: string;
  floorMaterialId: string;
  accentMaterialId: string;
  preferredUnit: string;
  typography: string;
  namingPrefix: string;
  componentSlugs: string[];
}

export interface DesignKitListPayload {
  kits: DesignKitEntry[];
  activeKitId?: string | null;
  projectStyle: Record<string, unknown>;
}

export interface CreateDesignKitInput {
  name: string;
  description?: string;
  paletteColors?: string[];
  wallMaterialId?: string;
  floorMaterialId?: string;
  accentMaterialId?: string;
  preferredUnit?: string;
  typography?: string;
  namingPrefix?: string;
  componentSlugs?: string[];
}

export async function fetchDesignKits(projectId: string): Promise<DesignKitListPayload> {
  return apiFetch<DesignKitListPayload>(`/api/v1/projects/${projectId}/design-kits`);
}

export async function createDesignKit(
  projectId: string,
  input: CreateDesignKitInput
): Promise<DesignKitListPayload> {
  return apiFetch<DesignKitListPayload>(`/api/v1/projects/${projectId}/design-kits`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function deleteDesignKit(
  projectId: string,
  kitId: string
): Promise<DesignKitListPayload> {
  return apiFetch<DesignKitListPayload>(
    `/api/v1/projects/${projectId}/design-kits/${encodeURIComponent(kitId)}`,
    { method: "DELETE" }
  );
}

export async function applyDesignKit(
  projectId: string,
  input: { kitId: string; preserveCustomMaterials?: boolean }
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(`/api/v1/projects/${projectId}/design-kits/apply`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

// ---------- Phase 6: 3D Templates and Design Kits ----------

export type TemplateCategoryId =
  | "architecture"
  | "interior"
  | "construction"
  | "outdoor"
  | "mechanical";

export interface TemplateCategoryItem {
  id: string;
  name: string;
  count: number;
}

export interface TemplateIncludedObject {
  label: string;
  count: number;
}

export interface TemplateSummaryItem {
  id: string;
  slug: string | null;
  name: string;
  description: string;
  category: string;
  sourceKind: string;
  ownerId: string | null;
  isOwner: boolean;
  unitSystem: LengthUnit;
  dimensions: { width?: number; length?: number; height?: number };
  includedObjects: TemplateIncludedObject[];
  objectCount: number;
  estimatedComplexity: string;
  tags: string[];
  useCount: number;
  thumbnailUrl: string;
  createdAt: string;
  updatedAt: string;
}

export interface TemplateDetailItem extends TemplateSummaryItem {
  coordinateConvention: Record<string, unknown>;
  items: Array<Record<string, unknown>>;
}

export interface TemplateListPayload {
  categories: TemplateCategoryItem[];
  items: TemplateSummaryItem[];
  total: number;
}

export interface TemplatePreflightPayload {
  templateId: string;
  projectId: string;
  coordinateCompatible: boolean;
  unitCompatible: boolean;
  templateUnitSystem: string;
  projectUnitSystem: string;
  assetsAvailable: boolean;
  missingAssets: string[];
  sceneIsEmpty: boolean;
  existingNodeCount: number;
  overlapDetected: boolean;
  suggestedOrigin: Vector3;
  warnings: string[];
  safeToInsert: boolean;
}

export interface InsertTemplatePayload {
  templateId: string;
  insertedNodeIds: string[];
  insertedGroupId: string | null;
  sceneGraph: SceneGraphPayload;
}

export function getTemplateThumbnailUrl(templateId: string): string {
  return `${getApiBaseUrl()}/api/v1/templates/${encodeURIComponent(templateId)}/thumbnail`;
}

export async function fetchTemplates(params?: {
  category?: string | null;
  scope?: "all" | "built_in" | "mine";
  q?: string;
}): Promise<TemplateListPayload> {
  const qs = new URLSearchParams();
  if (params?.category && params.category !== "all") {
    qs.set("category", params.category);
  }
  if (params?.scope) {
    qs.set("scope", params.scope);
  }
  if (params?.q && params.q.trim()) {
    qs.set("q", params.q.trim());
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<TemplateListPayload>(`/api/v1/templates${suffix}`);
}

export async function fetchTemplateDetail(
  templateId: string
): Promise<TemplateDetailItem> {
  return apiFetch<TemplateDetailItem>(
    `/api/v1/templates/${encodeURIComponent(templateId)}`
  );
}

export async function fetchTemplatePreflight(
  templateId: string,
  projectId: string,
  origin?: Vector3
): Promise<TemplatePreflightPayload> {
  const qs = new URLSearchParams({ project_id: projectId });
  if (origin) {
    qs.set("origin_x", String(origin.x));
    qs.set("origin_y", String(origin.y));
    qs.set("origin_z", String(origin.z));
  }
  return apiFetch<TemplatePreflightPayload>(
    `/api/v1/templates/${encodeURIComponent(templateId)}/preflight?${qs.toString()}`
  );
}

export async function createProjectFromTemplate(
  templateId: string,
  input: { name: string; description?: string | null; unitSystem?: LengthUnit }
): Promise<ProjectDetailPayload & { templateId: string; insertedNodeCount: number }> {
  return apiFetch(
    `/api/v1/templates/${encodeURIComponent(templateId)}/create-project`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function insertTemplateIntoScene(
  projectId: string,
  input: {
    templateId: string;
    placementOrigin?: Vector3;
    wrapInGroup?: boolean | null;
    groupName?: string | null;
  }
): Promise<InsertTemplatePayload> {
  return apiFetch<InsertTemplatePayload>(
    `/api/v1/projects/${projectId}/scene/templates/insert`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function saveSceneAsTemplate(
  projectId: string,
  input: {
    name: string;
    description?: string;
    category: TemplateCategoryId;
    scope: "scene" | "group" | "selection";
    nodeIds?: string[];
    tags?: string[];
  }
): Promise<TemplateDetailItem> {
  return apiFetch<TemplateDetailItem>(
    `/api/v1/projects/${projectId}/templates/save`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function updatePersonalTemplate(
  templateId: string,
  input: {
    name?: string;
    description?: string;
    category?: TemplateCategoryId;
    tags?: string[];
  }
): Promise<TemplateDetailItem> {
  return apiFetch<TemplateDetailItem>(
    `/api/v1/templates/${encodeURIComponent(templateId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export async function duplicateTemplateItem(
  templateId: string
): Promise<TemplateDetailItem> {
  return apiFetch<TemplateDetailItem>(
    `/api/v1/templates/${encodeURIComponent(templateId)}/duplicate`,
    {
      method: "POST",
    }
  );
}

export async function deletePersonalTemplate(templateId: string): Promise<void> {
  await apiFetch<void>(`/api/v1/templates/${encodeURIComponent(templateId)}`, {
    method: "DELETE",
  });
}

// ---------- Phase 8: Custom 3D Asset Import, Personal Library & Multi-Format Export ----------

export type ExportModelFormat = "glb" | "gltf" | "obj" | "stl" | "ply";

export interface Inspect3DModelPayload {
  stagingKey: string;
  filename: string;
  format: string;
  representationKind: string;
  fileSizeBytes: number;
  meshCount: number;
  vertexCount: number;
  triangleCount: number;
  materialCount: number;
  textureCount: number;
  hasTextures: boolean;
  hasNormals: boolean;
  invalidNormalCount: number;
  dimensions: { width: number; height: number; depth: number };
  bounds: { min: Vector3; max: Vector3 };
  warnings: string[];
  valid: boolean;
}

export interface Import3DModelConfigInput {
  stagingKey: string;
  filename: string;
  format: string;
  name: string;
  category?: string;
  unitSystem?: LengthUnit;
  scale?: number;
  forwardAxis?: "+Z" | "-Z" | "+X" | "-X";
  upAxis?: "+Y" | "+Z" | "-Y";
  pivotMode?: "center" | "bottom_center" | "origin";
  preserveMaterials?: boolean;
  preserveTextures?: boolean;
  saveToPersonalLibrary?: boolean;
  folderId?: string | null;
  repairNormals?: boolean;
  removeDuplicates?: boolean;
  simplifyRatio?: number | null;
  compressTextures?: boolean;
  generateLods?: boolean;
}

export interface Import3DModelPayload {
  insertedNodeId: string;
  assetDefinitionId: string | null;
  sceneGraph: SceneGraphPayload;
}

export interface UserAssetFolder {
  id: string;
  name: string;
  assetCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface PersonalAssetItem extends LibraryAssetItem {
  folderId: string | null;
  sourceFormat: string | null;
  originalStorageKey: string | null;
}

export interface PersonalAssetListPayload {
  folders: UserAssetFolder[];
  items: PersonalAssetItem[];
  total: number;
}

export function inspect3DModelUpload(
  file: File,
  options?: {
    signal?: AbortSignal;
    onProgress?: (pct: number) => void;
  }
): Promise<Inspect3DModelPayload> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${getApiBaseUrl()}/api/v1/assets3d/inspect`);
    xhr.withCredentials = true;

    const csrf = readCookie("stark_csrf") ?? inMemoryCsrfToken;
    if (csrf) {
      xhr.setRequestHeader("X-CSRF-Token", csrf);
    }

    const abortHandler = () => {
      xhr.abort();
      reject(new ApiClientError(0, "UPLOAD_CANCELLED", "Upload cancelled by user."));
    };

    if (options?.signal) {
      if (options.signal.aborted) {
        reject(new ApiClientError(0, "UPLOAD_CANCELLED", "Upload cancelled by user."));
        return;
      }
      options.signal.addEventListener("abort", abortHandler, { once: true });
    }

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && options?.onProgress) {
        options.onProgress(Math.min(100, Math.round((evt.loaded / evt.total) * 100)));
      }
    };

    xhr.onload = () => {
      options?.signal?.removeEventListener("abort", abortHandler);
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as Inspect3DModelPayload);
        } catch {
          reject(new ApiClientError(xhr.status, "PARSE_ERROR", "Invalid inspection response."));
        }
        return;
      }
      let code = `HTTP_${xhr.status}`;
      let message = `Inspection failed with status ${xhr.status}`;
      try {
        const body = JSON.parse(xhr.responseText) as Partial<ErrorEnvelope>;
        if (body.error) {
          code = body.error.code ?? code;
          message = body.error.message ?? message;
        }
      } catch {
        // fallback message
      }
      reject(new ApiClientError(xhr.status, code, message));
    };

    xhr.onerror = () => {
      options?.signal?.removeEventListener("abort", abortHandler);
      reject(new ApiClientError(0, "NETWORK_ERROR", "Network error while uploading 3D model."));
    };

    const formData = new FormData();
    formData.append("file", file);
    xhr.send(formData);
  });
}

export async function importConfigured3DModel(
  projectId: string,
  input: Import3DModelConfigInput
): Promise<Import3DModelPayload> {
  return apiFetch<Import3DModelPayload>(
    `/api/v1/projects/${projectId}/assets3d/import`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function saveSceneSelectionAsAsset(
  projectId: string,
  input: {
    nodeIds: string[];
    name: string;
    description?: string;
    category?: string;
    folderId?: string | null;
    tags?: string[];
    convertSelectionToComponent?: boolean;
  }
): Promise<PersonalAssetItem> {
  return apiFetch<PersonalAssetItem>(
    `/api/v1/projects/${projectId}/scene/nodes/save-as-asset`,
    {
      method: "POST",
      body: JSON.stringify(input),
    }
  );
}

export async function fetchMyPersonalAssets(filters: {
  folderId?: string | null;
  category?: string | null;
  q?: string;
  favoritesOnly?: boolean;
} = {}): Promise<PersonalAssetListPayload> {
  const params = new URLSearchParams();
  if (filters.folderId) params.set("folder_id", filters.folderId);
  if (filters.category && filters.category !== "all") params.set("category", filters.category);
  if (filters.q?.trim()) params.set("q", filters.q.trim());
  if (filters.favoritesOnly) params.set("favorites_only", "true");
  const qs = params.toString();
  return apiFetch<PersonalAssetListPayload>(`/api/v1/my-assets${qs ? `?${qs}` : ""}`);
}

export async function updatePersonalAsset(
  assetId: string,
  input: {
    name?: string;
    description?: string;
    category?: string;
    folderId?: string | null;
    clearFolder?: boolean;
    tags?: string[];
  }
): Promise<PersonalAssetItem> {
  return apiFetch<PersonalAssetItem>(
    `/api/v1/my-assets/${encodeURIComponent(assetId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export async function deletePersonalAsset(assetId: string): Promise<void> {
  await apiFetch<void>(`/api/v1/my-assets/${encodeURIComponent(assetId)}`, {
    method: "DELETE",
  });
}

export async function createPersonalAssetFolder(
  name: string
): Promise<UserAssetFolder> {
  return apiFetch<UserAssetFolder>(`/api/v1/my-assets/folders`, {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export async function renamePersonalAssetFolder(
  folderId: string,
  name: string
): Promise<UserAssetFolder> {
  return apiFetch<UserAssetFolder>(
    `/api/v1/my-assets/folders/${encodeURIComponent(folderId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }
  );
}

export async function deletePersonalAssetFolder(folderId: string): Promise<void> {
  await apiFetch<void>(`/api/v1/my-assets/folders/${encodeURIComponent(folderId)}`, {
    method: "DELETE",
  });
}

export function getNodeExportUrl(
  projectId: string,
  nodeId: string,
  format: ExportModelFormat
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/scene/nodes/${nodeId}/export?format=${format}`;
}

export function getSceneMultiExportUrl(
  projectId: string,
  format: ExportModelFormat
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/scene/export?format=${format}`;
}

// ---------- Phase 9: Explicit Checkpoints & Project Versioning ----------

export interface ProjectVersionItem {
  id: string;
  projectId: string;
  sceneId: string;
  versionNumber: number;
  label: string | null;
  commitMessage: string | null;
  nodeCount: number;
  createdBy: string | null;
  isActive: boolean;
  createdAt: string;
}

export interface ProjectVersionListPayload {
  items: ProjectVersionItem[];
  total: number;
}

export async function fetchProjectVersions(
  projectId: string
): Promise<ProjectVersionListPayload> {
  return apiFetch<ProjectVersionListPayload>(`/api/v1/projects/${projectId}/versions`);
}

export async function createProjectVersion(
  projectId: string,
  input: { label?: string; commitMessage?: string } = {}
): Promise<ProjectVersionItem> {
  return apiFetch<ProjectVersionItem>(`/api/v1/projects/${projectId}/versions`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function restoreProjectVersion(
  projectId: string,
  versionId: string
): Promise<SceneGraphPayload> {
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/versions/${versionId}/restore`,
    { method: "POST" }
  );
}

export interface VersionComparePayload {
  versionId: string;
  versionNumber: number;
  label: string | null;
  savedNodeCount: number;
  currentNodeCount: number;
  addedCount: number;
  removedCount: number;
  modifiedCount: number;
  unchangedCount: number;
  addedNames: string[];
  removedNames: string[];
  modifiedNames: string[];
}

export async function compareProjectVersion(
  projectId: string,
  versionId: string
): Promise<VersionComparePayload> {
  return apiFetch<VersionComparePayload>(
    `/api/v1/projects/${projectId}/versions/${versionId}/compare`
  );
}

export async function fetchProjectScenes(
  projectId: string
): Promise<{ items: Scene[] }> {
  return apiFetch<{ items: Scene[] }>(`/api/v1/projects/${projectId}/scenes`);
}

export async function createProjectScene(
  projectId: string,
  input: { name: string; description?: string; setActive?: boolean }
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>(`/api/v1/projects/${projectId}/scenes`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateProjectScene(
  projectId: string,
  sceneId: string,
  input: { name?: string; description?: string; setActive?: boolean }
): Promise<ProjectDetailPayload> {
  return apiFetch<ProjectDetailPayload>(
    `/api/v1/projects/${projectId}/scenes/${sceneId}`,
    {
      method: "PATCH",
      body: JSON.stringify(input),
    }
  );
}

export function getStarkprojExportUrl(projectId: string): string {
  return `${getApiBaseUrl()}/api/v1/projects/${projectId}/export/starkproj`;
}

export async function importStarkprojPackage(
  projectId: string,
  file: File
): Promise<SceneGraphPayload> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<SceneGraphPayload>(
    `/api/v1/projects/${projectId}/import/starkproj`,
    {
      method: "POST",
      body: form,
    }
  );
}

export interface AttributionReportItem {
  nodeId: string;
  nodeName: string;
  nodeType: string;
  origin: string;
  creator: string;
  licenseName: string;
  licenseUrl: string | null;
  sourceUrl: string | null;
  commercialUseAllowed: boolean;
  redistributionAllowed: boolean;
  attributionRequired: boolean;
  assetVersion: number;
}

export interface ProjectAttributionReport {
  projectId: string;
  projectName: string;
  sceneId: string | null;
  generatedAt: string;
  totalNodes: number;
  originSummary: Record<string, number>;
  items: AttributionReportItem[];
}

export async function fetchProjectAttributionReport(
  projectId: string
): Promise<ProjectAttributionReport> {
  return apiFetch<ProjectAttributionReport>(
    `/api/v1/projects/${projectId}/attribution-report`
  );
}
