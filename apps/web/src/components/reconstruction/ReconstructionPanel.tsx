"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import type {
  AICaptureAnalysisReport,
  CaptureSet,
  ReconstructionEngineKind,
  ReconstructionProfile,
  ReconstructionSettings,
  ScaleMode,
} from "@stark/shared-types";
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  Cpu,
  Download,
  FileText,
  Play,
  Sliders,
  Sparkles,
  Square,
  Upload,
} from "lucide-react";

import { Badge, Button, Panel, ProgressBar, Spinner } from "@/components/ui";
import {
  ApiClientError,
  downloadAuthenticatedFile,
  fetchReconstructionLogs,
  getReconstructionArtifactUrl,
  getReconstructionEventsUrl,
  type ReconstructionJobDetailPayload,
} from "@/lib/api";
import {
  useAnalyzeCaptureSetAIMutation,
  useBenchmarkQuery,
  useCancelReconstructionMutation,
  useImportRepresentationMutation,
  useReconstructionCapabilitiesQuery,
  useReconstructionsQuery,
  useRetryReconstructionMutation,
  useStartReconstructionMutation,
} from "@/lib/queries";
import { queryKeys } from "@/lib/query-keys";
import { useWorkspaceStore } from "@/stores/workspace-store";

const PIPELINE_STAGES: ReadonlyArray<{ id: string; label: string }> = [
  { id: "queued", label: "Queued" },
  { id: "ai_analysis", label: "AI Analysis" },
  { id: "validating", label: "Validating" },
  { id: "preprocessing", label: "Preprocessing" },
  { id: "camera_alignment", label: "Camera Align" },
  { id: "sparse_reconstruction", label: "Sparse SfM" },
  { id: "dense_reconstruction", label: "Dense / Depth" },
  { id: "geometry_optimization", label: "Open3D Optimize" },
  { id: "quality_evaluation", label: "Quality Report" },
  { id: "completed", label: "Completed" },
];

const TERMINAL_STATUSES = new Set(["completed", "failed", "canceled", "aborted"]);

function jobTone(status: string): "ok" | "warn" | "fault" | "accent" | "neutral" {
  if (status === "completed") return "ok";
  if (status === "failed") return "fault";
  if (status === "canceled" || status === "aborted") return "warn";
  if (status === "queued") return "neutral";
  return "accent";
}

