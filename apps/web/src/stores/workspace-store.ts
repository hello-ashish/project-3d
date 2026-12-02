"use client";

import type { AIProposal } from "@stark/operation-schema";
import { create } from "zustand";

export type DashboardViewMode = "grid" | "list";
export type DashboardSection = "projects" | "recent" | "templates" | "my_assets" | "library";
export type ProjectSortField = "name" | "updated_at" | "created_at";
export type SortDirection = "asc" | "desc";
export type WorkspaceLeftTab =
  | "elements"
  | "scene"
  | "templates"
  | "materials"
  | "uploads"
  | "my_assets";
export type WorkspaceInteractionMode = "simple" | "advanced";
export type WorkspaceRightTab = "inspector" | "ai";
export type WorkspaceCenterTab =
  | "viewport"
  | "gallery"
  | "quality"
  | "reconstruction";
export type WorkspaceBottomTab = "processing" | "history" | "selection";
export type WorkspaceTool =
  | "select"
  | "move"
  | "rotate"
  | "scale"
  | "lasso"
  | "box"
  | "crop"
  | "measure"
  | "annotate"
  | "clip"
  | "orbit"
  | "pan";
export type TransformSpace = "world" | "local";
export type ClipPlaneAxis = "x" | "y" | "z";
export type MeasureMode = "distance" | "angle";
export interface PendingPlacementAsset {
  assetId: string;
  slug: string;
  name: string;
  modelUrl: string;
  dimensions: { width: number; height: number; depth: number };
  variantId?: string | null;
}

export type PlacementSurfaceMode = "surface" | "ground" | "wall";
export type ModelLodLevel = "high" | "medium" | "low";

export type SaveStatus = "saved" | "unsaved" | "saving" | "save_failed";

export interface ClipPlaneState {
  enabled: boolean;
  axis: ClipPlaneAxis;
  offset: number;
  inverted: boolean;
}
export type AssetSortField =
  | "created_at"
  | "filename"
  | "file_size"
  | "sharpness"
  | "quality_score";
export type AssetQualityFilter = "all" | "good" | "issues";

export type CameraMode = "perspective" | "orthographic";
export type CameraPresetType =
  | "reset"
  | "focus"
  | "front"
  | "back"
  | "left"
  | "right"
  | "top"
  | "bottom";

export type RepresentationFilter =
  | "all"
  | "point_cloud"
  | "triangle_mesh"
  | "spatial_graph"
  | "gaussian_splat";
export type PointCloudColorMode = "rgb" | "uniform" | "confidence";
export type MeshRenderMode = "surface" | "wireframe" | "vertices";
export type ViewportViewingMode = "game" | "edit" | "point_cloud" | "component";
export type ViewportAppearance =
  | "dots"
  | "low_graphics"
  | "high_graphics"
  | "sketch_3d"
  | "wireframe"
  | "splat";

export type UploadStatus =
  | "queued"
  | "uploading"
  | "completed"
  | "cancelled"
  | "failed";

export interface UploadQueueItem {
  id: string;
  projectId: string;
  file: File;
  filename: string;
  size: number;
  progress: number;
  status: UploadStatus;
  error: string | null;
  captureSetId: string | null;
}

interface WorkspaceUiState {
  // Dashboard transient & preference UI state
  viewMode: DashboardViewMode;
  dashboardSection: DashboardSection;
  searchQuery: string;
  sortBy: ProjectSortField;
  sortOrder: SortDirection;
  createModalOpen: boolean;
  favoriteProjectIds: string[];
  commandPaletteOpen: boolean;

  // Workspace chrome transient UI state
  interactionMode: WorkspaceInteractionMode;
  onboardingDismissed: boolean;
  onboardingStep: number;
  shortcutsHelpOpen: boolean;
  showDimensionsOverlay: boolean;
  leftPanelOpen: boolean;
  rightPanelOpen: boolean;
  bottomPanelOpen: boolean;
  fullscreenMode: boolean;
  aiFloatingMode: boolean;
  leftPanelWidth: number;
  rightPanelWidth: number;
  leftTab: WorkspaceLeftTab;
  previewLibraryAssetId: string | null;
  previewMaterialId: string | null;
  previewTemplateId: string | null;
  saveTemplateModalOpen: boolean;
  importModelModalOpen: boolean;
  saveAsAssetModalOpen: boolean;
  nodeMaterialMeta: Record<string, { slots: string[]; hasUvs: boolean }>;
  rightTab: WorkspaceRightTab;
  centerTab: WorkspaceCenterTab;
  bottomTab: WorkspaceBottomTab;
  activeTool: WorkspaceTool;
  showGrid: boolean;
  showAxes: boolean;
  showBoundingBoxes: boolean;
  showCameras: boolean;

