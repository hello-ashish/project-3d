"use client";

import Link from "next/link";
import { useEffect, useState, type RefObject } from "react";
import type { Project, Representation } from "@stark/shared-types";
import type { SceneNode } from "@stark/scene-schema";
import {
  AlertTriangle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  Compass,
  Copy,
  Crop,
  Download,
  Eye,
  EyeOff,
  FileUp,
  Grid3x3,
  Hand,
  HelpCircle,
  Layers,
  Magnet,
  Maximize2,
  MessageSquare,
  Minimize2,
  MoreHorizontal,
  MousePointer,
  Move,
  Orbit,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Pencil,
  Plus,
  Redo2,
  RotateCcw,
  RotateCw,
  Ruler,
  Save,
  Scissors,
  Search,
  Share2,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Undo2,
} from "lucide-react";

import { UserAccountMenu } from "@/components/layout/UserAccountMenu";
import {
  Divider,
  IconButton,
  Popover,
  SegmentedControl,
  ThemeToggleButton,
  useToast,
} from "@/components/ui";
import {
  downloadAuthenticatedFile,
  getReconstructionArtifactUrl,
  getSceneExportGlbUrl,
  getSceneMultiExportUrl,
  getStarkprojExportUrl,
  type ExportModelFormat,
} from "@/lib/api";
import {
  useWorkspaceStore,
  type CameraPresetType,
  type RepresentationFilter,
  type ViewportAppearance,
  type ViewportViewingMode,
  type WorkspaceTool,
} from "@/stores/workspace-store";
import {
  computeVisibleToolbarActions,
  type ToolbarActionId,
} from "@/components/viewport/manipulation-math";

const ADVANCED_TOOLS: ReadonlyArray<{
  id: WorkspaceTool;
  label: string;
  icon: typeof Orbit;
}> = [
  { id: "orbit", label: "Orbit", icon: Orbit },
  { id: "pan", label: "Pan", icon: Hand },
  { id: "push_pull", label: "Push/Pull Face (P)", icon: Layers },
  { id: "lasso", label: "Lasso Points", icon: Scissors },
  { id: "box", label: "Box Select", icon: Square },
  { id: "crop", label: "Crop Points", icon: Crop },
  { id: "clip", label: "Clip Plane", icon: Scissors },
  { id: "measure", label: "Measure", icon: Ruler },
  { id: "annotate", label: "Annotate", icon: MessageSquare },
];

const CAMERA_PRESETS: ReadonlyArray<{ id: CameraPresetType; label: string }> = [
  { id: "front", label: "Front" },
  { id: "back", label: "Back" },
  { id: "left", label: "Left" },
  { id: "right", label: "Right" },
  { id: "top", label: "Top" },
  { id: "bottom", label: "Bottom" },
];

export interface StudioTopToolbarProps {
  project: Project;
  sceneNodes: SceneNode[];
  representations: Representation[];
  selectedNode: SceneNode | null;
  hasPointSelection: boolean;
  canUndo: boolean;
  canRedo: boolean;
  isUndoPending: boolean;
  isRedoPending: boolean;
  isSaving: boolean;
  isVersionPending: boolean;
  hasScanArtifactJob: { jobId: string } | null;
  sceneExportFormat: ExportModelFormat;
  starkprojInputRef: RefObject<HTMLInputElement | null>;
  onSelectExportFormat: (fmt: ExportModelFormat) => void;
  onUndo: () => void;
  onRedo: () => void;
  onQuickConstruct: (slug: string, label: string) => void;
  onSaveCheckpoint: () => void;
  onDuplicateSelected: () => void;
  onToggleSelectedVisibility: () => void;
  onDeleteSelected: () => void;
  onOpenAttribution: () => void;
  onOpenRenameProject: () => void;
}