export function ReconstructionPanel({
  projectId,
  captureSets,
  totalProjectAssets,
}: {
  projectId: string;
  captureSets: CaptureSet[];
  totalProjectAssets: number;
}) {
  const queryClient = useQueryClient();
  const {
    activeCaptureSetId,
    activeReconstructionJobId,
    setActiveReconstructionJobId,
    setCenterTab,
  } = useWorkspaceStore();

  const capsQuery = useReconstructionCapabilitiesQuery();
  const jobsQuery = useReconstructionsQuery(projectId);
  const benchmarkQuery = useBenchmarkQuery(projectId);
  const analyzeAIMutation = useAnalyzeCaptureSetAIMutation(projectId);
  const startMutation = useStartReconstructionMutation(projectId);
  const cancelMutation = useCancelReconstructionMutation(projectId);
  const retryMutation = useRetryReconstructionMutation(projectId);
  const importRepMutation = useImportRepresentationMutation(projectId);

  const [selectedSetId, setSelectedSetId] = useState<string>(
    activeCaptureSetId ?? captureSets[0]?.id ?? ""
  );
  const [engine, setEngine] = useState<ReconstructionEngineKind>("colmap");
  const [engineInitialized, setEngineInitialized] = useState(false);
  const [aiAnalyzeFirst, setAiAnalyzeFirst] = useState(true);
  const [previewAiAnalysis, setPreviewAiAnalysis] =
    useState<AICaptureAnalysisReport | null>(null);
  const [profile, setProfile] = useState<ReconstructionProfile>("balanced_cpu");
  const [requireDenseCuda, setRequireDenseCuda] = useState(false);
  const [cameraModel, setCameraModel] = useState<"SIMPLE_RADIAL" | "OPENCV" | "PINHOLE">(
    "SIMPLE_RADIAL"
  );
  const [matcherType, setMatcherType] = useState<"exhaustive" | "sequential">(
    "exhaustive"
  );
  const [enableStatFilter, setEnableStatFilter] = useState(true);
  const [enableRadiusFilter, setEnableRadiusFilter] = useState(false);
  const [voxelSize, setVoxelSize] = useState<string>("0");
  const [estimateNormals, setEstimateNormals] = useState(true);
  const [generateMesh, setGenerateMesh] = useState(true);
  const [generateGlb, setGenerateGlb] = useState(true);
  const [generateTextures, setGenerateTextures] = useState(true);
  const [textureResolution, setTextureResolution] = useState<512 | 1024 | 2048>(1024);
  const [extractComponents, setExtractComponents] = useState(true);
  const [generateSpatialGraph, setGenerateSpatialGraph] = useState(true);
  const [generateGaussianSplat, setGenerateGaussianSplat] = useState(true);
  const [importKind, setImportKind] = useState<"gaussian_splat" | "triangle_mesh" | "point_cloud">("gaussian_splat");
  const [importError, setImportError] = useState<string | null>(null);
  const [scaleMode, setScaleMode] = useState<ScaleMode>("arbitrary");
  const [referenceDistance, setReferenceDistance] = useState<string>("");
  const [formError, setFormError] = useState<string | null>(null);

  const [liveEvent, setLiveEvent] = useState<{
    jobId: string;
    status: string;
    progressPercent: number;
    message: string;
  } | null>(null);
  const [showLogs, setShowLogs] = useState(false);
  const [logText, setLogText] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedSetId && captureSets.length > 0) {
      setSelectedSetId(activeCaptureSetId ?? captureSets[0].id);
    }
  }, [activeCaptureSetId, captureSets, selectedSetId]);

  useEffect(() => {
    if (!engineInitialized && capsQuery.data) {
      if (capsQuery.data.aiDepthAvailable) {
        setEngine("ai_vision_depth");
        setGenerateMesh(true);
      }
      setEngineInitialized(true);
    }
  }, [capsQuery.data, engineInitialized]);

  const jobs = jobsQuery.data?.items ?? [];
  const activeJobDetail: ReconstructionJobDetailPayload | undefined =
    jobs.find((j) => j.job.id === activeReconstructionJobId) ?? jobs[0];

  const activeJob = activeJobDetail?.job;
  const activeRun = activeJobDetail?.latestRun;
  const isRunning = activeJob ? !TERMINAL_STATUSES.has(activeJob.status) : false;

  // Subscribe to Server-Sent Events (SSE) whenever an active job is non-terminal
  useEffect(() => {
    if (!activeJob || TERMINAL_STATUSES.has(activeJob.status)) {
      return;
    }

    const url = getReconstructionEventsUrl(projectId, activeJob.id);
    const es = new EventSource(url, { withCredentials: true });

    es.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as {
          jobId: string;
          status: string;
          progressPercent: number;
          message: string;
        };
        setLiveEvent(parsed);
        if (TERMINAL_STATUSES.has(parsed.status)) {
          es.close();
          void queryClient.invalidateQueries({
            queryKey: queryKeys.reconstructions(projectId),
          });
          void queryClient.invalidateQueries({
            queryKey: queryKeys.assetsRoot(projectId),
          });
          void queryClient.invalidateQueries({
            queryKey: queryKeys.sceneGraph(projectId),
          });
          void queryClient.invalidateQueries({
            queryKey: queryKeys.projectDetail(projectId),
          });
        }
      } catch {
        // Ignore malformed events
      }
    };

    es.onerror = () => {
      es.close();
      void queryClient.invalidateQueries({
        queryKey: queryKeys.reconstructions(projectId),
      });
    };

    return () => {
      es.close();
    };
  }, [activeJob, projectId, queryClient]);

  const handleStart = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setLogText(null);

    const parsedVoxel = Number.parseFloat(voxelSize) || 0.0;
    const parsedRefDist =
      scaleMode === "reference_distance" && referenceDistance.trim()
        ? Number.parseFloat(referenceDistance)
        : null;

    const settings: Partial<ReconstructionSettings> = {
      engine,
      aiAnalyzeFirst,
      profile,
      requireDenseCuda,
      cameraModel,
      singleCamera: true,
      matcherType,
      pointCloudDensity: "dense_when_available",
      enableStatisticalOutlierRemoval: enableStatFilter,
      statisticalNbNeighbors: 20,
      statisticalStdRatio: 2.0,
      enableRadiusOutlierRemoval: enableRadiusFilter,
      radiusNbPoints: 6,
      radiusMeters: 0.25,
      voxelSize: Math.max(0, parsedVoxel),
      estimateNormals,
      generateMesh,
      generateGlb,
      generateTextures,
      textureResolution,
      extractComponents,
      meshTargetTriangles: 25000,
      generateSpatialGraph,
      generateGaussianSplat,
      scaleMode,
      referenceDistanceMeters: parsedRefDist,
    };

    try {
      const created = await startMutation.mutateAsync({
        captureSetId: selectedSetId || null,
        settings,
      });
      setActiveReconstructionJobId(created.job.id);
      setLiveEvent({
        jobId: created.job.id,
        status: created.job.status,
        progressPercent: 0,
        message: created.job.stageMessage ?? "Queued",
      });
    } catch (err) {
      setFormError(
        err instanceof ApiClientError
          ? err.message
          : "Failed to queue reconstruction job."
      );
    }
  };

  const handleLoadLogs = async (jobId: string) => {
    const res = await fetchReconstructionLogs(projectId, jobId);
    setLogText(res.logText);
    setShowLogs(true);
  };

  const caps = capsQuery.data;
  const effectiveStatus =
    liveEvent && activeJob && liveEvent.jobId === activeJob.id
      ? liveEvent.status
      : activeJob?.status ?? "idle";
  const effectiveProgress =
    liveEvent && activeJob && liveEvent.jobId === activeJob.id
      ? liveEvent.progressPercent
      : activeRun?.progressPercent ?? 0;
  const effectiveMessage =
    liveEvent && activeJob && liveEvent.jobId === activeJob.id
      ? liveEvent.message
      : activeJob?.stageMessage ?? "";

  return (
    <div className="h-full overflow-y-auto bg-stark-canvas p-4">
      <div className="mx-auto flex max-w-6xl flex-col gap-4">
        {/* Hardware Capabilities Banner */}
        <Panel
          title="RECONSTRUCTION ENGINE CAPABILITIES"
          subtitle="COLMAP + OPEN3D WORKER"
          headerAction={
            caps ? (
              <Badge tone={caps.supportsDenseStereo ? "ok" : "accent"}>
                {caps.supportsDenseStereo ? "CUDA DENSE READY" : "CPU SFM + OPEN3D"}
              </Badge>
            ) : null
          }
        >
          {capsQuery.isLoading ? (
            <div className="flex items-center gap-2 font-mono text-xs text-stark-muted">
              <Spinner size="sm" />
              <span>Probing worker capabilities...</span>
            </div>
          ) : caps ? (
            <div className="space-y-2 font-mono text-[11px]">
              <div className="flex flex-wrap items-center gap-4 text-stark-text">
                <span className="flex items-center gap-1.5">
                  <Cpu className="h-3.5 w-3.5 text-stark-accent" />
                  <span>{caps.cpuCores} CPU Cores</span>
                </span>
                <span>COLMAP: {caps.colmapVersion ?? (caps.colmapAvailable ? "Detected" : "Unavailable")}</span>
                <span>Open3D: {caps.open3dVersion ?? (caps.open3dAvailable ? "Detected" : "Unavailable")}</span>
                <span>CUDA GPU: {caps.cudaAvailable ? caps.gpuName ?? "Yes" : "None (CPU mode)"}</span>
              </div>
              <ul className="space-y-0.5 text-[10px] text-stark-muted">
                {caps.hardwareNotes.map((note, idx) => (
                  <li key={idx}>· {note}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </Panel>

        <div className="grid gap-4 lg:grid-cols-[400px_1fr]">
          {/* Configuration & Launch Form */}
          <Panel
            title="RECONSTRUCTION PARAMETERS"
            subtitle="LAUNCH JOB"
            headerAction={<Sliders className="h-3.5 w-3.5 text-stark-accent" />}
          >
            <form onSubmit={(e) => void handleStart(e)} className="space-y-3 font-mono text-[11px]">
              {formError && (
                <div className="border border-stark-fault/50 bg-stark-fault/10 p-2.5 text-stark-fault">
                  {formError}
                </div>
              )}

              <div className="space-y-1">
                <label className="block text-[10px] uppercase text-stark-dim">
                  Source Capture Set
                </label>
                <select
                  value={selectedSetId}
                  onChange={(e) => setSelectedSetId(e.target.value)}
                  className="w-full border border-stark-borderStrong bg-stark-surface px-2.5 py-1.5 text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  {captureSets.length === 0 ? (
                    <option value="">
                      No capture sets created ({totalProjectAssets} project assets)
                    </option>
                  ) : (
                    captureSets.map((cs) => (
                      <option key={cs.id} value={cs.id}>
                        {cs.name} ({cs.coverageStatus.totalImages} img · {cs.coverageStatus.level})
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="space-y-1">
                <label className="block text-[10px] uppercase text-stark-dim">
                  Reconstruction Engine
                </label>
                <select
                  aria-label="Reconstruction Engine"
                  value={engine}
                  onChange={(e) => setEngine(e.target.value as ReconstructionEngineKind)}
                  className="w-full border border-stark-borderStrong bg-stark-surface px-2.5 py-1.5 text-stark-text"
                >
                  <option value="ai_vision_depth" disabled={!caps?.aiDepthAvailable}>
                    AI Vision + Neural 3D ({caps?.aiDepthAvailable ? "Analyze First -> Reconstruct" : "AI Sidecar offline"})
                  </option>
                  <option value="colmap">COLMAP + Open3D (Photogrammetry)</option>
                  <option value="vggt" disabled={!caps?.vggtAvailable}>
                    VGGT AI Feed-Forward ({caps?.vggtAvailable ? caps.vggtModelId : "Endpoint/GPU not configured"})
                  </option>
                </select>
              </div>

              <label className="flex cursor-pointer items-center justify-between border border-stark-border bg-stark-surface px-2.5 py-1.5 text-[11px]">
                <span className="flex items-center gap-1.5 text-stark-accent">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>AI Analyze Images First</span>
                </span>
                <input
                  type="checkbox"
                  checked={aiAnalyzeFirst}
                  onChange={(e) => setAiAnalyzeFirst(e.target.checked)}
                  className="accent-stark-accent"
                />
              </label>

              <div className="grid grid-cols-2 gap-2.5">
                <div className="space-y-1">
                  <label className="block text-[10px] uppercase text-stark-dim">
                    Profile
                  </label>
                  <select
                    value={profile}
                    onChange={(e) => setProfile(e.target.value as ReconstructionProfile)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                  >
                    <option value="fast_cpu">Fast CPU</option>
                    <option value="balanced_cpu">Balanced CPU</option>
                    <option value="high_quality_cuda">High Quality (CUDA)</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="block text-[10px] uppercase text-stark-dim">
                    Matcher
                  </label>
                  <select
                    value={matcherType}
                    onChange={(e) =>
                      setMatcherType(e.target.value as "exhaustive" | "sequential")
                    }
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                  >
                    <option value="exhaustive">Exhaustive</option>
                    <option value="sequential">Sequential</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div className="space-y-1">
                  <label className="block text-[10px] uppercase text-stark-dim">
                    Camera Model
                  </label>
                  <select
                    value={cameraModel}
                    onChange={(e) =>
                      setCameraModel(
                        e.target.value as "SIMPLE_RADIAL" | "OPENCV" | "PINHOLE"
                      )
                    }
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                  >
                    <option value="SIMPLE_RADIAL">SIMPLE_RADIAL</option>
                    <option value="OPENCV">OPENCV</option>
                    <option value="PINHOLE">PINHOLE</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="block text-[10px] uppercase text-stark-dim">
                    Voxel Size (0 = Off)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="5"
                    step="0.01"
                    value={voxelSize}
                    onChange={(e) => setVoxelSize(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div className="space-y-1">
                  <label className="block text-[10px] uppercase text-stark-dim">
                    Scale Mode
                  </label>
                  <select
                    value={scaleMode}
                    onChange={(e) => setScaleMode(e.target.value as ScaleMode)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                  >
                    <option value="arbitrary">Arbitrary (SfM)</option>
                    <option value="reference_distance">Reference Span (m)</option>
                    <option value="known_metric">Known Metric</option>
                  </select>
                </div>

                {scaleMode === "reference_distance" && (
                  <div className="space-y-1">
                    <label className="block text-[10px] uppercase text-stark-dim">
                      Ref Span (m)
                    </label>
                    <input
                      type="number"
                      min="0.01"
                      step="0.01"
                      placeholder="e.g. 2.5"
                      value={referenceDistance}
                      onChange={(e) => setReferenceDistance(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1.5 text-stark-text"
                    />
                  </div>
                )}
              </div>

              <div className="space-y-1.5 border border-stark-border bg-stark-surface p-2.5 text-[11px]">
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Statistical Outlier Filter (Open3D)</span>
                  <input
                    type="checkbox"
                    checked={enableStatFilter}
                    onChange={(e) => setEnableStatFilter(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Radius Outlier Filter (Open3D)</span>
                  <input
                    type="checkbox"
                    checked={enableRadiusFilter}
                    onChange={(e) => setEnableRadiusFilter(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Estimate Point Normals</span>
                  <input
                    type="checkbox"
                    checked={estimateNormals}
                    onChange={(e) => setEstimateNormals(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Generate Inferred Poisson Mesh</span>
                  <input
                    type="checkbox"
                    checked={generateMesh}
                    onChange={(e) => setGenerateMesh(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                {generateMesh && (
                  <div className="space-y-2 border-l-2 border-stark-accent/40 pl-2">
                    <label className="flex cursor-pointer items-center justify-between">
                      <span>Export Mesh GLB (.glb)</span>
                      <input
                        type="checkbox"
                        checked={generateGlb}
                        onChange={(e) => setGenerateGlb(e.target.checked)}
                        className="accent-stark-accent"
                      />
                    </label>
                    <label className="flex cursor-pointer items-center justify-between">
                      <span>Bake PBR Textures &amp; UVs</span>
                      <input
                        type="checkbox"
                        checked={generateTextures}
                        onChange={(e) => setGenerateTextures(e.target.checked)}
                        className="accent-stark-accent"
                      />
                    </label>
                    {generateTextures && (
                      <label className="flex items-center justify-between gap-2">
                        <span>Texture Atlas Resolution</span>
                        <select
                          value={textureResolution}
                          onChange={(e) =>
                            setTextureResolution(
                              Number(e.target.value) as 512 | 1024 | 2048
                            )
                          }
                          className="border border-stark-borderStrong bg-stark-surface px-1.5 py-0.5 text-[10px] text-stark-text"
                        >
                          <option value={512}>512px (Fast)</option>
                          <option value={1024}>1024px (Game Default)</option>
                          <option value={2048}>2048px (High Detail)</option>
                        </select>
                      </label>
                    )}
                    <label className="flex cursor-pointer items-center justify-between">
                      <span>Extract Semantic Building Components</span>
                      <input
                        type="checkbox"
                        checked={extractComponents}
                        onChange={(e) => setExtractComponents(e.target.checked)}
                        className="accent-stark-accent"
                      />
                    </label>
                  </div>
                )}
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Generate Spatial Graph (.json)</span>
                  <input
                    type="checkbox"
                    checked={generateSpatialGraph}
                    onChange={(e) => setGenerateSpatialGraph(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                <label className="flex cursor-pointer items-center justify-between">
                  <span>Generate Gaussian Splat (.ply)</span>
                  <input
                    type="checkbox"
                    checked={generateGaussianSplat}
                    onChange={(e) => setGenerateGaussianSplat(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
                <label className="flex cursor-pointer items-center justify-between text-stark-muted">
                  <span>Require CUDA Dense Stereo</span>
                  <input
                    type="checkbox"
                    checked={requireDenseCuda}
                    onChange={(e) => setRequireDenseCuda(e.target.checked)}
                    className="accent-stark-accent"
                  />
                </label>
              </div>

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={analyzeAIMutation.isPending || !selectedSetId}
                  onClick={() => {
                    if (!selectedSetId) return;
                    setFormError(null);
                    void analyzeAIMutation
                      .mutateAsync(selectedSetId)
                      .then((report) => setPreviewAiAnalysis(report))
                      .catch((err) =>
                        setFormError(
                          err instanceof Error ? err.message : "AI image analysis failed."
                        )
                      );
                  }}
                  className="w-full py-2"
                >
                  {analyzeAIMutation.isPending ? (
                    <>
                      <Spinner size="sm" />
                      <span>ANALYZING...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
                      <span>Analyze with AI</span>
                    </>
                  )}
                </Button>

                <Button
                  type="submit"
                  variant="primary"
                  disabled={startMutation.isPending || isRunning || !selectedSetId}
                  className="w-full py-2"
                >
                  {startMutation.isPending ? (
                    <>
                      <Spinner size="sm" />
                      <span>QUEUING JOB...</span>
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" />
                      <span>Reconstruct 3D</span>
                    </>
                  )}
                </Button>
              </div>
            </form>
          </Panel>

          {/* Job Progress & Results */}
          <div className="space-y-4">
            {(previewAiAnalysis || activeRun?.qualityReport?.aiAnalysis) && (() => {
              const aiRep = activeRun?.qualityReport?.aiAnalysis ?? previewAiAnalysis!;
              return (
                <Panel
                  title="AI IMAGE PRE-ANALYSIS"
                  subtitle={`${aiRep.provider.toUpperCase()} · ${aiRep.model ?? "VISION"}`}
                  headerAction={
                    <Badge
                      tone={
                        aiRep.geometricConsistency === "consistent_multiview"
                          ? "ok"
                          : aiRep.geometricConsistency === "partial_overlap"
                            ? "accent"
                            : "warn"
                      }
                    >
                      {aiRep.geometricConsistency}
                    </Badge>
                  }
                >
                  <div className="space-y-2.5 font-mono text-[11px]">
                    <p className="text-stark-text">{aiRep.subjectSummary}</p>
                    {aiRep.detectedObjects.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {aiRep.detectedObjects.map((obj, idx) => (
                          <span
                            key={idx}
                            className="border border-stark-accent/40 bg-stark-accentMuted/20 px-1.5 py-0.5 text-[10px] text-stark-accent"
                          >
                            {obj}
                          </span>
                        ))}
                      </div>
                    )}
                    {aiRep.perImageInsights.length > 0 && (
                      <div className="max-h-36 space-y-1 overflow-y-auto border border-stark-border bg-stark-surface p-2 text-[10px]">
                        {aiRep.perImageInsights.map((img) => (
                          <div
                            key={img.assetId}
                            className="flex items-center justify-between gap-2 border-b border-stark-border/40 pb-1 last:border-b-0 last:pb-0"
                          >
                            <span className="truncate text-stark-muted" title={img.summary}>
                              {img.filename}
                            </span>
                            <span className="shrink-0 text-stark-dim">
                              {img.viewpoint} ({img.yawDegEstimate}°) ·{" "}
                              <span
                                className={
                                  img.includeInReconstruction
                                    ? "text-stark-ok"
                                    : "text-stark-warn"
                                }
                              >
                                {img.includeInReconstruction ? "USED" : "SKIPPED"}
                              </span>
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                    {aiRep.notes.length > 0 && (
                      <ul className="space-y-0.5 text-[10px] text-stark-warn">
                        {aiRep.notes.map((n, i) => (
                          <li key={i}>· {n}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </Panel>
              );
            })()}

            <Panel
              title="ACTIVE RECONSTRUCTION JOB"
              subtitle={activeJob ? `JOB ${activeJob.id.slice(0, 8)}` : "NO JOBS"}
              headerAction={
                activeJob ? (
                  <div className="flex items-center gap-2">
                    <Badge tone={jobTone(effectiveStatus)}>{effectiveStatus}</Badge>
                    {!TERMINAL_STATUSES.has(effectiveStatus) && (
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={cancelMutation.isPending}
                        onClick={() => void cancelMutation.mutateAsync(activeJob.id)}
                      >
                        <Square className="h-3 w-3" />
                        <span>Cancel</span>
                      </Button>
                    )}
                    {(effectiveStatus === "failed" ||
                      effectiveStatus === "canceled" ||
                      effectiveStatus === "aborted") && (
                        <Button
                          size="sm"
                          variant="primary"
                          disabled={retryMutation.isPending}
                          onClick={() => void retryMutation.mutateAsync(activeJob.id)}
                        >
                          <Play className="h-3 w-3" />
                          <span>Retry Job</span>
                        </Button>
                      )}
                  </div>
                ) : null
              }
            >
              {!activeJob ? (
                <div className="py-8 text-center font-mono text-xs text-stark-dim">
                  Select a capture set with at least 3 overlapping photographs and click{" "}
                  <span className="text-stark-text">Reconstruct 3D</span> to begin.
                </div>
              ) : (
                <div className="space-y-4 font-sans text-xs">
                  {/* Progress Bar & Live Status */}
                  <ProgressBar
                    value={Math.max(2, effectiveProgress)}
                    label={effectiveMessage || effectiveStatus}
                    tone={
                      effectiveStatus === "failed"
                        ? "fault"
                        : effectiveStatus === "canceled" || effectiveStatus === "aborted"
                          ? "warn"
                          : effectiveStatus === "completed"
                            ? "ok"
                            : "accent"
                    }
                  />

                  {/* Stage Stepper */}
                  <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-5">
                    {PIPELINE_STAGES.map((st) => {
                      const active = effectiveStatus === st.id;
                      const recorded = Boolean(activeRun?.stageProgress?.[st.id]);
                      return (
                        <div
                          key={st.id}
                          className={`rounded-starkSm border px-2 py-1 text-[11px] font-medium ${active
                            ? "border-stark-accent bg-stark-accentMuted/40 text-stark-accent"
                            : recorded || effectiveStatus === "completed"
                              ? "border-stark-ok/40 bg-stark-ok/10 text-stark-ok"
                              : "border-stark-border bg-stark-surface text-stark-dim"
                            }`}
                        >
                          {st.label}
                        </div>
                      );
                    })}
                  </div>

                  {/* Error Detail */}
                  {(activeJob.errorMessage || activeRun?.errorDetail) && (
                    <div className="rounded-starkMd border border-stark-fault/50 bg-stark-fault/10 p-3 font-mono text-[11px] text-stark-fault whitespace-pre-wrap">
                      {activeJob.errorMessage || activeRun?.errorDetail}
                    </div>
                  )}

                  {/* Logs Button */}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-stark-border pt-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void handleLoadLogs(activeJob.id)}
                    >
                      <FileText className="h-3.5 w-3.5" />
                      <span>View Execution Log</span>
                    </Button>

                    {effectiveStatus === "completed" && (
                      <Button
                        size="sm"
                        variant="primary"
                        onClick={() => setCenterTab("viewport")}
                      >
                        <Box className="h-3.5 w-3.5" />
                        <span>Inspect 3D Point Cloud</span>
                      </Button>
                    )}
                  </div>

                  {showLogs && logText !== null && (
                    <pre className="max-h-56 overflow-auto border border-stark-border bg-stark-canvas p-3 text-[10px] leading-relaxed text-stark-muted">
                      {logText}
                    </pre>
                  )}
                </div>
              )}
            </Panel>

            {/* Quality Report & Output Artifacts */}
            {activeRun?.qualityReport && (
              <Panel
                title="RECONSTRUCTION QUALITY REPORT"
                subtitle="OBSERVED VS INFERRED METRICS"
                headerAction={
                  <Badge tone="ok">
                    <CheckCircle2 className="h-3 w-3" />
                    <span>{activeRun.qualityReport.processingDurationSec}s</span>
                  </Badge>
                }
              >
                <div className="space-y-4 font-mono text-xs">
                  <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="border border-stark-border bg-stark-surface p-2.5">
                      <div className="text-[10px] text-stark-dim">REGISTERED CAMERAS</div>
                      <div className="mt-1 text-sm font-semibold text-stark-text">
                        {activeRun.qualityReport.registeredImageCount} /{" "}
                        {activeRun.qualityReport.inputImageCount} (
                        {Math.round(
                          activeRun.qualityReport.cameraRegistrationCoverage * 100
                        )}
                        %)
                      </div>
                    </div>
                    <div className="border border-stark-border bg-stark-surface p-2.5">
                      <div className="text-[10px] text-stark-dim">SPARSE POINTS</div>
                      <div className="mt-1 text-sm font-semibold text-stark-accent">
                        {activeRun.qualityReport.sparsePointCount.toLocaleString()}
                      </div>
                    </div>
                    <div className="border border-stark-border bg-stark-surface p-2.5">
                      <div className="text-[10px] text-stark-dim">POST-PROCESSED</div>
                      <div className="mt-1 text-sm font-semibold text-stark-ok">
                        {activeRun.qualityReport.postProcessedPointCount.toLocaleString()}
                      </div>
                    </div>
                    <div className="border border-stark-border bg-stark-surface p-2.5">
                      <div className="text-[10px] text-stark-dim">OUTLIERS REMOVED</div>
                      <div className="mt-1 text-sm font-semibold text-stark-warn">
                        {activeRun.qualityReport.removedOutlierCount.toLocaleString()}
                      </div>
                    </div>
                  </div>

                  {/* Observed vs Inferred Geometry */}
                  <div className="grid gap-3 md:grid-cols-2 text-[11px]">
                    <div className="border border-stark-border bg-stark-surface p-3">
                      <div className="mb-1.5 text-[10px] uppercase tracking-wider text-stark-ok">
                        Observed Geometry
                      </div>
                      <ul className="space-y-1 text-stark-muted">
                        {activeRun.qualityReport.observedVsInferred.observedGeometry.map(
                          (item, i) => (
                            <li key={i}>· {item}</li>
                          )
                        )}
                      </ul>
                    </div>
                    <div className="border border-stark-border bg-stark-surface p-3">
                      <div className="mb-1.5 text-[10px] uppercase tracking-wider text-stark-accent">
                        Inferred Geometry &amp; Scale ({activeRun.qualityReport.scaleStatus})
                      </div>
                      <ul className="space-y-1 text-stark-muted">
                        {activeRun.qualityReport.observedVsInferred.inferredGeometry.map(
                          (item, i) => (
                            <li key={i}>· {item}</li>
                          )
                        )}
                      </ul>
                    </div>
                  </div>

                  {activeRun.qualityReport.warnings.length > 0 && (
                    <div className="space-y-1 border border-stark-warn/40 bg-stark-warn/10 p-2.5 text-[11px] text-stark-warn">
                      {activeRun.qualityReport.warnings.map((w, i) => (
                        <div key={i} className="flex items-start gap-1.5">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <span>{w}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Artifact Downloads */}
                  {activeRun.manifest && (
                    <div className="border-t border-stark-border pt-3">
                      <div className="mb-2 text-[10px] uppercase tracking-wider text-stark-dim">
                        Generated Artifacts &amp; Manifest
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {(
                          [
                            ["processed_point_cloud", "processed_point_cloud.ply", activeRun.manifest.artifacts.processedPointCloudPlyKey],
                            ["raw_point_cloud", "raw_point_cloud.ply", activeRun.manifest.artifacts.rawPointCloudPlyKey],
                            ["sparse_ply", "sparse.ply", activeRun.manifest.artifacts.sparsePlyKey],
                            ["mesh_ply", "mesh.ply", activeRun.manifest.artifacts.meshPlyKey],
                            ["mesh_glb", "mesh.glb", activeRun.manifest.artifacts.meshGlbKey],
                            ["spatial_graph", "spatial_graph.json", activeRun.manifest.artifacts.spatialGraphJsonKey],
                            ["gaussian_splat", "gaussian_splat.ply", activeRun.manifest.artifacts.gaussianSplatPlyKey],
                            ["cameras", "cameras.json", activeRun.manifest.artifacts.camerasJsonKey],
                            ["quality_report", "quality_report.json", activeRun.manifest.artifacts.qualityReportJsonKey],
                            ["manifest", "manifest.json", activeRun.manifest.artifacts.manifestJsonKey],
                          ] as const
                        )
                          .filter(([, , key]) => Boolean(key))
                          .map(([artifactName, label]) => (
                            <button
                              key={artifactName}
                              type="button"
                              onClick={async () => {
                                setFormError(null);
                                try {
                                  await downloadAuthenticatedFile(
                                    getReconstructionArtifactUrl(
                                      projectId,
                                      activeJob!.id,
                                      artifactName
                                    ),
                                    label
                                  );
                                } catch (err) {
                                  setFormError(
                                    err instanceof Error ? err.message : `Failed to download ${label}`
                                  );
                                }
                              }}
                              className="inline-flex items-center gap-1.5 border border-stark-borderStrong bg-stark-panel px-2.5 py-1 text-[11px] text-stark-text hover:border-stark-accent hover:text-stark-accent"
                            >
                              <Download className="h-3 w-3" />
                              <span>{label}</span>
                            </button>
                          ))}
                      </div>
                    </div>
                  )}
                </div>
              </Panel>
            )}

            {/* Import External Visual / Mesh Representation */}
            <Panel title="IMPORT REPRESENTATION" subtitle="SPLAT · GLB · PLY">
              <div className="space-y-2 font-mono text-[11px]">
                {importError && (
                  <div className="border border-stark-fault/50 bg-stark-fault/10 p-2 text-[10px] text-stark-fault">
                    {importError}
                  </div>
                )}
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Import representation kind"
                    value={importKind}
                    onChange={(e) =>
                      setImportKind(
                        e.target.value as "gaussian_splat" | "triangle_mesh" | "point_cloud"
                      )
                    }
                    className="border border-stark-borderStrong bg-stark-surface px-2 py-1 text-stark-text"
                  >
                    <option value="gaussian_splat">Gaussian Splat (.ply / .splat)</option>
                    <option value="triangle_mesh">Triangle Mesh (.glb / .ply)</option>
                    <option value="point_cloud">Point Cloud (.ply)</option>
                  </select>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 border border-stark-accent bg-stark-panel px-2.5 py-1 text-stark-accent hover:bg-stark-accentMuted/30">
                    <Upload className="h-3.5 w-3.5" />
                    <span>{importRepMutation.isPending ? "Importing..." : "Choose File"}</span>
                    <input
                      type="file"
                      accept=".ply,.splat,.glb"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (!file) return;
                        setImportError(null);
                        void importRepMutation
                          .mutateAsync({ file, kind: importKind })
                          .then(() => setCenterTab("viewport"))
                          .catch((err) =>
                            setImportError(err instanceof Error ? err.message : "Import failed")
                          );
                      }}
                    />
                  </label>
                </div>
                <p className="text-[10px] text-stark-dim">
                  Imported Gaussian Splats preserve independent covariance/SH attributes and remain decoupled from raw mesh/point-cloud buffers.
                </p>
              </div>
            </Panel>

            {/* Engine Benchmark Comparison */}
            {(benchmarkQuery.data?.runs.length ?? 0) > 0 && (
              <Panel title="ENGINE BENCHMARK" subtitle={`${benchmarkQuery.data?.totalBenchmarkedRuns} RUNS`}>
                <div className="overflow-x-auto font-mono text-[10px]">
                  <table className="w-full text-left">
                    <thead className="border-b border-stark-border text-stark-dim">
                      <tr>
                        <th className="py-1 pr-2">Engine</th>
                        <th className="py-1 pr-2">Dur (s)</th>
                        <th className="py-1 pr-2">Views</th>
                        <th className="py-1 pr-2">Pts</th>
                        <th className="py-1 pr-2">Tris</th>
                        <th className="py-1">Scale</th>
                      </tr>
                    </thead>
                    <tbody>
                      {benchmarkQuery.data?.runs.map((r) => (
                        <tr key={r.runId} className="border-b border-stark-border/40 text-stark-text">
                          <td className="py-1 pr-2 uppercase text-stark-accent">{r.engine}</td>
                          <td className="py-1 pr-2">{r.durationSec ?? "—"}</td>
                          <td className="py-1 pr-2">
                            {r.registeredImages ?? 0}/{r.validImages ?? 0}
                          </td>
                          <td className="py-1 pr-2">{r.processedPoints?.toLocaleString() ?? "—"}</td>
                          <td className="py-1 pr-2">{r.meshTriangles?.toLocaleString() ?? 0}</td>
                          <td className="py-1 text-stark-warn">{r.scaleStatus}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
            )}

            {/* Job History Selector */}
            {jobs.length > 1 && (
              <Panel title="RECONSTRUCTION HISTORY" subtitle={`${jobs.length} JOBS`}>
                <div className="space-y-1.5 font-mono text-[11px]">
                  {jobs.map((item) => (
                    <button
                      key={item.job.id}
                      type="button"
                      onClick={() => setActiveReconstructionJobId(item.job.id)}
                      className={`flex w-full items-center justify-between border px-2.5 py-1.5 text-left ${item.job.id === activeJob?.id
                        ? "border-stark-accent bg-stark-accentMuted/20 text-stark-text"
                        : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                        }`}
                    >
                      <span>
                        {item.job.id.slice(0, 8)} · {item.job.profile}
                      </span>
                      <Badge tone={jobTone(item.job.status)}>{item.job.status}</Badge>
                    </button>
                  ))}
                </div>
              </Panel>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