  // 3D Viewport camera & representation display settings
  cameraMode: CameraMode;
  cameraPosition: { x: number; y: number; z: number };
  cameraAxisCommand: {
    x?: number;
    y?: number;
    z?: number;
    seq: number;
  } | null;
  cameraCommand: { type: CameraPresetType; seq: number } | null;
  doubleClickFocusEnabled: boolean;
  showInteractionDiagnostics: boolean;
  viewingMode: ViewportViewingMode;
  viewportAppearance: ViewportAppearance;
  representationFilter: RepresentationFilter;
  pointCloudColorMode: PointCloudColorMode;
  pointCloudUniformColor: string;
  pointSize: number;
  pointSizeAttenuation: boolean;
  meshRenderMode: MeshRenderMode;
  meshShowEdges: boolean;
  meshSurfaceColor: string;

  // Scene tree & asset selection
  selectedNodeId: string | null;
  selectedNodeIds: string[];
  clipboardNodeIds: string[];
  pendingPlacementAsset: PendingPlacementAsset | null;
  placementSurfaceMode: PlacementSurfaceMode;
  modelLodLevel: ModelLodLevel;
  surfaceSnapEnabled: boolean;
  resizeAspectLock: boolean;
  dimensionLock: boolean;
  expandedNodeIds: Record<string, boolean>;
  selectedAssetId: string | null;
  selectedAssetIds: string[];
  previewAssetId: string | null;
  activeCaptureSetId: string | null;
  assetSearch: string;
  assetQualityFilter: AssetQualityFilter;
  assetSortBy: AssetSortField;
  assetSortOrder: SortDirection;
  uploadQueue: UploadQueueItem[];
  activeReconstructionJobId: string | null;

  // Phase 5 editing, transforms, point selection, clip plane, measurements & auto-save
  transformSpace: TransformSpace;
  snapEnabled: boolean;
  translationSnap: number;
  rotationSnapDeg: number;
  scaleSnap: number;
  isDraggingGizmo: boolean;
  selectedPointIndices: number[];
  previousPointIndices: number[];
  selectionPointCloudNodeId: string | null;
  selectRegionRadius: number;
  clipPlane: ClipPlaneState;
  measureMode: MeasureMode;
  measurePoints: [number, number, number][];
  pendingAnnotationPos: [number, number, number] | null;
  saveStatus: SaveStatus;
  saveError: string | null;
  lastSavedAt: number | null;
  activeProposalPreview: AIProposal | null;

  setViewMode: (mode: DashboardViewMode) => void;
  setDashboardSection: (section: DashboardSection) => void;
  setSearchQuery: (query: string) => void;
  setSortBy: (field: ProjectSortField) => void;
  toggleSortOrder: () => void;
  setCreateModalOpen: (open: boolean) => void;
  toggleFavoriteProjectId: (projectId: string) => void;
  setCommandPaletteOpen: (open: boolean) => void;

  setInteractionMode: (mode: WorkspaceInteractionMode) => void;
  setOnboardingDismissed: (dismissed: boolean) => void;
  setOnboardingStep: (step: number) => void;
  setShortcutsHelpOpen: (open: boolean) => void;
  toggleDimensionsOverlay: () => void;
  toggleLeftPanel: () => void;
  setLeftPanelOpen: (open: boolean) => void;
  toggleRightPanel: () => void;
  toggleBottomPanel: () => void;
  toggleFullscreenMode: () => void;
  setFullscreenMode: (enabled: boolean) => void;
  setAiFloatingMode: (floating: boolean) => void;
  setLeftPanelWidth: (width: number) => void;
  setRightPanelWidth: (width: number) => void;
  hydratePreferences: () => void;
  setLeftTab: (tab: WorkspaceLeftTab) => void;
  setPreviewLibraryAssetId: (assetId: string | null) => void;
  setPreviewMaterialId: (materialId: string | null) => void;
  setPreviewTemplateId: (templateId: string | null) => void;
  setSaveTemplateModalOpen: (open: boolean) => void;
  setImportModelModalOpen: (open: boolean) => void;
  setSaveAsAssetModalOpen: (open: boolean) => void;
  setNodeMaterialMeta: (
    nodeId: string,
    meta: { slots: string[]; hasUvs: boolean }
  ) => void;
  setRightTab: (tab: WorkspaceRightTab) => void;
  setCenterTab: (tab: WorkspaceCenterTab) => void;
  setActiveProposalPreview: (proposal: AIProposal | null) => void;
  setBottomTab: (tab: WorkspaceBottomTab) => void;
  setActiveTool: (tool: WorkspaceTool) => void;
  toggleGrid: () => void;
  toggleAxes: () => void;
  toggleBoundingBoxes: () => void;
  toggleCameras: () => void;