export function StudioTopToolbar({
  project,
  sceneNodes,
  representations,
  selectedNode,
  hasPointSelection,
  canUndo,
  canRedo,
  isUndoPending,
  isRedoPending,
  isSaving,
  isVersionPending,
  hasScanArtifactJob,
  sceneExportFormat,
  starkprojInputRef,
  onSelectExportFormat,
  onUndo,
  onRedo,
  onQuickConstruct,
  onSaveCheckpoint,
  onDuplicateSelected,
  onToggleSelectedVisibility,
  onDeleteSelected,
  onOpenAttribution,
  onOpenRenameProject,
}: StudioTopToolbarProps) {
  const {
    interactionMode,
    setInteractionMode,
    leftPanelOpen,
    rightPanelOpen,
    bottomPanelOpen,
    fullscreenMode,
    activeTool,
    snapEnabled,
    transformSpace,
    resizeAspectLock,
    showGrid,
    showAxes,
    showBoundingBoxes,
    showCameras,
    showRuler,
    workplaneEnabled,
    workplaneElevation,
    showDimensionsOverlay,
    doubleClickFocusEnabled,
    showInteractionDiagnostics,
    cameraMode,
    viewingMode,
    viewportAppearance,
    representationFilter,
    clipPlane,
    saveStatus,
    saveError,
    setActiveTool,
    setSnapEnabled,
    toggleTransformSpace,
    setResizeAspectLock,
    toggleGrid,
    toggleAxes,
    toggleBoundingBoxes,
    toggleCameras,
    toggleRuler,
    setWorkplaneEnabled,
    setWorkplaneElevation,
    toggleDimensionsOverlay,
    setDoubleClickFocusEnabled,
    setShowInteractionDiagnostics,
    setCameraMode,
    triggerCameraCommand,
    setViewingMode,
    setViewportAppearance,
    setRepresentationFilter,
    setClipPlane,
    toggleLeftPanel,
    toggleRightPanel,
    toggleBottomPanel,
    toggleFullscreenMode,
    setLeftTab,
    setRightTab,
    setCommandPaletteOpen,
    setImportModelModalOpen,
    setShareModalOpen,
    setPresentationModalOpen,
    setShortcutsHelpOpen,
  } = useWorkspaceStore();

  const toast = useToast();
  const [viewportWidth, setViewportWidth] = useState<number>(1440);

  const handleExportDownload = async (url: string, filename: string) => {
    try {
      await downloadAuthenticatedFile(url, filename);
      toast.success("Export downloaded", filename);
    } catch (err) {
      toast.error(
        "Export failed",
        err instanceof Error ? err.message : "Could not export scene file"
      );
    }
  };

  useEffect(() => {
    const sync = () => setViewportWidth(window.innerWidth);
    sync();
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, []);

  const layout = computeVisibleToolbarActions(viewportWidth);
  const inlineSet = new Set<ToolbarActionId>(layout.inlineIds);

  const canActOnSelection = Boolean(selectedNode || hasPointSelection);
  const canDeleteSelection = Boolean(
    hasPointSelection || (selectedNode && !selectedNode.locked)
  );

  return (
    <div className="shrink-0 border-b border-stark-border bg-stark-surface">
      {/* Row 1: Calm Studio Header Bar */}
      <header className="flex h-12 items-center justify-between gap-2 px-3">
        {/* Left: Back, Brand, Editable Project Title, Save Status */}
        <div className="flex min-w-0 items-center gap-2">
          <Link
            href="/projects"
            title="Back to Projects"
            aria-label="Back to Projects"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-starkSm border border-stark-border bg-stark-panel text-stark-muted transition-colors hover:border-stark-borderStrong hover:text-stark-text"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>

          <div className="hidden items-center gap-1.5 sm:flex">
            <Layers className="h-4 w-4 text-stark-accent" />
            <span className="font-mono text-[11px] font-semibold tracking-[0.16em] text-stark-dim">
              STARK
            </span>
          </div>

          <span className="hidden h-4 w-px bg-stark-border sm:inline-block" />

          <button
            type="button"
            onClick={onOpenRenameProject}
            title="Rename project"
            className="group flex min-w-0 items-center gap-1.5 rounded-starkSm px-1.5 py-1 text-left transition-colors hover:bg-stark-panel"
          >
            <h1 className="max-w-[180px] truncate font-sans text-xs font-semibold text-stark-text sm:max-w-[260px]">
              {project.name}
            </h1>
            <Pencil className="h-3 w-3 shrink-0 text-stark-dim opacity-0 transition-opacity group-hover:opacity-100" />
          </button>

          <span
            title={saveError ?? undefined}
            className={`hidden items-center gap-1 rounded px-1.5 py-0.5 font-sans text-[11px] md:inline-flex ${
              saveStatus === "save_failed"
                ? "text-stark-fault"
                : saveStatus === "unsaved"
                  ? "text-stark-warn"
                  : isSaving
                    ? "text-stark-accent"
                    : "text-stark-ok"
            }`}
          >
            {saveStatus === "save_failed" || saveStatus === "unsaved" ? (
              <AlertTriangle className="h-3 w-3" />
            ) : (
              <CheckCircle2 className="h-3 w-3" />
            )}
            <span>
              {isSaving
                ? "Saving..."
                : saveStatus === "unsaved"
                  ? "Unsaved"
                  : saveStatus === "save_failed"
                    ? "Error"
                    : "Saved"}
            </span>
          </span>
        </div>

        {/* Center/Right: Simple | Advanced Mode Switcher + Core File Actions */}
        <div className="flex shrink-0 items-center gap-1.5">
          <SegmentedControl
            size="xs"
            ariaLabel="Workspace mode"
            value={interactionMode}
            onChange={(m) => setInteractionMode(m)}
            options={[
              { id: "simple", label: "Simple" },
              { id: "advanced", label: "Advanced" },
            ]}
          />

          <button
            type="button"
            title="Save version snapshot"
            aria-label="Save version snapshot"
            disabled={isVersionPending}
            onClick={onSaveCheckpoint}
            className="hidden h-7 items-center gap-1.5 rounded-starkSm border border-stark-border bg-stark-panel px-2.5 font-sans text-xs font-medium text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent sm:inline-flex disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">Save</span>
          </button>

          <button
            type="button"
            title="Import custom 3D model (GLB, glTF, OBJ, STL, PLY)"
            aria-label="Import 3D Model"
            onClick={() => setImportModelModalOpen(true)}
            className="hidden h-7 items-center gap-1 rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-xs text-stark-muted transition-colors hover:border-stark-accent hover:text-stark-accent md:inline-flex"
          >
            <FileUp className="h-3.5 w-3.5 text-cyan-300" />
            <span className="hidden xl:inline">Import</span>
          </button>

          <Popover
            align="right"
            trigger={({ toggle }) => (
              <button
                type="button"
                onClick={toggle}
                aria-label="Export scene or package"
                title="Export 3D scene (.starkproj, GLB, OBJ, STL)"
                className="inline-flex h-7 items-center gap-1 rounded-starkSm border border-stark-accent/45 bg-stark-accentMuted/20 px-2.5 font-sans text-xs font-medium text-stark-accent transition-colors hover:bg-stark-accentMuted/35"
              >
                <Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Export</span>
              </button>
            )}
          >
            {(close) => (
              <div className="w-56 space-y-1 p-1 font-sans">
                <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                  Project Archive
                </div>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    void handleExportDownload(
                      getStarkprojExportUrl(project.id),
                      `${project.name.replace(/[^a-z0-9-_]+/gi, "_") || "scene"}.starkproj`
                    );
                  }}
                  className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-xs font-medium text-stark-accent hover:bg-stark-hover"
                >
                  <span>Download .starkproj</span>
                  <Download className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    starkprojInputRef.current?.click();
                  }}
                  className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-xs text-stark-text hover:bg-stark-hover"
                >
                  <span>Open .starkproj Archive...</span>
                  <FileUp className="h-3.5 w-3.5 text-stark-dim" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    onOpenAttribution();
                  }}
                  className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-xs text-stark-text hover:bg-stark-hover"
                >
                  <span>Asset Attribution</span>
                  <ShieldCheck className="h-3.5 w-3.5 text-stark-ok" />
                </button>

                <Divider className="my-1" />
                <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                  Export 3D Model
                </div>
                {sceneNodes.some((n) => Boolean(n.representationId)) ? (
                  <div className="grid grid-cols-1 gap-0.5">
                    {(["glb", "gltf", "obj", "stl", "ply"] as ExportModelFormat[]).map(
                      (fmt) => (
                        <button
                          key={fmt}
                          type="button"
                          onClick={() => {
                            onSelectExportFormat(fmt);
                            close();
                            void handleExportDownload(
                              fmt === "glb"
                                ? getSceneExportGlbUrl(project.id)
                                : getSceneMultiExportUrl(project.id, fmt),
                              `${project.name.replace(/[^a-z0-9-_]+/gi, "_") || "scene"}.${fmt}`
                            );
                          }}
                          className={`flex w-full items-center justify-between rounded-starkSm px-2 py-1 text-left text-xs hover:bg-stark-hover ${
                            sceneExportFormat === fmt
                              ? "font-medium text-stark-accent"
                              : "text-stark-text"
                          }`}
                        >
                          <span>Scene as {fmt.toUpperCase()}</span>
                          <Download className="h-3 w-3 text-stark-dim" />
                        </button>
                      )
                    )}
                  </div>
                ) : (
                  <div className="px-2 py-1 text-[11px] text-stark-dim">
                    Add 3D objects to export models.
                  </div>
                )}

                {hasScanArtifactJob && (
                  <>
                    <Divider className="my-1" />
                    <button
                      type="button"
                      onClick={() => {
                        close();
                        void handleExportDownload(
                          getReconstructionArtifactUrl(
                            project.id,
                            hasScanArtifactJob.jobId,
                            "processed_point_cloud"
                          ),
                          `${project.name.replace(/[^a-z0-9-_]+/gi, "_") || "scan"}-point-cloud.ply`
                        );
                      }}
                      className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-xs text-stark-text hover:bg-stark-hover"
                    >
                      <span>Scan Point Cloud (PLY)</span>
                      <Download className="h-3 w-3 text-stark-dim" />
                    </button>
                  </>
                )}
              </div>
            )}
          </Popover>

          <button
            type="button"
            onClick={() => setPresentationModalOpen(true)}
            title="Named Camera Views & Studio Render Capture"
            aria-label="Views and Renders"
            className="hidden h-7 items-center gap-1 rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-xs text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent lg:inline-flex"
          >
            <Camera className="h-3.5 w-3.5 text-stark-accent" />
            <span className="hidden xl:inline">Views</span>
          </button>

          <button
            type="button"
            onClick={() => setShareModalOpen(true)}
            title="Collaborators, Read-Only Share Links & Embed"
            aria-label="Share project"
            className="hidden h-7 items-center gap-1 rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-xs text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent md:inline-flex"
          >
            <Share2 className="h-3.5 w-3.5 text-stark-accent" />
            <span className="hidden xl:inline">Share</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setRightTab("ai");
              if (!rightPanelOpen) toggleRightPanel();
            }}
            title="AI Design Assistant (Ctrl/Cmd+J)"
            aria-label="Open AI Assistant"
            className="hidden h-7 items-center gap-1 rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-xs font-medium text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent lg:inline-flex"
          >
            <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
            <span>AI</span>
          </button>

          <ThemeToggleButton className="h-7" />

          <IconButton
            size="sm"
            label="Keyboard shortcuts (?)"
            onClick={() => setShortcutsHelpOpen(true)}
          >
            <HelpCircle className="h-4 w-4" />
          </IconButton>

          <UserAccountMenu />
        </div>
      </header>

      {/* Row 2: Calm Icon-Only Editing Toolbar (Canva Style) */}
      <div className="flex h-11 items-center justify-between gap-2 border-t border-stark-border/70 bg-stark-panel/70 px-3">
        {/* Left/Center Icon Editing Strip */}
        <div className="flex items-center gap-1">
          {/* History Group */}
          <IconButton
            size="md"
            label="Undo (Ctrl/Cmd+Z)"
            disabled={!canUndo || isUndoPending}
            onClick={onUndo}
          >
            <Undo2 className="h-4 w-4" />
          </IconButton>
          <IconButton
            size="md"
            label="Redo (Ctrl/Cmd+Shift+Z)"
            disabled={!canRedo || isRedoPending}
            onClick={onRedo}
          >
            <Redo2 className="h-4 w-4" />
          </IconButton>

          <span className="mx-1 h-5 w-px bg-stark-border" />

          {/* Core Tools Group */}
          <IconButton
            size="md"
            label="Select & Move on Floor (V)"
            active={activeTool === "select"}
            onClick={() => setActiveTool("select")}
          >
            <MousePointer className="h-4 w-4" />
          </IconButton>

          <Popover
            align="left"
            trigger={({ toggle }) => (
              <IconButton
                size="md"
                label="Add 3D Object"
                onClick={toggle}
                className="border-stark-accent/35 bg-stark-accentMuted/25 text-stark-accent hover:bg-stark-accentMuted/45"
              >
                <Plus className="h-4 w-4" />
              </IconButton>
            )}
          >
            {(close) => (
              <div className="w-52 space-y-0.5 font-sans">
                <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                  Quick Add Object
                </div>
                {(
                  [
                    { slug: "shape.cube", label: "Box / Cube" },
                    { slug: "shape.sphere", label: "Sphere" },
                    { slug: "shape.cylinder", label: "Cylinder" },
                    { slug: "arch.wall", label: "Wall" },
                    { slug: "arch.floor", label: "Floor Slab" },
                    { slug: "arch.door", label: "Door" },
                    { slug: "arch.window", label: "Window" },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.slug}
                    type="button"
                    onClick={() => {
                      close();
                      onQuickConstruct(item.slug, item.label);
                    }}
                    className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left text-xs text-stark-text hover:bg-stark-elevated"
                  >
                    <Plus className="h-3.5 w-3.5 text-stark-accent" />
                    <span>{item.label}</span>
                  </button>
                ))}
                <Divider className="my-1" />
                <button
                  type="button"
                  onClick={() => {
                    close();
                    setLeftTab("elements");
                    if (!leftPanelOpen) toggleLeftPanel();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left text-xs font-medium text-stark-accent hover:bg-stark-accentMuted/25"
                >
                  <Layers className="h-3.5 w-3.5" />
                  <span>Browse Elements Library</span>
                </button>
              </div>
            )}
          </Popover>

          <IconButton
            size="md"
            label="Move Axes (W)"
            active={activeTool === "move"}
            onClick={() => setActiveTool("move")}
          >
            <Move className="h-4 w-4" />
          </IconButton>

          {inlineSet.has("rotate") && (
            <IconButton
              size="md"
              label="Rotate Ring (E)"
              active={activeTool === "rotate"}
              onClick={() => setActiveTool("rotate")}
            >
              <RotateCw className="h-4 w-4" />
            </IconButton>
          )}

          {inlineSet.has("scale") && (
            <IconButton
              size="md"
              label="Resize Handles (R)"
              active={activeTool === "scale"}
              onClick={() => setActiveTool("scale")}
            >
              <Maximize2 className="h-4 w-4" />
            </IconButton>
          )}

          {/* Snap & Grid Group */}
          {(inlineSet.has("snap") || inlineSet.has("grid")) && (
            <span className="mx-1 h-5 w-px bg-stark-border" />
          )}

          {inlineSet.has("snap") && (
            <IconButton
              size="md"
              label={snapEnabled ? "Grid Snap: On" : "Grid Snap: Off"}
              active={snapEnabled}
              onClick={() => setSnapEnabled(!snapEnabled)}
            >
              <Magnet className="h-4 w-4" />
            </IconButton>
          )}

          {inlineSet.has("grid") && (
            <IconButton
              size="md"
              label={showGrid ? "Hide Floor Grid" : "Show Floor Grid"}
              active={showGrid}
              onClick={toggleGrid}
            >
              <Grid3x3 className="h-4 w-4" />
            </IconButton>
          )}

          <button
            type="button"
            onClick={toggleTransformSpace}
            title="Switch Move/Rotate gizmo axes between World and Object Local space"
            className="hidden h-7 items-center rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-[11px] font-medium text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent sm:inline-flex"
          >
            {transformSpace === "world" ? "World Axes" : "Local Axes"}
          </button>

          <span className="mx-1 h-5 w-px bg-stark-border" />

          {/* View Popover */}
          {inlineSet.has("view") && (
            <Popover
              align="left"
              trigger={({ toggle }) => (
                <IconButton
                  size="md"
                  label="Camera & Canvas View"
                  onClick={toggle}
                >
                  <Eye className="h-4 w-4" />
                </IconButton>
              )}
            >
              {(close) => (
                <div className="w-56 space-y-2 p-1 font-sans">
                  <div className="flex items-center justify-between px-1">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                      Camera Projection
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setCameraMode(
                          cameraMode === "perspective" ? "orthographic" : "perspective"
                        )
                      }
                      className="rounded border border-stark-borderStrong bg-stark-surface px-2 py-0.5 text-[10px] font-medium text-stark-accent"
                    >
                      {cameraMode === "perspective" ? "Perspective" : "Orthographic"}
                    </button>
                  </div>

                  <div className="grid grid-cols-3 gap-1">
                    {CAMERA_PRESETS.map((preset) => (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() => {
                          triggerCameraCommand(preset.id);
                          close();
                        }}
                        className="rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-text hover:border-stark-accent hover:text-stark-accent"
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>

                  <div className="grid grid-cols-2 gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        triggerCameraCommand("focus");
                        close();
                      }}
                      className="flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-text hover:border-stark-accent"
                    >
                      <Compass className="h-3 w-3" />
                      <span>Focus (F)</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        triggerCameraCommand("reset");
                        close();
                      }}
                      className="flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-text hover:border-stark-accent"
                    >
                      <RotateCcw className="h-3 w-3" />
                      <span>Reset View</span>
                    </button>
                  </div>

                  <Divider />

                  <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                    <span>Dimension Labels</span>
                    <input
                      type="checkbox"
                      checked={showDimensionsOverlay}
                      onChange={toggleDimensionsOverlay}
                      className="accent-stark-accent"
                    />
                  </label>

                  <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                    <span>Double-Click Focus</span>
                    <input
                      type="checkbox"
                      checked={doubleClickFocusEnabled}
                      onChange={(e) => setDoubleClickFocusEnabled(e.target.checked)}
                      className="accent-stark-accent"
                    />
                  </label>

                  <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                    <span>Interaction Diagnostics</span>
                    <input
                      type="checkbox"
                      checked={showInteractionDiagnostics}
                      onChange={(e) => setShowInteractionDiagnostics(e.target.checked)}
                      className="accent-stark-accent"
                    />
                  </label>

                  {interactionMode === "advanced" && (
                    <>
                      <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                        <span>XYZ Origin Axes</span>
                        <input
                          type="checkbox"
                          checked={showAxes}
                          onChange={toggleAxes}
                          className="accent-stark-accent"
                        />
                      </label>
                      <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                        <span>All Bounding Boxes</span>
                        <input
                          type="checkbox"
                          checked={showBoundingBoxes}
                          onChange={toggleBoundingBoxes}
                          className="accent-stark-accent"
                        />
                      </label>
                      <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                        <span>Camera Frustums</span>
                        <input
                          type="checkbox"
                          checked={showCameras}
                          onChange={toggleCameras}
                          className="accent-stark-accent"
                        />
                      </label>
                      <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                        <span>3D Rulers</span>
                        <input
                          type="checkbox"
                          checked={showRuler}
                          onChange={toggleRuler}
                          className="accent-stark-accent"
                        />
                      </label>
                      <label className="flex cursor-pointer items-center justify-between px-1 text-xs text-stark-text">
                        <span>Workplane (Y={workplaneElevation.toFixed(1)}m)</span>
                        <input
                          type="checkbox"
                          checked={workplaneEnabled}
                          onChange={(e) => {
                            setWorkplaneEnabled(e.target.checked);
                            if (selectedNode?.bounds?.max?.y !== undefined && e.target.checked) {
                              setWorkplaneElevation(Number(selectedNode.bounds.max.y.toFixed(2)));
                            }
                          }}
                          className="accent-stark-accent"
                        />
                      </label>
                    </>
                  )}
                </div>
              )}
            </Popover>
          )}

          {/* More Menu (includes dynamically collapsed items + selection/workspace actions) */}
          <Popover
            align="left"
            trigger={({ toggle }) => (
              <IconButton size="md" label="More Tools & Actions" onClick={toggle}>
                <MoreHorizontal className="h-4 w-4" />
              </IconButton>
            )}
          >
            {(close) => (
              <div className="w-56 space-y-1 p-1 font-sans text-xs">
                {layout.overflowIds.length > 0 && (
                  <>
                    <div className="px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                      Tools
                    </div>
                    {!inlineSet.has("rotate") && (
                      <button
                        type="button"
                        onClick={() => {
                          setActiveTool("rotate");
                          close();
                        }}
                        className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                      >
                        <RotateCw className="h-3.5 w-3.5 text-stark-accent" />
                        <span>Rotate Tool (E)</span>
                      </button>
                    )}
                    {!inlineSet.has("scale") && (
                      <button
                        type="button"
                        onClick={() => {
                          setActiveTool("scale");
                          close();
                        }}
                        className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                      >
                        <Maximize2 className="h-3.5 w-3.5 text-stark-accent" />
                        <span>Resize Handles (R)</span>
                      </button>
                    )}
                    {!inlineSet.has("snap") && (
                      <button
                        type="button"
                        onClick={() => {
                          setSnapEnabled(!snapEnabled);
                          close();
                        }}
                        className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                      >
                        <span className="flex items-center gap-2">
                          <Magnet className="h-3.5 w-3.5 text-emerald-400" />
                          <span>Grid Snap</span>
                        </span>
                        <span className="text-[10px] text-stark-muted">
                          {snapEnabled ? "ON" : "OFF"}
                        </span>
                      </button>
                    )}
                    {!inlineSet.has("grid") && (
                      <button
                        type="button"
                        onClick={() => {
                          toggleGrid();
                          close();
                        }}
                        className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                      >
                        <span className="flex items-center gap-2">
                          <Grid3x3 className="h-3.5 w-3.5" />
                          <span>Floor Grid</span>
                        </span>
                        <span className="text-[10px] text-stark-muted">
                          {showGrid ? "ON" : "OFF"}
                        </span>
                      </button>
                    )}
                    {!inlineSet.has("view") && (
                      <button
                        type="button"
                        onClick={() => {
                          triggerCameraCommand("reset");
                          close();
                        }}
                        className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        <span>Reset Camera View</span>
                      </button>
                    )}
                    <Divider />
                  </>
                )}

                <div className="px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-stark-dim">
                  Object &amp; Canvas Actions
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setResizeAspectLock(!resizeAspectLock);
                    close();
                  }}
                  className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <span>Lock Aspect Ratio on Resize</span>
                  <span className="text-[10px] text-stark-accent">
                    {resizeAspectLock ? "ON" : "OFF"}
                  </span>
                </button>
                <button
                  type="button"
                  disabled={!selectedNode}
                  onClick={() => {
                    onDuplicateSelected();
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover disabled:opacity-40"
                >
                  <Copy className="h-3.5 w-3.5" />
                  <span>Duplicate Selected (⌘D)</span>
                </button>
                <button
                  type="button"
                  disabled={!canActOnSelection}
                  onClick={() => {
                    onToggleSelectedVisibility();
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover disabled:opacity-40"
                >
                  {selectedNode && !selectedNode.visible ? (
                    <Eye className="h-3.5 w-3.5" />
                  ) : (
                    <EyeOff className="h-3.5 w-3.5" />
                  )}
                  <span>Hide / Show Selected</span>
                </button>
                <button
                  type="button"
                  disabled={!canDeleteSelection}
                  onClick={() => {
                    onDeleteSelected();
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-fault hover:bg-stark-fault/10 disabled:opacity-40"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Delete Selected</span>
                </button>

                <Divider />

                <button
                  type="button"
                  onClick={() => {
                    setCommandPaletteOpen(true);
                    close();
                  }}
                  className="flex w-full items-center justify-between rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <span className="flex items-center gap-2">
                    <Search className="h-3.5 w-3.5" />
                    <span>Command Palette</span>
                  </span>
                  <kbd className="rounded bg-stark-surface px-1 font-mono text-[10px] text-stark-dim">
                    ⌘K
                  </kbd>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    toggleFullscreenMode();
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  {fullscreenMode ? (
                    <Minimize2 className="h-3.5 w-3.5" />
                  ) : (
                    <Maximize2 className="h-3.5 w-3.5" />
                  )}
                  <span>{fullscreenMode ? "Exit Fullscreen" : "Fullscreen Canvas"}</span>
                </button>
                <Divider />
                <button
                  type="button"
                  onClick={() => {
                    setPresentationModalOpen(true);
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <Camera className="h-3.5 w-3.5 text-stark-accent" />
                  <span>Camera Views &amp; Renders</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShareModalOpen(true);
                    close();
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <Share2 className="h-3.5 w-3.5 text-stark-accent" />
                  <span>Share &amp; Collaborators</span>
                </button>
              </div>
            )}
          </Popover>

          {/* Advanced Engineering Tools Strip (visible ONLY in Advanced Mode) */}
          {interactionMode === "advanced" && (
            <>
              <span className="mx-1 hidden h-5 w-px bg-stark-border lg:inline-block" />
              <div className="hidden items-center gap-0.5 lg:flex">
                {ADVANCED_TOOLS.map((tool) => {
                  const Icon = tool.icon;
                  const active =
                    tool.id === "clip"
                      ? activeTool === "clip" || clipPlane.enabled
                      : activeTool === tool.id;
                  return (
                    <IconButton
                      key={tool.id}
                      size="sm"
                      label={tool.label}
                      active={active}
                      onClick={() => {
                        if (tool.id === "clip") {
                          setClipPlane({ enabled: !clipPlane.enabled });
                        }
                        setActiveTool(tool.id);
                      }}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </IconButton>
                  );
                })}
              </div>
            </>
          )}
        </div>

        {/* Right: Advanced Render/Rep Selectors (in Advanced Mode) + Panel Toggles */}
        <div className="flex items-center gap-1.5">
          {interactionMode === "advanced" && (
            <div className="hidden items-center gap-1 xl:flex">
              <select
                aria-label="Viewing mode selector"
                value={viewingMode}
                onChange={(e) => setViewingMode(e.target.value as ViewportViewingMode)}
                className="rounded border border-stark-borderStrong bg-stark-panel px-1.5 py-1 font-mono text-[10px] text-stark-accent"
              >
                <option value="game">Game Mode</option>
                <option value="edit">Edit Topology</option>
                <option value="point_cloud">Point Cloud</option>
                <option value="component">Components</option>
              </select>

              <select
                aria-label="Appearance style selector"
                value={viewportAppearance}
                onChange={(e) =>
                  setViewportAppearance(e.target.value as ViewportAppearance)
                }
                className="rounded border border-stark-border bg-stark-panel px-1.5 py-1 font-mono text-[10px] text-stark-text"
              >
                <option value="high_graphics">Studio</option>
                <option value="low_graphics">Low</option>
                <option value="sketch_3d">Sketch</option>
                <option value="wireframe">Wireframe</option>
                <option value="dots">Dots</option>
                <option value="splat">Splat</option>
              </select>

              {representations.length > 0 && (
                <select
                  aria-label="Representation selector"
                  value={representationFilter}
                  onChange={(e) =>
                    setRepresentationFilter(e.target.value as RepresentationFilter)
                  }
                  className="rounded border border-stark-border bg-stark-panel px-1.5 py-1 font-mono text-[10px] text-stark-text"
                >
                  <option value="all">Rep: All ({representations.length})</option>
                  {representations.some((r) => r.kind === "point_cloud") && (
                    <option value="point_cloud">Point Cloud</option>
                  )}
                  {representations.some((r) => r.kind === "triangle_mesh") && (
                    <option value="triangle_mesh">Mesh</option>
                  )}
                  {representations.some((r) => r.kind === "spatial_graph") && (
                    <option value="spatial_graph">Graph</option>
                  )}
                  {representations.some((r) => r.kind === "gaussian_splat") && (
                    <option value="gaussian_splat">Splat</option>
                  )}
                </select>
              )}
            </div>
          )}

          <div className="flex items-center gap-1">
            <IconButton
              size="sm"
              label="Toggle Left Library Panel"
              active={leftPanelOpen && !fullscreenMode}
              onClick={toggleLeftPanel}
            >
              <PanelLeft className="h-3.5 w-3.5" />
            </IconButton>
            <IconButton
              size="sm"
              label="Toggle Right Inspector Panel"
              active={rightPanelOpen && !fullscreenMode}
              onClick={toggleRightPanel}
            >
              <PanelRight className="h-3.5 w-3.5" />
            </IconButton>
            {interactionMode === "advanced" && (
              <IconButton
                size="sm"
                label="Toggle Bottom Tray"
                active={bottomPanelOpen && !fullscreenMode}
                onClick={toggleBottomPanel}
              >
                <PanelBottom className="h-3.5 w-3.5" />
              </IconButton>
            )}
            <IconButton
              size="sm"
              label={fullscreenMode ? "Exit Fullscreen (Shift+F)" : "Fullscreen (Shift+F)"}
              active={fullscreenMode}
              onClick={toggleFullscreenMode}
            >
              {fullscreenMode ? (
                <Minimize2 className="h-3.5 w-3.5" />
              ) : (
                <Maximize2 className="h-3.5 w-3.5" />
              )}
            </IconButton>
          </div>
        </div>
      </div>
    </div>
  );
}