  setCameraMode: (mode: CameraMode) => void;
  setCameraAxisPosition: (axis: "x" | "y" | "z", value: number) => void;
  clearCameraAxisCommand: () => void;
  syncCameraPosition: (position: { x: number; y: number; z: number }) => void;
  triggerCameraCommand: (type: CameraPresetType) => void;
  clearCameraCommand: () => void;
  setDoubleClickFocusEnabled: (enabled: boolean) => void;
  setShowInteractionDiagnostics: (enabled: boolean) => void;
  setViewingMode: (mode: ViewportViewingMode) => void;
  setViewportAppearance: (appearance: ViewportAppearance) => void;
  setRepresentationFilter: (filter: RepresentationFilter) => void;
  setPointCloudColorMode: (mode: PointCloudColorMode) => void;
  setPointCloudUniformColor: (hex: string) => void;
  setPointSize: (size: number) => void;
  setPointSizeAttenuation: (enabled: boolean) => void;
  setMeshRenderMode: (mode: MeshRenderMode) => void;
  setMeshShowEdges: (enabled: boolean) => void;
  setMeshSurfaceColor: (hex: string) => void;

  setSelectedNodeId: (nodeId: string | null) => void;
  setSelectedNodeIds: (nodeIds: string[]) => void;
  toggleSelectNodeId: (nodeId: string) => void;
  selectAllNodes: (nodeIds: string[]) => void;
  invertSelectedNodes: (allNodeIds: string[]) => void;
  setClipboardNodeIds: (nodeIds: string[]) => void;
  setPendingPlacementAsset: (asset: PendingPlacementAsset | null) => void;
  setPlacementSurfaceMode: (mode: PlacementSurfaceMode) => void;
  setModelLodLevel: (lod: ModelLodLevel) => void;
  setSurfaceSnapEnabled: (enabled: boolean) => void;
  setResizeAspectLock: (locked: boolean) => void;
  setDimensionLock: (locked: boolean) => void;
  toggleNodeExpanded: (nodeId: string) => void;
  setSelectedAssetId: (assetId: string | null) => void;
  toggleMultiSelectAsset: (assetId: string) => void;
  setSelectedAssetIds: (assetIds: string[]) => void;
  clearSelectedAssets: () => void;
  setPreviewAssetId: (assetId: string | null) => void;
  setActiveCaptureSetId: (captureSetId: string | null) => void;
  setAssetSearch: (query: string) => void;
  setAssetQualityFilter: (filter: AssetQualityFilter) => void;
  setAssetSortBy: (field: AssetSortField) => void;
  toggleAssetSortOrder: () => void;

  addUploadItems: (items: UploadQueueItem[]) => void;
  updateUploadItem: (id: string, patch: Partial<UploadQueueItem>) => void;
  removeUploadItem: (id: string) => void;
  clearCompletedUploads: (projectId: string) => void;
  setActiveReconstructionJobId: (jobId: string | null) => void;

  setTransformSpace: (space: TransformSpace) => void;
  toggleTransformSpace: () => void;
  setSnapEnabled: (enabled: boolean) => void;
  setTranslationSnap: (snap: number) => void;
  setRotationSnapDeg: (deg: number) => void;
  setScaleSnap: (snap: number) => void;
  setIsDraggingGizmo: (dragging: boolean) => void;
  setPointSelection: (
    nodeId: string | null,
    indices: number[],
    mode?: "replace" | "add"
  ) => void;
  invertPointSelection: (
    totalPoints: number,
    hiddenMask?: Set<number>
  ) => void;
  clearPointSelection: () => void;
  restorePreviousPointSelection: () => void;
  setSelectRegionRadius: (radius: number) => void;
  setClipPlane: (patch: Partial<ClipPlaneState>) => void;
  setMeasureMode: (mode: MeasureMode) => void;
  addMeasurePoint: (pt: [number, number, number]) => void;
  clearMeasurePoints: () => void;
  setPendingAnnotationPos: (pos: [number, number, number] | null) => void;
  setSaveStatus: (status: SaveStatus, error?: string | null) => void;

  resetWorkspaceLayout: () => void;
}

const PREFS_STORAGE_KEY = "stark_workspace_prefs_v1";

function persistPrefs(state: WorkspaceUiState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      PREFS_STORAGE_KEY,
      JSON.stringify({
        leftPanelOpen: state.leftPanelOpen,
        rightPanelOpen: state.rightPanelOpen,
        bottomPanelOpen: state.bottomPanelOpen,
        leftPanelWidth: state.leftPanelWidth,
        rightPanelWidth: state.rightPanelWidth,
        interactionMode: state.interactionMode,
        onboardingDismissed: state.onboardingDismissed,
        favoriteProjectIds: state.favoriteProjectIds,
        viewMode: state.viewMode,
      })
    );
  } catch {
    // Ignore storage quota / private mode failures
  }
}

export const useWorkspaceStore = create<WorkspaceUiState>((set) => ({
  viewMode: "grid",
  dashboardSection: "projects",
  searchQuery: "",
  sortBy: "updated_at",
  sortOrder: "desc",
  createModalOpen: false,
  favoriteProjectIds: [],
  commandPaletteOpen: false,

  interactionMode: "simple",
  onboardingDismissed: false,
  onboardingStep: 0,
  shortcutsHelpOpen: false,
  showDimensionsOverlay: true,
  leftPanelOpen: true,
  rightPanelOpen: true,
  bottomPanelOpen: false,
  fullscreenMode: false,
  aiFloatingMode: false,
  leftPanelWidth: 336,
  rightPanelWidth: 288,
  leftTab: "elements",
  previewLibraryAssetId: null,
  previewMaterialId: null,
  previewTemplateId: null,
  saveTemplateModalOpen: false,
  importModelModalOpen: false,
  saveAsAssetModalOpen: false,
  nodeMaterialMeta: {},
  rightTab: "inspector",
  centerTab: "viewport",
  bottomTab: "processing",
  activeTool: "select",
  showGrid: true,
  showAxes: false,
  showBoundingBoxes: false,
  showCameras: false,

  cameraMode: "perspective",
  cameraPosition: { x: 4.5, y: 3.2, z: 5.5 },
  cameraAxisCommand: null,
  cameraCommand: null,
  doubleClickFocusEnabled: false,
  showInteractionDiagnostics: false,
  viewingMode: "game",
  viewportAppearance: "high_graphics",
  representationFilter: "all",
  pointCloudColorMode: "rgb",
  pointCloudUniformColor: "#38bdf8",
  pointSize: 3.0,
  pointSizeAttenuation: true,
  meshRenderMode: "surface",
  meshShowEdges: false,
  meshSurfaceColor: "#94a3b8",

  selectedNodeId: null,
  selectedNodeIds: [],
  clipboardNodeIds: [],
  pendingPlacementAsset: null,
  placementSurfaceMode: "surface",
  modelLodLevel: "high",
  surfaceSnapEnabled: true,
  resizeAspectLock: false,
  dimensionLock: false,
  expandedNodeIds: {},
  selectedAssetId: null,
  selectedAssetIds: [],
  previewAssetId: null,
  activeCaptureSetId: null,
  assetSearch: "",
  assetQualityFilter: "all",
  assetSortBy: "created_at",
  assetSortOrder: "desc",
  uploadQueue: [],
  activeReconstructionJobId: null,

  transformSpace: "world",
  snapEnabled: false,
  translationSnap: 0.25,
  rotationSnapDeg: 15,
  scaleSnap: 0.1,
  isDraggingGizmo: false,
  selectedPointIndices: [],
  previousPointIndices: [],
  selectionPointCloudNodeId: null,
  selectRegionRadius: 0.45,
  clipPlane: { enabled: false, axis: "y", offset: 0, inverted: false },
  measureMode: "distance",
  measurePoints: [],
  pendingAnnotationPos: null,
  saveStatus: "saved",
  saveError: null,
  lastSavedAt: null,
  activeProposalPreview: null,

  setViewMode: (viewMode) =>
    set((s) => {
      const next = { ...s, viewMode };
      persistPrefs(next);
      return { viewMode };
    }),
  setDashboardSection: (dashboardSection) => set({ dashboardSection }),
  setSearchQuery: (searchQuery) => set({ searchQuery }),
  setSortBy: (sortBy) => set({ sortBy }),
  toggleSortOrder: () =>
    set((s) => ({ sortOrder: s.sortOrder === "asc" ? "desc" : "asc" })),
  setCreateModalOpen: (createModalOpen) => set({ createModalOpen }),
  toggleFavoriteProjectId: (projectId) =>
    set((s) => {
      const exists = s.favoriteProjectIds.includes(projectId);
      const favoriteProjectIds = exists
        ? s.favoriteProjectIds.filter((id) => id !== projectId)
        : [...s.favoriteProjectIds, projectId];
      persistPrefs({ ...s, favoriteProjectIds });
      return { favoriteProjectIds };
    }),
  setCommandPaletteOpen: (commandPaletteOpen) => set({ commandPaletteOpen }),

  setInteractionMode: (interactionMode) =>
    set((s) => {
      const advancedTools = new Set<WorkspaceTool>([
        "lasso",
        "box",
        "crop",
        "clip",
        "measure",
        "annotate",
      ]);
      const nextTool =
        interactionMode === "simple" && advancedTools.has(s.activeTool)
          ? "select"
          : s.activeTool;
      const nextCenter =
        interactionMode === "simple" &&
        (s.centerTab === "quality" || s.centerTab === "reconstruction")
          ? "viewport"
          : s.centerTab;
      const nextBottomOpen =
        interactionMode === "simple" ? false : s.bottomPanelOpen;
      persistPrefs({ ...s, interactionMode, bottomPanelOpen: nextBottomOpen });
      return {
        interactionMode,
        activeTool: nextTool,
        centerTab: nextCenter,
        bottomPanelOpen: nextBottomOpen,
        showAxes: interactionMode === "advanced" ? s.showAxes : false,
        showCameras: interactionMode === "advanced" ? s.showCameras : false,
        clipPlane:
          interactionMode === "simple"
            ? { ...s.clipPlane, enabled: false }
            : s.clipPlane,
      };
    }),
  setOnboardingDismissed: (onboardingDismissed) =>
    set((s) => {
      persistPrefs({ ...s, onboardingDismissed });
      return { onboardingDismissed };
    }),
  setOnboardingStep: (onboardingStep) =>
    set({ onboardingStep: Math.max(0, Math.min(3, onboardingStep)) }),
  setShortcutsHelpOpen: (shortcutsHelpOpen) => set({ shortcutsHelpOpen }),
  toggleDimensionsOverlay: () =>
    set((s) => ({ showDimensionsOverlay: !s.showDimensionsOverlay })),
  toggleLeftPanel: () =>
    set((s) => {
      const leftPanelOpen = !s.leftPanelOpen;
      persistPrefs({ ...s, leftPanelOpen });
      return { leftPanelOpen };
    }),
  setLeftPanelOpen: (leftPanelOpen) =>
    set((s) => {
      persistPrefs({ ...s, leftPanelOpen });
      return { leftPanelOpen };
    }),
  toggleRightPanel: () =>
    set((s) => {
      const rightPanelOpen = !s.rightPanelOpen;
      persistPrefs({ ...s, rightPanelOpen });
      return { rightPanelOpen };
    }),
  toggleBottomPanel: () =>
    set((s) => {
      const bottomPanelOpen = !s.bottomPanelOpen;
      persistPrefs({ ...s, bottomPanelOpen });
      return { bottomPanelOpen };
    }),
  toggleFullscreenMode: () =>
    set((s) => ({ fullscreenMode: !s.fullscreenMode })),
  setFullscreenMode: (fullscreenMode) => set({ fullscreenMode }),
  setAiFloatingMode: (aiFloatingMode) => set({ aiFloatingMode }),
  setLeftPanelWidth: (width) =>
    set((s) => {
      const leftPanelWidth = Math.max(260, Math.min(540, Math.round(width)));
      persistPrefs({ ...s, leftPanelWidth });
      return { leftPanelWidth };
    }),
  setRightPanelWidth: (width) =>
    set((s) => {
      const rightPanelWidth = Math.max(280, Math.min(520, Math.round(width)));
      persistPrefs({ ...s, rightPanelWidth });
      return { rightPanelWidth };
    }),
  hydratePreferences: () => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(PREFS_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw) as Partial<WorkspaceUiState>;
      set((s) => ({
        leftPanelOpen:
          typeof parsed.leftPanelOpen === "boolean" ? parsed.leftPanelOpen : s.leftPanelOpen,
        rightPanelOpen:
          typeof parsed.rightPanelOpen === "boolean" ? parsed.rightPanelOpen : s.rightPanelOpen,
        bottomPanelOpen:
          typeof parsed.bottomPanelOpen === "boolean" ? parsed.bottomPanelOpen : s.bottomPanelOpen,
        leftPanelWidth:
          typeof parsed.leftPanelWidth === "number" ? parsed.leftPanelWidth : s.leftPanelWidth,
        rightPanelWidth:
          typeof parsed.rightPanelWidth === "number" ? parsed.rightPanelWidth : s.rightPanelWidth,
        interactionMode:
          parsed.interactionMode === "simple" || parsed.interactionMode === "advanced"
            ? parsed.interactionMode
            : s.interactionMode,
        onboardingDismissed:
          typeof parsed.onboardingDismissed === "boolean"
            ? parsed.onboardingDismissed
            : s.onboardingDismissed,
        favoriteProjectIds: Array.isArray(parsed.favoriteProjectIds)
          ? parsed.favoriteProjectIds
          : s.favoriteProjectIds,
        viewMode:
          parsed.viewMode === "grid" || parsed.viewMode === "list" ? parsed.viewMode : s.viewMode,
      }));
    } catch {
      // Ignore malformed prefs
    }
  },
  setLeftTab: (tab) => {
    const normalized: WorkspaceLeftTab =
      (tab as string) === "assets" ? "uploads" : tab;
    set({ leftTab: normalized });
  },
  setPreviewLibraryAssetId: (previewLibraryAssetId) =>
    set({ previewLibraryAssetId }),
  setPreviewMaterialId: (previewMaterialId) => set({ previewMaterialId }),
  setPreviewTemplateId: (previewTemplateId) => set({ previewTemplateId }),
  setSaveTemplateModalOpen: (saveTemplateModalOpen) =>
    set({ saveTemplateModalOpen }),
  setImportModelModalOpen: (importModelModalOpen) =>
    set({ importModelModalOpen }),
  setSaveAsAssetModalOpen: (saveAsAssetModalOpen) =>
    set({ saveAsAssetModalOpen }),
  setNodeMaterialMeta: (nodeId, meta) =>
    set((s) => ({
      nodeMaterialMeta: { ...s.nodeMaterialMeta, [nodeId]: meta },
    })),
  setRightTab: (rightTab) => set({ rightTab }),
  setCenterTab: (centerTab) => set({ centerTab }),
  setActiveProposalPreview: (activeProposalPreview) => set({ activeProposalPreview }),
  setBottomTab: (bottomTab) => set({ bottomTab }),
  setActiveTool: (activeTool) => set({ activeTool }),
  toggleGrid: () => set((s) => ({ showGrid: !s.showGrid })),
  toggleAxes: () => set((s) => ({ showAxes: !s.showAxes })),
  toggleBoundingBoxes: () =>
    set((s) => ({ showBoundingBoxes: !s.showBoundingBoxes })),
  toggleCameras: () => set((s) => ({ showCameras: !s.showCameras })),

  setCameraMode: (cameraMode) => set({ cameraMode }),
  setCameraAxisPosition: (axis, value) =>
    set((s) => {
      const safe = Number.isFinite(value) ? Number(value.toFixed(2)) : s.cameraPosition[axis];
      const prevCmd = s.cameraAxisCommand;
      return {
        cameraPosition: { ...s.cameraPosition, [axis]: safe },
        cameraAxisCommand: {
          x: axis === "x" ? safe : prevCmd?.x,
          y: axis === "y" ? safe : prevCmd?.y,
          z: axis === "z" ? safe : prevCmd?.z,
          seq: (prevCmd?.seq ?? 0) + 1,
        },
      };
    }),
  clearCameraAxisCommand: () => set({ cameraAxisCommand: null }),
  syncCameraPosition: (position) =>
    set((s) => {
      const rx = Number(position.x.toFixed(2));
      const ry = Number(position.y.toFixed(2));
      const rz = Number(position.z.toFixed(2));
      if (
        Math.abs(s.cameraPosition.x - rx) < 0.01 &&
        Math.abs(s.cameraPosition.y - ry) < 0.01 &&
        Math.abs(s.cameraPosition.z - rz) < 0.01
      ) {
        return s;
      }
      return { cameraPosition: { x: rx, y: ry, z: rz } };
    }),
  triggerCameraCommand: (type) =>
    set((s) => ({
      cameraCommand: { type, seq: (s.cameraCommand?.seq ?? 0) + 1 },
    })),
  clearCameraCommand: () => set({ cameraCommand: null }),
  setDoubleClickFocusEnabled: (doubleClickFocusEnabled) =>
    set({ doubleClickFocusEnabled }),
  setShowInteractionDiagnostics: (showInteractionDiagnostics) =>
    set({ showInteractionDiagnostics }),
  setViewingMode: (viewingMode) =>
    set((s) => {
      if (viewingMode === "point_cloud") {
        return {
          viewingMode,
          representationFilter: "all",
          meshRenderMode: "surface",
          meshShowEdges: false,
        };
      }
      if (viewingMode === "edit") {
        return {
          viewingMode,
          representationFilter: "all",
          meshRenderMode: "surface",
          meshShowEdges: true,
          viewportAppearance:
            s.viewportAppearance === "dots" || s.viewportAppearance === "splat"
              ? "high_graphics"
              : s.viewportAppearance,
        };
      }
      if (viewingMode === "component") {
        return {
          viewingMode,
          representationFilter: "all",
          meshRenderMode: "surface",
          meshShowEdges: false,
          viewportAppearance:
            s.viewportAppearance === "dots" || s.viewportAppearance === "splat"
              ? "high_graphics"
              : s.viewportAppearance,
        };
      }
      // Game mode
      return {
        viewingMode: "game",
        representationFilter: "all",
        meshRenderMode: "surface",
        meshShowEdges: false,
        viewportAppearance:
          s.viewportAppearance === "dots" || s.viewportAppearance === "splat"
            ? "high_graphics"
            : s.viewportAppearance,
      };
    }),
  setViewportAppearance: (viewportAppearance) =>
    set((s) => ({
      viewportAppearance,
      viewingMode:
        viewportAppearance === "dots"
          ? "point_cloud"
          : viewportAppearance === "wireframe"
            ? "edit"
            : s.viewingMode === "point_cloud"
              ? "game"
              : s.viewingMode,
      representationFilter: "all",
      meshRenderMode:
        viewportAppearance === "wireframe" ? "wireframe" : "surface",
      meshShowEdges: viewportAppearance === "sketch_3d" || viewportAppearance === "wireframe",
    })),
  setRepresentationFilter: (representationFilter) =>
    set({ representationFilter }),
  setPointCloudColorMode: (pointCloudColorMode) => set({ pointCloudColorMode }),
  setPointCloudUniformColor: (pointCloudUniformColor) =>
    set({ pointCloudUniformColor }),
  setPointSize: (pointSize) => set({ pointSize }),
  setPointSizeAttenuation: (pointSizeAttenuation) =>
    set({ pointSizeAttenuation }),
  setMeshRenderMode: (meshRenderMode) => set({ meshRenderMode }),
  setMeshShowEdges: (meshShowEdges) => set({ meshShowEdges }),
  setMeshSurfaceColor: (meshSurfaceColor) => set({ meshSurfaceColor }),

  setSelectedNodeId: (selectedNodeId) =>
    set({
      selectedNodeId,
      selectedNodeIds: selectedNodeId ? [selectedNodeId] : [],
      selectedAssetId: null,
    }),
  setSelectedNodeIds: (selectedNodeIds) =>
    set({
      selectedNodeIds,
      selectedNodeId: selectedNodeIds[selectedNodeIds.length - 1] ?? null,
      selectedAssetId: null,
    }),
  toggleSelectNodeId: (nodeId) =>
    set((s) => {
      const exists = s.selectedNodeIds.includes(nodeId);
      const next = exists
        ? s.selectedNodeIds.filter((id) => id !== nodeId)
        : [...s.selectedNodeIds, nodeId];
      return {
        selectedNodeIds: next,
        selectedNodeId: next[next.length - 1] ?? null,
        selectedAssetId: null,
      };
    }),
  selectAllNodes: (nodeIds) =>
    set({
      selectedNodeIds: nodeIds,
      selectedNodeId: nodeIds[nodeIds.length - 1] ?? null,
      selectedAssetId: null,
    }),
  invertSelectedNodes: (allNodeIds) =>
    set((s) => {
      const cur = new Set(s.selectedNodeIds);
      const next = allNodeIds.filter((id) => !cur.has(id));
      return {
        selectedNodeIds: next,
        selectedNodeId: next[next.length - 1] ?? null,
        selectedAssetId: null,
      };
    }),
  setClipboardNodeIds: (clipboardNodeIds) => set({ clipboardNodeIds }),
  setPendingPlacementAsset: (pendingPlacementAsset) =>
    set({ pendingPlacementAsset }),
  setPlacementSurfaceMode: (placementSurfaceMode) =>
    set({ placementSurfaceMode }),
  setModelLodLevel: (modelLodLevel) => set({ modelLodLevel }),
  setSurfaceSnapEnabled: (surfaceSnapEnabled) => set({ surfaceSnapEnabled }),
  setResizeAspectLock: (resizeAspectLock) => set({ resizeAspectLock }),
  setDimensionLock: (dimensionLock) => set({ dimensionLock }),
  toggleNodeExpanded: (nodeId) =>
    set((s) => ({
      expandedNodeIds: {
        ...s.expandedNodeIds,
        [nodeId]: s.expandedNodeIds[nodeId] === false,
      },
    })),
  setSelectedAssetId: (selectedAssetId) =>
    set({ selectedAssetId, selectedNodeId: null }),
  toggleMultiSelectAsset: (assetId) =>
    set((s) => {
      const exists = s.selectedAssetIds.includes(assetId);
      const next = exists
        ? s.selectedAssetIds.filter((id) => id !== assetId)
        : [...s.selectedAssetIds, assetId];
      return {
        selectedAssetIds: next,
        selectedAssetId: assetId,
        selectedNodeId: null,
      };
    }),
  setSelectedAssetIds: (selectedAssetIds) => set({ selectedAssetIds }),
  clearSelectedAssets: () => set({ selectedAssetIds: [] }),
  setPreviewAssetId: (previewAssetId) => set({ previewAssetId }),
  setActiveCaptureSetId: (activeCaptureSetId) => set({ activeCaptureSetId }),
  setAssetSearch: (assetSearch) => set({ assetSearch }),
  setAssetQualityFilter: (assetQualityFilter) => set({ assetQualityFilter }),
  setAssetSortBy: (assetSortBy) => set({ assetSortBy }),
  toggleAssetSortOrder: () =>
    set((s) => ({ assetSortOrder: s.assetSortOrder === "asc" ? "desc" : "asc" })),

  addUploadItems: (items) =>
    set((s) => ({ uploadQueue: [...items, ...s.uploadQueue] })),
  updateUploadItem: (id, patch) =>
    set((s) => ({
      uploadQueue: s.uploadQueue.map((item) =>
        item.id === id ? { ...item, ...patch } : item
      ),
    })),
  removeUploadItem: (id) =>
    set((s) => ({
      uploadQueue: s.uploadQueue.filter((item) => item.id !== id),
    })),
  clearCompletedUploads: (projectId) =>
    set((s) => ({
      uploadQueue: s.uploadQueue.filter(
        (item) =>
          item.projectId !== projectId ||
          item.status === "uploading" ||
          item.status === "queued"
      ),
    })),
  setActiveReconstructionJobId: (activeReconstructionJobId) =>
    set({ activeReconstructionJobId }),

  setTransformSpace: (transformSpace) => set({ transformSpace }),
  toggleTransformSpace: () =>
    set((s) => ({
      transformSpace: s.transformSpace === "world" ? "local" : "world",
    })),
  setSnapEnabled: (snapEnabled) => set({ snapEnabled }),
  setTranslationSnap: (translationSnap) => set({ translationSnap }),
  setRotationSnapDeg: (rotationSnapDeg) => set({ rotationSnapDeg }),
  setScaleSnap: (scaleSnap) => set({ scaleSnap }),
  setIsDraggingGizmo: (isDraggingGizmo) => set({ isDraggingGizmo }),
  setPointSelection: (nodeId, indices, mode = "replace") =>
    set((s) => {
      const prev =
        s.selectedPointIndices.length > 0
          ? s.selectedPointIndices
          : s.previousPointIndices;
      if (mode === "add" && s.selectionPointCloudNodeId === nodeId) {
        const merged = new Set<number>(s.selectedPointIndices);
        for (const idx of indices) merged.add(idx);
        return {
          previousPointIndices: prev,
          selectedPointIndices: Array.from(merged).sort((a, b) => a - b),
          selectionPointCloudNodeId: nodeId,
        };
      }
      const unique = Array.from(new Set(indices)).sort((a, b) => a - b);
      return {
        previousPointIndices: prev,
        selectedPointIndices: unique,
        selectionPointCloudNodeId: nodeId,
      };
    }),
  invertPointSelection: (totalPoints, hiddenMask) =>
    set((s) => {
      if (totalPoints <= 0) return s;
      const curSet = new Set(s.selectedPointIndices);
      const next: number[] = [];
      for (let i = 0; i < totalPoints; i += 1) {
        if (hiddenMask?.has(i)) continue;
        if (!curSet.has(i)) next.push(i);
      }
      return {
        previousPointIndices:
          s.selectedPointIndices.length > 0
            ? s.selectedPointIndices
            : s.previousPointIndices,
        selectedPointIndices: next,
      };
    }),
  clearPointSelection: () =>
    set((s) => ({
      previousPointIndices:
        s.selectedPointIndices.length > 0
          ? s.selectedPointIndices
          : s.previousPointIndices,
      selectedPointIndices: [],
    })),
  restorePreviousPointSelection: () =>
    set((s) => ({
      selectedPointIndices: s.previousPointIndices,
      previousPointIndices: s.selectedPointIndices,
    })),
  setSelectRegionRadius: (selectRegionRadius) => set({ selectRegionRadius }),
  setClipPlane: (patch) =>
    set((s) => ({ clipPlane: { ...s.clipPlane, ...patch } })),
  setMeasureMode: (measureMode) => set({ measureMode, measurePoints: [] }),
  addMeasurePoint: (pt) =>
    set((s) => {
      const maxPts = s.measureMode === "angle" ? 3 : 2;
      const next =
        s.measurePoints.length >= maxPts ? [pt] : [...s.measurePoints, pt];
      return { measurePoints: next };
    }),
  clearMeasurePoints: () => set({ measurePoints: [] }),
  setPendingAnnotationPos: (pendingAnnotationPos) =>
    set({ pendingAnnotationPos }),
  setSaveStatus: (saveStatus, saveError = null) =>
    set((s) => ({
      saveStatus,
      saveError,
      lastSavedAt: saveStatus === "saved" ? Date.now() : s.lastSavedAt,
    })),

  resetWorkspaceLayout: () =>
    set({
      interactionMode: "simple",
      leftPanelOpen: true,
      rightPanelOpen: true,
      bottomPanelOpen: false,
      leftPanelWidth: 336,
      rightPanelWidth: 288,
      leftTab: "elements",
      centerTab: "viewport",
      bottomTab: "processing",
      activeTool: "select",
      showGrid: true,
      showAxes: false,
      showBoundingBoxes: false,
      showCameras: false,
    }),
}));
