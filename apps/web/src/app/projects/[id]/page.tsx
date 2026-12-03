"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Axis3d,
  Box,
  Camera,
  Compass,
  FileBarChart,
  FileUp,
  FolderOpen,
  Grid3x3,
  History,
  Image as ImageIcon,
  Layers,
  LayoutTemplate,
  Minimize2,
  Palette,
  Play,
  RotateCcw,
  Save,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";

import { AIAssistantPanel } from "@/components/ai/AIAssistantPanel";
import { AssetGallery } from "@/components/assets/AssetGallery";
import { AssetInspectorSection } from "@/components/assets/AssetInspectorSection";
import { AssetPreviewModal } from "@/components/assets/AssetPreviewModal";
import { AssetUploadPanel } from "@/components/assets/AssetUploadPanel";
import { CaptureQualityReportView } from "@/components/assets/CaptureQualityReportView";
import { CaptureSetManager } from "@/components/assets/CaptureSetManager";
import { AuthGuard } from "@/components/auth/AuthGuard";
import { ErrorBoundary } from "@/components/feedback/ErrorBoundary";
import { LoadingFrame } from "@/components/feedback/LoadingFrame";
import { CommandPalette } from "@/components/layout/CommandPalette";
import { ElementsLibraryPanel } from "@/components/library/ElementsLibraryPanel";
import { ComponentMasterEditorModal } from "@/components/library/ComponentMasterEditorModal";
import { Import3DModelModal } from "@/components/library/Import3DModelModal";
import { LibraryAssetPreviewModal } from "@/components/library/LibraryAssetPreviewModal";
import { SaveAsAssetModal } from "@/components/library/SaveAsAssetModal";
import { MaterialPreviewModal } from "@/components/materials/MaterialPreviewModal";
import { MaterialsLibraryPanel } from "@/components/materials/MaterialsLibraryPanel";
import { SaveAsTemplateModal } from "@/components/templates/SaveAsTemplateModal";
import { TemplatePreviewModal } from "@/components/templates/TemplatePreviewModal";
import { TemplatesLibraryPanel } from "@/components/templates/TemplatesLibraryPanel";
import {
  isEditableTarget,
  resolveWorkspaceShortcutAction,
  shouldHandleWorkspaceShortcut,
} from "@/components/workspace/workspace-shortcuts";
import { AttributionReportModal } from "@/components/projects/AttributionReportModal";
import { ReconstructionPanel } from "@/components/reconstruction/ReconstructionPanel";
import {
  Badge,
  Button,
  Drawer,
  useToast,
} from "@/components/ui";
import { NodeAndDisplayInspector } from "@/components/viewport/NodeAndDisplayInspector";
import { SceneHierarchyTree } from "@/components/viewport/SceneHierarchyTree";
import {
  ApiClientError,
  compareProjectVersion,
  downloadAuthenticatedFile,
  fetchLibraryAssets,
  getSceneExportGlbUrl,
  nodeToPasteSnapshot,
  type ExportModelFormat,
  type VersionComparePayload,
} from "@/lib/api";
import {
  useAssetsQuery,
  useCaptureSetsQuery,
  useCreateProjectVersionMutation,
  useDeleteSceneNodeMutation,
  useDuplicateSceneNodeMutation,
  useGeometryEditMutation,
  useGroupSceneNodesMutation,
  useImportStarkprojMutation,
  useInstantiateLibraryAssetMutation,
  useLibraryAssetsQuery,
  usePasteSceneNodesMutation,
  useProjectDetailQuery,
  useProjectVersionsQuery,
  useReconstructionsQuery,
  useRedoSceneMutation,
  useRestoreProjectVersionMutation,
  useSceneGraphQuery,
  useUndoSceneMutation,
  useUngroupSceneNodeMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import {
  useWorkspaceStore,
  type CameraPresetType,
  type WorkspaceLeftTab,
} from "@/stores/workspace-store";
import { MyAssetsPanel } from "@/components/library/MyAssetsPanel";
import { RenameProjectModal } from "@/components/projects/RenameProjectModal";
import {
  CommentsPanel,
  PresentationAndRendersModal,
  ShareAndEmbedModal,
} from "@/components/viewport/StudioCollaborationAndViews";
import { KeyboardShortcutsModal } from "@/components/workspace/KeyboardShortcutsModal";
import { StudioTopToolbar } from "@/components/workspace/StudioTopToolbar";

const StarkViewport3D = dynamic(
  () =>
    import("@/components/viewport/StarkViewport3D").then(
      (mod) => mod.StarkViewport3D
    ),
  {
    ssr: false,
    loading: () => <LoadingFrame label="INITIALIZING 3D WEBGL VIEWPORT..." />,
  }
);

const CAMERA_PRESETS: ReadonlyArray<{ id: CameraPresetType; label: string }> = [
  { id: "front", label: "Front" },
  { id: "back", label: "Back" },
  { id: "left", label: "Left" },
  { id: "right", label: "Right" },
  { id: "top", label: "Top" },
  { id: "bottom", label: "Bottom" },
];

export default function ProjectWorkspacePage() {
  const params = useParams<{ id: string }>();
  const projectId = params?.id ?? "";
  return (
    <AuthGuard>
      <ProjectWorkspaceContent projectId={projectId} />
    </AuthGuard>
  );
}

function ProjectWorkspaceContent({ projectId }: { projectId: string }) {
  const toast = useToast();

  const detailQuery = useProjectDetailQuery(projectId);
  const sceneGraphQuery = useSceneGraphQuery(projectId);
  const undoMutation = useUndoSceneMutation(projectId);
  const redoMutation = useRedoSceneMutation(projectId);
  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const duplicateNodeMutation = useDuplicateSceneNodeMutation(projectId);
  const groupNodesMutation = useGroupSceneNodesMutation(projectId);
  const ungroupNodeMutation = useUngroupSceneNodeMutation(projectId);
  const pasteNodesMutation = usePasteSceneNodesMutation(projectId);
  const deleteNodeMutation = useDeleteSceneNodeMutation(projectId);
  const geometryEditMutation = useGeometryEditMutation(projectId);
  const instantiateAssetMutation = useInstantiateLibraryAssetMutation(projectId);
  const versionsQuery = useProjectVersionsQuery(projectId);
  const createVersionMutation = useCreateProjectVersionMutation(projectId);
  const restoreVersionMutation = useRestoreProjectVersionMutation(projectId);
  const importStarkprojMutation = useImportStarkprojMutation(projectId);

  const [attributionOpen, setAttributionOpen] = useState(false);
  const [renameModalOpen, setRenameModalOpen] = useState(false);
  const [versionDiff, setVersionDiff] = useState<VersionComparePayload | null>(null);
  const [isMobileViewport, setIsMobileViewport] = useState(false);
  const workspaceRootRef = useRef<HTMLDivElement | null>(null);
  const starkprojInputRef = useRef<HTMLInputElement | null>(null);
  const autoCheckpointSeqRef = useRef<number>(0);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(max-width: 1023px)");
    const syncViewport = () => setIsMobileViewport(mq.matches);
    syncViewport();
    mq.addEventListener("change", syncViewport);
    return () => mq.removeEventListener("change", syncViewport);
  }, []);

  const quickCatalogQuery = useLibraryAssetsQuery({ page: 1, pageSize: 100 });

  const {
    interactionMode,
    leftPanelOpen,
    rightPanelOpen,
    bottomPanelOpen,
    fullscreenMode,
    aiFloatingMode,
    leftPanelWidth,
    rightPanelWidth,
    leftTab,
    rightTab,
    centerTab,
    bottomTab,
    activeTool,
    showGrid,
    showAxes,
    showBoundingBoxes,
    showCameras,
    cameraMode,
    selectedNodeId,
    selectedNodeIds,
    clipboardNodeIds,
    clipboardSnapshots,
    duplicateStepState,
    pendingPlacementAsset,
    selectedAssetId,
    activeCaptureSetId,
    assetSearch,
    assetQualityFilter,
    assetSortBy,
    assetSortOrder,
    activeReconstructionJobId,
    toggleLeftPanel,
    toggleRightPanel,
    toggleFullscreenMode,
    setFullscreenMode,
    setAiFloatingMode,
    setLeftPanelWidth,
    setRightPanelWidth,
    hydratePreferences,
    setLeftTab,
    setRightTab,
    setCenterTab,
    setBottomTab,
    setActiveTool,
    toggleGrid,
    toggleAxes,
    toggleBoundingBoxes,
    toggleCameras,
    setCameraMode,
    triggerCameraCommand,
    setSelectedAssetId,
    setSelectedNodeId,
    setSelectedNodeIds,
    selectAllNodes,
    setClipboardSnapshots,
    setDuplicateStepState,
    setPendingPlacementAsset,
    selectedPointIndices,
    selectionPointCloudNodeId,
    clearPointSelection,
    setShortcutsHelpOpen,
    snapEnabled,
    setSnapEnabled,
    commandPaletteOpen,
    setCommandPaletteOpen,
    saveStatus,
    setSaveStatus,
  } = useWorkspaceStore();

  const [sceneExportFormat, setSceneExportFormat] = useState<ExportModelFormat>("glb");

  const assetsQuery = useAssetsQuery(projectId, {
    search: assetSearch,
    captureSetId: activeCaptureSetId,
    qualityFilter: assetQualityFilter,
    sortBy: assetSortBy,
    sortOrder: assetSortOrder,
  });

  const captureSetsQuery = useCaptureSetsQuery(projectId);
  const reconstructionsQuery = useReconstructionsQuery(projectId);

  const assets = assetsQuery.data?.items ?? [];
  const qualitySummary = assetsQuery.data?.qualitySummary;
  const captureSets = captureSetsQuery.data?.items ?? [];
  const selectedAsset = assets.find((a) => a.id === selectedAssetId) ?? null;

  const sceneData = sceneGraphQuery.data;
  const sceneNodes = useMemo(() => sceneData?.nodes ?? [], [sceneData?.nodes]);
  const representations = sceneData?.representations ?? [];
  const operations = useMemo(
    () => sceneData?.operations ?? [],
    [sceneData?.operations]
  );
  const selectedNode =
    sceneNodes.find((n) => n.id === selectedNodeId) ?? null;
  const selectedNodeRep =
    selectedNode?.representationId
      ? representations.find((r) => r.id === selectedNode.representationId) ?? null
      : null;

  const jobsList = reconstructionsQuery.data?.items ?? [];
  const latestCompletedJob =
    jobsList.find(
      (j) =>
        j.job.id === activeReconstructionJobId && j.job.status === "completed"
    ) ?? jobsList.find((j) => j.job.status === "completed");

  const isSaving =
    saveStatus === "saving" ||
    undoMutation.isPending ||
    redoMutation.isPending ||
    updateNodeMutation.isPending ||
    deleteNodeMutation.isPending ||
    geometryEditMutation.isPending;

  useEffect(() => {
    hydratePreferences();
  }, [hydratePreferences]);

  useEffect(() => {
    if (!projectId) return;
    const recoveryKey = `stark_recovery_${projectId}`;
    try {
      const raw = window.localStorage.getItem(recoveryKey);
      if (raw) {
        const parsed = JSON.parse(raw) as { status?: string; timestamp?: number };
        if (parsed.status === "unsaved" || parsed.status === "saving") {
          toast.info(
            "Session recovered",
            "Loaded the latest safely persisted scene from server storage."
          );
        }
        window.localStorage.removeItem(recoveryKey);
      }
    } catch {
      // ignore storage unavailability
    }
  }, [projectId, toast]);

  useEffect(() => {
    if (!projectId) return;
    const recoveryKey = `stark_recovery_${projectId}`;
    try {
      if (isSaving || saveStatus === "unsaved") {
        window.localStorage.setItem(
          recoveryKey,
          JSON.stringify({ status: "unsaved", timestamp: Date.now() })
        );
      } else if (saveStatus === "saved") {
        window.localStorage.removeItem(recoveryKey);
      }
    } catch {
      // ignore
    }

    const handleBeforeUnload = (evt: BeforeUnloadEvent) => {
      if (saveStatus === "unsaved" || saveStatus === "saving") {
        evt.preventDefault();
        evt.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [projectId, isSaving, saveStatus]);

  useEffect(() => {
    if (!projectId || operations.length === 0) return;
    const latestSeq = operations[0]?.sequenceNumber ?? 0;
    if (
      latestSeq > 0 &&
      latestSeq - autoCheckpointSeqRef.current >= 15 &&
      !createVersionMutation.isPending
    ) {
      autoCheckpointSeqRef.current = latestSeq;
      void createVersionMutation.mutateAsync({
        label: `Auto Snapshot (#${latestSeq})`,
      });
    }
  }, [projectId, operations, createVersionMutation]);

  const handleQuickConstruct = async (slug: string, label: string) => {
    let match = (quickCatalogQuery.data?.items ?? []).find((it) => it.slug === slug);
    if (!match) {
      try {
        const searchRes = await fetchLibraryAssets({ q: slug, page: 1, pageSize: 20 });
        match =
          searchRes.items.find((it) => it.slug === slug) ?? searchRes.items[0];
      } catch {
        match = undefined;
      }
    }
    if (!match) {
      setLeftTab("elements");
      toast.info("Choose from Elements", `Open the Elements Library to insert ${label}.`);
      return;
    }
    setSaveStatus("saving");
    try {
      const res = await instantiateAssetMutation.mutateAsync({
        assetId: match.id,
        lod: "high",
      });
      setCenterTab("viewport");
      setSelectedNodeId(res.insertedNodeId);
      setSaveStatus("saved");
      toast.success(`Added ${match.name}`);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : `Failed to add ${label}`
      );
      toast.error(`Failed to add ${label}`);
    }
  };

  const hasWorkspaceData = Boolean(detailQuery.data);

  useEffect(() => {
    const rootEl = workspaceRootRef.current;
    if (!rootEl || !hasWorkspaceData) return;

    const onKeyDown = (e: KeyboardEvent) => {
      const hasOpenDialog = Array.from(
        document.querySelectorAll('[role="dialog"][aria-modal="true"], [role="menu"]')
      ).some((el) => el instanceof HTMLElement && el.getClientRects().length > 0);
      if (
        !shouldHandleWorkspaceShortcut(
          e,
          rootEl,
          document.activeElement,
          hasOpenDialog
        )
      ) {
        return;
      }

      const mod = e.metaKey || e.ctrlKey;
      const key = e.key.toLowerCase();

      if (mod && key === "j") {
        e.preventDefault();
        setRightTab("ai");
        if (!rightPanelOpen) toggleRightPanel();
        return;
      }
      if (!mod && key === "f" && e.shiftKey) {
        e.preventDefault();
        toggleFullscreenMode();
        return;
      }

      const action = resolveWorkspaceShortcutAction(e);
      if (!action) return;

      switch (action.type) {
        case "toggle_command_palette":
          e.preventDefault();
          setCommandPaletteOpen(!commandPaletteOpen);
          break;
        case "undo":
          e.preventDefault();
          if (sceneData?.canUndo && !undoMutation.isPending) {
            setSaveStatus("saving");
            void undoMutation
              .mutateAsync()
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to undo"
                )
              );
          }
          break;
        case "redo":
          e.preventDefault();
          if (sceneData?.canRedo && !redoMutation.isPending) {
            setSaveStatus("saving");
            void redoMutation
              .mutateAsync()
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to redo"
                )
              );
          }
          break;
        case "duplicate_selected": {
          e.preventDefault();
          const targets =
            selectedNodeIds.length > 0
              ? selectedNodeIds
              : selectedNode
                ? [selectedNode.id]
                : [];
          if (targets.length > 0) {
            const key = [...targets].sort().join(",");
            const step =
              duplicateStepState && duplicateStepState.sourceIdsKey === key
                ? duplicateStepState.stepIndex + 1
                : 1;
            const offset = {
              x: Number((0.6 * step).toFixed(4)),
              y: 0,
              z: Number((0.6 * step).toFixed(4)),
            };
            setDuplicateStepState({
              sourceIdsKey: key,
              stepIndex: step,
              delta: { x: 0.6, y: 0, z: 0.6 },
            });
            setSaveStatus("saving");
            void Promise.all(
              targets.map((nid) =>
                duplicateNodeMutation.mutateAsync({
                  nodeId: nid,
                  input: { offset },
                })
              )
            )
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to duplicate selection"
                )
              );
          }
          break;
        }
        case "copy_selected": {
          const targets =
            selectedNodeIds.length > 0
              ? selectedNodeIds
              : selectedNode
                ? [selectedNode.id]
                : [];
          const snaps = sceneNodes.filter((n) => targets.includes(n.id));
          if (snaps.length > 0) {
            setClipboardSnapshots(snaps);
            toast.info(`Copied ${snaps.length} object${snaps.length > 1 ? "s" : ""}`);
          }
          break;
        }
        case "cut_selected": {
          const targets =
            selectedNodeIds.length > 0
              ? selectedNodeIds
              : selectedNode
                ? [selectedNode.id]
                : [];
          const snaps = sceneNodes.filter((n) => targets.includes(n.id) && !n.locked);
          if (snaps.length > 0) {
            e.preventDefault();
            setClipboardSnapshots(snaps);
            setSaveStatus("saving");
            void Promise.all(
              snaps.map((item) => deleteNodeMutation.mutateAsync(item.id))
            )
              .then(() => {
                setSelectedNodeId(null);
                setSaveStatus("saved");
                toast.info(`Cut ${snaps.length} object${snaps.length > 1 ? "s" : ""}`);
              })
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to cut selection"
                )
              );
          }
          break;
        }
        case "paste_clipboard":
          if (clipboardSnapshots.length > 0) {
            e.preventDefault();
            setSaveStatus("saving");
            void pasteNodesMutation
              .mutateAsync({
                items: clipboardSnapshots.map(nodeToPasteSnapshot),
                offset: { x: 0.6, y: 0, z: 0.6 },
              })
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to paste selection"
                )
              );
          } else if (clipboardNodeIds.length > 0) {
            e.preventDefault();
            setSaveStatus("saving");
            void Promise.all(
              clipboardNodeIds.map((cid) => duplicateNodeMutation.mutateAsync({ nodeId: cid }))
            )
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to paste selection"
                )
              );
          }
          break;
        case "reset_transform": {
          const toReset = sceneNodes.filter(
            (n) => (selectedNodeIds.includes(n.id) || n.id === selectedNodeId) && !n.locked
          );
          if (toReset.length > 0) {
            e.preventDefault();
            setSaveStatus("saving");
            void Promise.all(
              toReset.map((item) => {
                const h =
                  item.bounds?.min && item.bounds?.max
                    ? Math.abs(item.bounds.max.y - item.bounds.min.y)
                    : 1;
                return updateNodeMutation.mutateAsync({
                  nodeId: item.id,
                  input: {
                    transform: {
                      translation: { x: 0, y: Number((h * 0.5).toFixed(4)), z: 0 },
                      rotation: { x: 0, y: 0, z: 0, w: 1 },
                      scale: { x: 1, y: 1, z: 1 },
                    },
                  },
                });
              })
            )
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Reset transform failed"
                )
              );
          }
          break;
        }
        case "toggle_help":
          e.preventDefault();
          setShortcutsHelpOpen(true);
          break;
        case "set_tool":
          e.preventDefault();
          setActiveTool(action.tool);
          break;
        case "toggle_snap":
          e.preventDefault();
          setSnapEnabled(!snapEnabled);
          break;
        case "focus_selected":
          e.preventDefault();
          if (selectedNode) triggerCameraCommand("focus");
          break;
        case "group_selected": {
          const targets = sceneNodes.filter(
            (n) => (selectedNodeIds.includes(n.id) || n.id === selectedNodeId) && !n.locked
          );
          if (targets.length >= 2 && !groupNodesMutation.isPending) {
            e.preventDefault();
            setSaveStatus("saving");
            void groupNodesMutation
              .mutateAsync({
                nodeIds: targets.map((t) => t.id),
                name: `Group (${targets.length})`,
              })
              .then(() => setSaveStatus("saved"))
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to group selection"
                )
              );
          }
          break;
        }
        case "ungroup_selected": {
          const targetGroup =
            selectedNode?.nodeType === "group" && !selectedNode.locked
              ? selectedNode
              : sceneNodes.find(
                  (n) =>
                    selectedNodeIds.includes(n.id) && n.nodeType === "group" && !n.locked
                ) ?? null;
          if (targetGroup && !ungroupNodeMutation.isPending) {
            e.preventDefault();
            setSaveStatus("saving");
            void ungroupNodeMutation
              .mutateAsync(targetGroup.id)
              .then(() => {
                setSelectedNodeId(null);
                setSaveStatus("saved");
              })
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to ungroup selection"
                )
              );
          }
          break;
        }
        case "select_all": {
          const selectableIds = sceneNodes
            .filter((n) => n.visible && n.nodeType !== "camera")
            .map((n) => n.id);
          if (selectableIds.length > 0) {
            e.preventDefault();
            selectAllNodes(selectableIds);
          }
          break;
        }
        case "escape":
          if (fullscreenMode) {
            setFullscreenMode(false);
          } else if (pendingPlacementAsset) {
            setPendingPlacementAsset(null);
          } else if (activeTool !== "select") {
            setActiveTool("select");
          } else if (selectedNodeId || selectedNodeIds.length > 0) {
            setSelectedNodeIds([]);
          }
          break;
        case "delete_selected": {
          const toDelete = sceneNodes.filter(
            (n) =>
              (selectedNodeIds.includes(n.id) || n.id === selectedNodeId) &&
              !n.locked
          );
          if (toDelete.length > 0) {
            e.preventDefault();
            setSaveStatus("saving");
            void Promise.all(
              toDelete.map((item) => deleteNodeMutation.mutateAsync(item.id))
            )
              .then(() => {
                setSelectedNodeId(null);
                setSaveStatus("saved");
              })
              .catch((err) =>
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Failed to delete selection"
                )
              );
          }
          break;
        }
        default:
          break;
      }
    };
    rootEl.addEventListener("keydown", onKeyDown);
    return () => rootEl.removeEventListener("keydown", onKeyDown);
  }, [
    activeTool,
    clipboardNodeIds,
    clipboardSnapshots,
    commandPaletteOpen,
    deleteNodeMutation,
    duplicateNodeMutation,
    duplicateStepState,
    fullscreenMode,
    groupNodesMutation,
    hasWorkspaceData,
    pasteNodesMutation,
    pendingPlacementAsset,
    redoMutation,
    rightPanelOpen,
    sceneData?.canRedo,
    sceneData?.canUndo,
    sceneNodes,
    selectAllNodes,
    selectedNode,
    selectedNodeId,
    selectedNodeIds,
    setActiveTool,
    setClipboardSnapshots,
    setCommandPaletteOpen,
    setDuplicateStepState,
    setFullscreenMode,
    setPendingPlacementAsset,
    setRightTab,
    setSaveStatus,
    setSelectedNodeId,
    setSelectedNodeIds,
    setShortcutsHelpOpen,
    setSnapEnabled,
    snapEnabled,
    toast,
    toggleFullscreenMode,
    toggleRightPanel,
    triggerCameraCommand,
    undoMutation,
    ungroupNodeMutation,
    updateNodeMutation,
  ]);

  const handleToolbarDelete = async () => {
    setSaveStatus("saving");
    try {
      if (selectionPointCloudNodeId && selectedPointIndices.length > 0) {
        await geometryEditMutation.mutateAsync({
          operation: "delete_points",
          nodeId: selectionPointCloudNodeId,
          indices: selectedPointIndices,
        });
        clearPointSelection();
      } else if (selectedNode && !selectedNode.locked) {
        await deleteNodeMutation.mutateAsync(selectedNode.id);
        setSelectedNodeId(null);
      }
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Delete failed"
      );
    }
  };

  const handleToolbarHideShow = async () => {
    setSaveStatus("saving");
    try {
      if (selectionPointCloudNodeId && selectedPointIndices.length > 0) {
        await geometryEditMutation.mutateAsync({
          operation: "hide_points",
          nodeId: selectionPointCloudNodeId,
          indices: selectedPointIndices,
        });
        clearPointSelection();
      } else if (selectedNode) {
        await updateNodeMutation.mutateAsync({
          nodeId: selectedNode.id,
          input: { visible: !selectedNode.visible },
        });
      }
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Visibility update failed"
      );
    }
  };

  return (
    <ErrorBoundary fallbackTitle="WORKSPACE RENDERING FAULT">
        {detailQuery.isLoading ? (
          <div className="flex h-screen w-screen items-center justify-center bg-stark-canvas p-6">
            <div className="w-full max-w-md">
              <LoadingFrame label="LOADING PROJECT WORKSPACE..." />
            </div>
          </div>
        ) : detailQuery.isError || !detailQuery.data ? (
          <div className="flex h-screen w-screen flex-col items-center justify-center bg-stark-canvas p-6">
            <div className="w-full max-w-md border border-stark-borderStrong bg-stark-panel p-5">
              <div className="font-mono text-xs font-semibold uppercase tracking-widest text-stark-fault">
                {detailQuery.error instanceof ApiClientError &&
                  detailQuery.error.status === 404
                  ? "PROJECT NOT FOUND OR ACCESS DENIED"
                  : "UNABLE TO LOAD WORKSPACE"}
              </div>
              <p className="mt-2 text-xs text-stark-muted">
                {detailQuery.error instanceof Error
                  ? detailQuery.error.message
                  : "The requested workspace could not be loaded."}
              </p>
              <div className="mt-4 flex justify-end">
                <Link href="/projects">
                  <Button variant="primary" size="sm">
                    <ArrowLeft className="h-3.5 w-3.5" />
                    <span>BACK TO DASHBOARD</span>
                  </Button>
                </Link>
              </div>
            </div>
          </div>
        ) : (
          (() => {
            const { project, activeScene, sceneCount } = detailQuery.data;
            const totalProjectAssets = qualitySummary?.totalAssets ?? assets.length;

            return (
              <div
                ref={workspaceRootRef}
                tabIndex={0}
                data-workspace-root="true"
                onPointerDown={(e) => {
                  if (
                    !isEditableTarget(e.target) &&
                    !(e.target as HTMLElement | null)?.closest("button, a, select, input, textarea")
                  ) {
                    workspaceRootRef.current?.focus({ preventScroll: true });
                  }
                }}
                className="workspace-root flex h-screen w-screen flex-col overflow-hidden bg-stark-canvas text-stark-text outline-none"
              >
                {/* Hidden .starkproj import file picker */}
                <input
                  ref={starkprojInputRef}
                  type="file"
                  accept=".starkproj,.zip"
                  className="hidden"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setSaveStatus("saving");
                    try {
                      await importStarkprojMutation.mutateAsync(file);
                      setSaveStatus("saved");
                      toast.success(
                        ".starkproj package imported",
                        `Loaded scene elements from "${file.name}".`
                      );
                    } catch (err) {
                      const msg =
                        err instanceof Error ? err.message : "Failed to import .starkproj";
                      setSaveStatus("save_failed", msg);
                      toast.error("Package import failed", msg);
                    }
                  }}
                />

                {/* 1. Calm Studio Header + Icon-Only Editing Toolbar */}
                <StudioTopToolbar
                  project={project}
                  sceneNodes={sceneNodes}
                  representations={representations}
                  selectedNode={selectedNode}
                  hasPointSelection={Boolean(
                    selectionPointCloudNodeId && selectedPointIndices.length > 0
                  )}
                  canUndo={Boolean(sceneData?.canUndo)}
                  canRedo={Boolean(sceneData?.canRedo)}
                  isUndoPending={undoMutation.isPending}
                  isRedoPending={redoMutation.isPending}
                  isSaving={isSaving}
                  isVersionPending={createVersionMutation.isPending}
                  hasScanArtifactJob={
                    latestCompletedJob ? { jobId: latestCompletedJob.job.id } : null
                  }
                  sceneExportFormat={sceneExportFormat}
                  starkprojInputRef={starkprojInputRef}
                  onSelectExportFormat={setSceneExportFormat}
                  onUndo={() => void undoMutation.mutateAsync()}
                  onRedo={() => void redoMutation.mutateAsync()}
                  onQuickConstruct={(slug, label) =>
                    void handleQuickConstruct(slug, label)
                  }
                  onSaveCheckpoint={async () => {
                    setSaveStatus("saving");
                    try {
                      await createVersionMutation.mutateAsync({
                        label: `Checkpoint (${sceneNodes.length} nodes)`,
                      });
                      setSaveStatus("saved");
                      toast.success(
                        "Version checkpoint saved",
                        `${sceneNodes.length} scene nodes captured`
                      );
                    } catch (err) {
                      const msg =
                        err instanceof Error ? err.message : "Checkpoint save failed";
                      setSaveStatus("save_failed", msg);
                      toast.error("Failed to save checkpoint", msg);
                    }
                  }}
                  onDuplicateSelected={async () => {
                    if (!selectedNode) return;
                    setSaveStatus("saving");
                    try {
                      await duplicateNodeMutation.mutateAsync({ nodeId: selectedNode.id });
                      setSaveStatus("saved");
                    } catch (err) {
                      setSaveStatus(
                        "save_failed",
                        err instanceof Error ? err.message : "Failed to duplicate selection"
                      );
                      toast.error("Duplicate failed");
                    }
                  }}
                  onToggleSelectedVisibility={() => void handleToolbarHideShow()}
                  onDeleteSelected={() => void handleToolbarDelete()}
                  onOpenAttribution={() => setAttributionOpen(true)}
                  onOpenRenameProject={() => setRenameModalOpen(true)}
                />


                {/* Main Split Workspace */}
                <div className="flex min-h-0 flex-1 flex-col">
                  <div className="flex min-h-0 flex-1">
                    {/* 2. Left Canva-Style Library Panel (Elements Default) */}
                    {!fullscreenMode && leftPanelOpen && (
                      <aside
                        style={{ width: `${leftPanelWidth}px` }}
                        className="relative hidden shrink-0 border-r border-stark-border bg-stark-surface lg:flex"
                      >
                        {/* Slim Left Icon Navigation Rail */}
                        <nav
                          aria-label="Library sections"
                          className="flex w-[60px] shrink-0 flex-col gap-1 border-r border-stark-border bg-stark-panel/70 p-1.5 font-sans text-[10px] font-medium"
                        >
                          {(
                            [
                              { id: "elements", label: "Elements", Icon: Layers },
                              { id: "scene", label: "Scene", Icon: Box },
                              { id: "templates", label: "Templates", Icon: LayoutTemplate },
                              { id: "materials", label: "Materials", Icon: Palette },
                              { id: "uploads", label: "Uploads", Icon: FileUp },
                              { id: "my_assets", label: "My Assets", Icon: FolderOpen },
                            ] as ReadonlyArray<{
                              id: WorkspaceLeftTab;
                              label: string;
                              Icon: typeof Layers;
                            }>
                          ).map(({ id, label, Icon }) => {
                            const active = leftTab === id;
                            return (
                              <button
                                key={id}
                                type="button"
                                onClick={() => setLeftTab(id)}
                                className={`flex flex-col items-center justify-center gap-1 rounded-starkSm px-1 py-2 transition-colors ${
                                  active
                                    ? "bg-stark-accentMuted/45 text-stark-accent shadow-sm"
                                    : "text-stark-muted hover:bg-stark-hover hover:text-stark-text"
                                }`}
                              >
                                <Icon className="h-4 w-4 shrink-0" />
                                <span className="w-full truncate text-center leading-tight">
                                  {label}
                                </span>
                              </button>
                            );
                          })}
                        </nav>

                        <div className="min-w-0 flex-1 overflow-y-auto p-2.5 font-sans text-xs">
                          {leftTab === "scene" ? (
                            <SceneHierarchyTree
                              projectId={project.id}
                              sceneName={activeScene?.name ?? "Primary Scene"}
                              nodes={sceneNodes}
                            />
                          ) : leftTab === "elements" ? (
                            <ElementsLibraryPanel projectId={project.id} />
                          ) : leftTab === "templates" ? (
                            <TemplatesLibraryPanel projectId={project.id} />
                          ) : leftTab === "materials" ? (
                            <MaterialsLibraryPanel projectId={project.id} />
                          ) : leftTab === "my_assets" ? (
                            <MyAssetsPanel projectId={project.id} />
                          ) : (
                            <div className="space-y-3">
                              <div className="flex items-center justify-between border-b border-stark-border pb-2">
                                <span className="text-xs font-semibold text-stark-text">
                                  Uploads ({totalProjectAssets})
                                </span>
                                <div className="flex items-center gap-1">
                                  <button
                                    type="button"
                                    onClick={() => setCenterTab("gallery")}
                                    className="rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-[10px] text-stark-muted hover:text-stark-text"
                                  >
                                    Gallery
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setCenterTab("reconstruction")}
                                    className="rounded border border-stark-accent/40 bg-stark-accentMuted/30 px-1.5 py-0.5 text-[10px] font-medium text-stark-accent hover:bg-stark-accentMuted/50"
                                  >
                                    Reconstruct
                                  </button>
                                </div>
                              </div>
                              <AssetUploadPanel projectId={project.id} />
                              <CaptureSetManager
                                projectId={project.id}
                                captureSets={captureSets}
                              />
                            </div>
                          )}
                        </div>

                        {/* Drag Resizer Handle */}
                        <div
                          role="separator"
                          aria-orientation="vertical"
                          aria-label="Resize left panel"
                          onMouseDown={(downEvt) => {
                            downEvt.preventDefault();
                            const startX = downEvt.clientX;
                            const startW = leftPanelWidth;
                            const onMove = (moveEvt: MouseEvent) => {
                              setLeftPanelWidth(startW + (moveEvt.clientX - startX));
                            };
                            const onUp = () => {
                              window.removeEventListener("mousemove", onMove);
                              window.removeEventListener("mouseup", onUp);
                            };
                            window.addEventListener("mousemove", onMove);
                            window.addEventListener("mouseup", onUp);
                          }}
                          title="Drag to resize left panel"
                          className="absolute right-0 top-0 z-20 h-full w-1 cursor-col-resize bg-transparent transition-colors hover:bg-stark-accent/60"
                        />
                      </aside>
                    )}

                    {/* 3. Center 3D Viewport (Calm canvas-first in Simple Mode; full tabs in Advanced Mode) */}
                    <section className="flex min-w-0 flex-1 flex-col">
                      {(interactionMode === "advanced" || centerTab !== "viewport") && (
                      <div className="flex min-h-9 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-stark-border bg-stark-surface px-3 font-sans text-xs font-medium">
                        {interactionMode === "simple" ? (
                          <button
                            type="button"
                            onClick={() => setCenterTab("viewport")}
                            className="flex items-center gap-1.5 py-1.5 text-xs font-medium text-stark-accent hover:underline"
                          >
                            <ArrowLeft className="h-3.5 w-3.5" />
                            <span>Back to 3D Canvas</span>
                          </button>
                        ) : (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => setCenterTab("viewport")}
                              className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 transition-colors ${centerTab === "viewport"
                                ? "border-stark-accent text-stark-accent"
                                : "border-transparent text-stark-muted hover:text-stark-text"
                                }`}
                            >
                              <Box className="h-3.5 w-3.5" />
                              <span>3D Viewport</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setCenterTab("gallery")}
                              className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 transition-colors ${centerTab === "gallery"
                                ? "border-stark-accent text-stark-accent"
                                : "border-transparent text-stark-muted hover:text-stark-text"
                                }`}
                            >
                              <ImageIcon className="h-3.5 w-3.5" />
                              <span>Assets ({totalProjectAssets})</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setCenterTab("quality")}
                              className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 transition-colors ${centerTab === "quality"
                                ? "border-stark-accent text-stark-accent"
                                : "border-transparent text-stark-muted hover:text-stark-text"
                                }`}
                            >
                              <FileBarChart className="h-3.5 w-3.5" />
                              <span>Quality</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setCenterTab("reconstruction")}
                              className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 transition-colors ${centerTab === "reconstruction"
                                ? "border-stark-accent text-stark-accent"
                                : "border-transparent text-stark-muted hover:text-stark-text"
                                }`}
                            >
                              <Play className="h-3.5 w-3.5" />
                              <span>Reconstruct 3D ({jobsList.length})</span>
                            </button>
                          </div>
                        )}

                        {/* Viewport Camera & Overlay Controls (Advanced Mode) */}
                        {interactionMode === "advanced" && centerTab === "viewport" && (
                          <div className="flex flex-wrap items-center gap-1 py-1 text-[10px]">
                            <button
                              type="button"
                              onClick={() =>
                                setCameraMode(
                                  cameraMode === "perspective"
                                    ? "orthographic"
                                    : "perspective"
                                )
                              }
                              className="border border-stark-borderStrong bg-stark-panel px-2 py-0.5 uppercase text-stark-accent hover:border-stark-accent"
                            >
                              {cameraMode === "perspective" ? "Persp" : "Ortho"}
                            </button>

                            {CAMERA_PRESETS.map((preset) => (
                              <button
                                key={preset.id}
                                type="button"
                                onClick={() => triggerCameraCommand(preset.id)}
                                className="border border-stark-border bg-stark-panel px-1.5 py-0.5 uppercase text-stark-muted hover:border-stark-borderStrong hover:text-stark-text"
                              >
                                {preset.label}
                              </button>
                            ))}

                            <button
                              type="button"
                              title="Focus Selection"
                              onClick={() => triggerCameraCommand("focus")}
                              className="border border-stark-border bg-stark-panel px-1.5 py-0.5 uppercase text-stark-muted hover:text-stark-accent"
                            >
                              Focus
                            </button>
                            <button
                              type="button"
                              title="Reset Camera"
                              onClick={() => triggerCameraCommand("reset")}
                              className="border border-stark-border bg-stark-panel p-1 text-stark-muted hover:text-stark-text"
                            >
                              <RotateCcw className="h-3 w-3" />
                            </button>

                            <span className="mx-0.5 h-3.5 w-px bg-stark-border" />

                            <button
                              type="button"
                              title="Toggle Grid"
                              onClick={toggleGrid}
                              className={`border p-1 ${showGrid
                                ? "border-stark-accent/40 bg-stark-accentMuted/30 text-stark-accent"
                                : "border-stark-border bg-stark-panel text-stark-dim"
                                }`}
                            >
                              <Grid3x3 className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              title="Toggle Axes"
                              onClick={toggleAxes}
                              className={`border p-1 ${showAxes
                                ? "border-stark-accent/40 bg-stark-accentMuted/30 text-stark-accent"
                                : "border-stark-border bg-stark-panel text-stark-dim"
                                }`}
                            >
                              <Axis3d className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              title="Toggle Bounding Boxes"
                              onClick={toggleBoundingBoxes}
                              className={`border p-1 ${showBoundingBoxes
                                ? "border-stark-accent/40 bg-stark-accentMuted/30 text-stark-accent"
                                : "border-stark-border bg-stark-panel text-stark-dim"
                                }`}
                            >
                              <Box className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              title="Toggle Camera Frustums"
                              onClick={toggleCameras}
                              className={`border p-1 ${showCameras
                                ? "border-stark-accent/40 bg-stark-accentMuted/30 text-stark-accent"
                                : "border-stark-border bg-stark-panel text-stark-dim"
                                }`}
                            >
                              <Camera className="h-3 w-3" />
                            </button>
                          </div>
                        )}
                      </div>
                      )}

                      <div className="relative min-h-0 flex-1">
                        {fullscreenMode && (
                          <button
                            type="button"
                            onClick={() => setFullscreenMode(false)}
                            className="absolute right-3 top-3 z-30 flex items-center gap-1.5 rounded-starkSm border border-stark-borderStrong bg-stark-panel/90 px-2.5 py-1 font-sans text-xs font-medium text-stark-text shadow-lg backdrop-blur-sm transition-colors hover:border-stark-accent hover:text-stark-accent"
                          >
                            <Minimize2 className="h-3.5 w-3.5" />
                            <span>Exit Fullscreen (Shift+F)</span>
                          </button>
                        )}

                        {centerTab === "viewport" ? (
                          <StarkViewport3D
                            projectId={project.id}
                            projectName={project.name}
                            sceneName={activeScene?.name ?? "Primary Scene"}
                            unitSystem={project.unitSystem}
                            scaleStatus={latestCompletedJob?.latestRun?.scaleMetadata?.status ?? latestCompletedJob?.latestRun?.qualityReport?.scaleStatus ?? "arbitrary"}
                            nodes={sceneNodes}
                            representations={representations}
                            assetCount={totalProjectAssets}
                            onOpenElements={() => {
                              setFullscreenMode(false);
                              setLeftTab("elements");
                              if (!leftPanelOpen) toggleLeftPanel();
                            }}
                            onQuickAddShape={() =>
                              void handleQuickConstruct("shape.cube", "Box / Cube")
                            }
                            onQuickAddWall={() =>
                              void handleQuickConstruct("arch.wall", "Exterior Wall")
                            }
                            onOpenTemplates={() => {
                              setFullscreenMode(false);
                              setLeftTab("templates");
                              if (!leftPanelOpen) toggleLeftPanel();
                            }}
                            onOpenAI={() => {
                              setFullscreenMode(false);
                              setRightTab("ai");
                              if (!rightPanelOpen) toggleRightPanel();
                            }}
                            onOpenAssets={() => {
                              setFullscreenMode(false);
                              setLeftTab("uploads");
                              setCenterTab("gallery");
                            }}
                            onOpenReconstruct={() => {
                              setFullscreenMode(false);
                              setCenterTab("reconstruction");
                            }}
                          />
                        ) : centerTab === "gallery" ? (
                          <AssetGallery
                            projectId={project.id}
                            assets={assets}
                            captureSets={captureSets}
                            isLoading={assetsQuery.isLoading}
                          />
                        ) : centerTab === "quality" ? (
                          <CaptureQualityReportView
                            summary={qualitySummary}
                            assets={assets}
                            captureSets={captureSets}
                          />
                        ) : (
                          <ReconstructionPanel
                            projectId={project.id}
                            captureSets={captureSets}
                            totalProjectAssets={totalProjectAssets}
                          />
                        )}

                        {/* Floating AI Design Assistant Overlay */}
                        {aiFloatingMode && rightPanelOpen && rightTab === "ai" && !fullscreenMode && (
                          <div className="fixed bottom-4 right-4 z-40 flex h-[500px] max-h-[calc(100vh-5rem)] w-[370px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-starkLg border border-stark-borderStrong bg-stark-surface/95 shadow-2xl backdrop-blur-md">
                            <header className="flex items-center justify-between border-b border-stark-border bg-stark-panel px-3 py-2">
                              <div className="flex items-center gap-2 font-sans text-xs font-semibold text-stark-text">
                                <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
                                <span>AI Design Assistant</span>
                              </div>
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => setAiFloatingMode(false)}
                                  title="Dock to Right Panel"
                                  className="rounded-starkSm px-2 py-0.5 font-sans text-[11px] text-stark-muted transition-colors hover:bg-stark-hover hover:text-stark-text"
                                >
                                  Dock
                                </button>
                                <button
                                  type="button"
                                  onClick={() => toggleRightPanel()}
                                  title="Close AI Assistant"
                                  className="rounded-starkSm p-1 text-stark-muted transition-colors hover:bg-stark-hover hover:text-stark-text"
                                >
                                  <X className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            </header>
                            <div className="min-h-0 flex-1 overflow-y-auto p-3 font-sans text-xs">
                              <AIAssistantPanel
                                projectId={project.id}
                                project={project}
                                nodes={sceneNodes}
                                selectedNode={selectedNode}
                              />
                            </div>
                          </div>
                        )}
                      </div>
                    </section>

                    {/* 4. Right Inspector & AI Assistant Panel (Resizable Desktop) */}
                    {!fullscreenMode &&
                      rightPanelOpen &&
                      !(aiFloatingMode && rightTab === "ai") && (
                        <aside
                          style={{ width: `${rightPanelWidth}px` }}
                          className="relative hidden shrink-0 flex-col border-l border-stark-border bg-stark-surface lg:flex"
                        >
                          {/* Drag Resizer Handle */}
                          <div
                            role="separator"
                            aria-orientation="vertical"
                            aria-label="Resize right panel"
                            onMouseDown={(downEvt) => {
                              downEvt.preventDefault();
                              const startX = downEvt.clientX;
                              const startW = rightPanelWidth;
                              const onMove = (moveEvt: MouseEvent) => {
                                setRightPanelWidth(startW + (startX - moveEvt.clientX));
                              };
                              const onUp = () => {
                                window.removeEventListener("mousemove", onMove);
                                window.removeEventListener("mouseup", onUp);
                              };
                              window.addEventListener("mousemove", onMove);
                              window.addEventListener("mouseup", onUp);
                            }}
                            title="Drag to resize right panel"
                            className="absolute left-0 top-0 z-20 h-full w-1 cursor-col-resize bg-transparent transition-colors hover:bg-stark-accent/60"
                          />

                          <header className="flex items-center justify-between border-b border-stark-border px-2 font-sans text-xs font-medium text-stark-text">
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setRightTab("inspector")}
                                className={`flex items-center gap-1.5 border-b-2 px-2.5 py-2 transition-colors ${rightTab === "inspector"
                                  ? "border-stark-accent text-stark-accent"
                                  : "border-transparent text-stark-muted hover:text-stark-text"
                                  }`}
                              >
                                <Compass className="h-3.5 w-3.5" />
                                <span>Inspector</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => setRightTab("ai")}
                                className={`flex items-center gap-1.5 border-b-2 px-2.5 py-2 transition-colors ${rightTab === "ai"
                                  ? "border-stark-accent text-stark-accent"
                                  : "border-transparent text-stark-muted hover:text-stark-text"
                                  }`}
                              >
                                <Sparkles className="h-3.5 w-3.5" />
                                <span>AI Assistant</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => setRightTab("comments")}
                                className={`flex items-center gap-1.5 border-b-2 px-2 py-2 transition-colors ${rightTab === "comments"
                                  ? "border-stark-accent text-stark-accent"
                                  : "border-transparent text-stark-muted hover:text-stark-text"
                                  }`}
                              >
                                <span>Comments</span>
                              </button>
                            </div>
                            <div className="flex items-center gap-1">
                              {rightTab === "ai" && (
                                <button
                                  type="button"
                                  onClick={() => setAiFloatingMode(true)}
                                  title="Pop out floating AI window"
                                  className="rounded-starkSm px-1.5 py-0.5 text-[11px] text-stark-muted transition-colors hover:bg-stark-hover hover:text-stark-accent"
                                >
                                  Float
                                </button>
                              )}
                              {selectedAsset && rightTab === "inspector" && (
                                <button
                                  type="button"
                                  onClick={() => setSelectedAssetId(null)}
                                  className="rounded-starkSm px-1.5 py-0.5 text-[11px] font-medium text-stark-accent hover:bg-stark-accentMuted/25"
                                >
                                  Scene
                                </button>
                              )}
                            </div>
                          </header>

                          <div className="min-h-0 flex-1 overflow-y-auto p-3 font-sans text-xs">
                            {rightTab === "ai" ? (
                              <AIAssistantPanel
                                projectId={project.id}
                                project={project}
                                nodes={sceneNodes}
                                selectedNode={selectedNode}
                              />
                            ) : rightTab === "comments" ? (
                              <CommentsPanel
                                projectId={project.id}
                                nodes={sceneNodes}
                              />
                            ) : selectedAsset ? (
                              <AssetInspectorSection
                                projectId={project.id}
                                asset={selectedAsset}
                                captureSets={captureSets}
                              />
                            ) : (
                              <NodeAndDisplayInspector
                                projectId={project.id}
                                project={project}
                                sceneName={activeScene?.name ?? "Primary Scene"}
                                sceneCount={sceneCount}
                                nodes={sceneNodes}
                                selectedNode={selectedNode}
                                representation={selectedNodeRep}
                                totalAssets={totalProjectAssets}
                                scaleStatus={latestCompletedJob?.latestRun?.scaleMetadata?.status ?? latestCompletedJob?.latestRun?.qualityReport?.scaleStatus ?? "arbitrary"}
                              />
                            )}
                          </div>
                        </aside>
                      )}
                  </div>

                  {/* 5. Bottom Processing / History / Selection Panel (Advanced Mode) */}
                  {!fullscreenMode && bottomPanelOpen && interactionMode === "advanced" && (
                    <section className="flex h-32 shrink-0 flex-col border-t border-stark-border bg-stark-surface">
                      <header className="flex items-center justify-between border-b border-stark-border px-3">
                        <div className="flex items-center gap-1 font-mono text-[11px]">
                          <button
                            type="button"
                            onClick={() => setBottomTab("processing")}
                            className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 uppercase tracking-wider transition-colors ${bottomTab === "processing"
                              ? "border-stark-accent text-stark-accent"
                              : "border-transparent text-stark-muted hover:text-stark-text"
                              }`}
                          >
                            <Terminal className="h-3 w-3" />
                            <span>Processing ({jobsList.length})</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setBottomTab("history")}
                            className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 uppercase tracking-wider transition-colors ${bottomTab === "history"
                              ? "border-stark-accent text-stark-accent"
                              : "border-transparent text-stark-muted hover:text-stark-text"
                              }`}
                          >
                            <History className="h-3 w-3" />
                            <span>History ({operations.length})</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setBottomTab("selection")}
                            className={`flex items-center gap-1.5 border-b-2 px-3 py-1.5 uppercase tracking-wider transition-colors ${bottomTab === "selection"
                              ? "border-stark-accent text-stark-accent"
                              : "border-transparent text-stark-muted hover:text-stark-text"
                              }`}
                          >
                            <Box className="h-3 w-3" />
                            <span>Selection</span>
                          </button>
                        </div>

                        <span className="font-mono text-[10px] text-stark-dim">
                          TOOL: {activeTool.toUpperCase()} · NODES:{" "}
                          {sceneNodes.length}
                        </span>
                      </header>

                      <div className="flex-1 overflow-y-auto px-3 py-2 font-mono text-[11px]">
                        {bottomTab === "processing" ? (
                          jobsList.length === 0 ? (
                            <div className="text-stark-dim">
                              No reconstruction jobs queued for this project.
                            </div>
                          ) : (
                            <div className="space-y-1">
                              {jobsList.slice(0, 5).map((item) => (
                                <div
                                  key={item.job.id}
                                  className="flex items-center justify-between border border-stark-border bg-stark-panel px-2.5 py-1"
                                >
                                  <span className="text-stark-text">
                                    Job {item.job.id.slice(0, 8)} · {item.job.profile} ·{" "}
                                    {item.job.stageMessage ?? item.job.status}
                                  </span>
                                  <Badge
                                    tone={
                                      item.job.status === "completed"
                                        ? "ok"
                                        : item.job.status === "failed"
                                          ? "fault"
                                          : "accent"
                                    }
                                  >
                                    {item.job.status}
                                  </Badge>
                                </div>
                              ))}
                            </div>
                          )
                        ) : bottomTab === "history" ? (
                          <div className="space-y-2">
                            {/* Version Checkpoints + One-click Restore */}
                            <div className="flex flex-wrap items-center gap-1.5 border-b border-stark-border pb-1.5">
                              <span className="text-[10px] uppercase text-stark-dim">
                                Checkpoints ({versionsQuery.data?.total ?? 0}):
                              </span>
                              <button
                                type="button"
                                disabled={createVersionMutation.isPending}
                                onClick={() =>
                                  void createVersionMutation.mutateAsync({
                                    label: `Manual Save (${sceneNodes.length} nodes)`,
                                  })
                                }
                                className="flex items-center gap-1 border border-stark-accent bg-stark-accentMuted px-1.5 py-0.5 text-[10px] text-stark-accent hover:bg-stark-accent/20"
                              >
                                <Save className="h-2.5 w-2.5" />
                                Save Checkpoint
                              </button>
                              {(versionsQuery.data?.items ?? []).slice(0, 6).map((ver) => (
                                <div
                                  key={ver.id}
                                  className={`flex items-center gap-1.5 border px-1.5 py-0.5 text-[10px] ${ver.isActive
                                    ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-300"
                                    : "border-stark-border bg-stark-panel text-stark-muted"
                                    }`}
                                >
                                  <span>
                                    v{ver.versionNumber}: {ver.label ?? "Save"} ({ver.nodeCount})
                                  </span>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void compareProjectVersion(project.id, ver.id).then(
                                        (res) => setVersionDiff(res)
                                      )
                                    }
                                    className="border border-stark-border px-1 py-0 text-[9px] text-stark-muted hover:text-stark-text"
                                  >
                                    Compare
                                  </button>
                                  <button
                                    type="button"
                                    disabled={restoreVersionMutation.isPending}
                                    onClick={() =>
                                      void restoreVersionMutation.mutateAsync(ver.id)
                                    }
                                    className="border border-stark-borderStrong px-1 py-0 text-[9px] text-stark-accent hover:border-stark-accent"
                                  >
                                    Restore
                                  </button>
                                </div>
                              ))}
                              {versionDiff && (
                                <span className="ml-auto rounded bg-stark-panel px-2 py-0.5 text-[10px] text-stark-text">
                                  vs v{versionDiff.versionNumber}: +{versionDiff.addedCount} added · -{versionDiff.removedCount} removed · ~{versionDiff.modifiedCount} modified
                                </span>
                              )}
                            </div>

                            {operations.length === 0 ? (
                              <div className="text-stark-dim">
                                No edit operations recorded in this scene yet.
                              </div>
                            ) : (
                              <div className="space-y-1">
                                {operations.slice(0, 10).map((op) => (
                                  <div
                                    key={op.id}
                                    className="flex items-center justify-between border border-stark-border bg-stark-panel px-2.5 py-1"
                                  >
                                    <span className="text-stark-text">
                                      #{op.sequenceNumber} {op.operationType} ·{" "}
                                      {JSON.stringify(op.payload)}
                                    </span>
                                    <Badge
                                      tone={
                                        op.status === "applied" ? "ok" : "neutral"
                                      }
                                    >
                                      {op.status}
                                    </Badge>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        ) : selectedNode ? (
                          <div className="text-stark-muted">
                            Selected Node:{" "}
                            <span className="text-stark-text">
                              {selectedNode.name}
                            </span>{" "}
                            ({selectedNode.nodeType}) · Visible:{" "}
                            {String(selectedNode.visible)} · Locked:{" "}
                            {String(selectedNode.locked)}
                            {selectedPointIndices.length > 0 &&
                              selectionPointCloudNodeId === selectedNode.id && (
                                <span className="ml-2 text-stark-warn">
                                  · {selectedPointIndices.length} points selected
                                </span>
                              )}
                          </div>
                        ) : selectedAsset ? (
                          <div className="text-stark-muted">
                            Selected Asset:{" "}
                            <span className="text-stark-text">
                              {selectedAsset.originalFilename}
                            </span>{" "}
                            ({selectedAsset.width}×{selectedAsset.height})
                          </div>
                        ) : (
                          <div className="text-stark-dim">
                            No scene node or source asset selected.
                          </div>
                        )}
                      </div>
                    </section>
                  )}
                </div>

                {/* Mobile & Tablet Responsive Drawers (<1024px) */}
                {isMobileViewport && (
                  <div className="lg:hidden">
                    <Drawer
                      open={!fullscreenMode && leftPanelOpen}
                      onClose={toggleLeftPanel}
                      side="left"
                      title="Scene & Asset Libraries"
                    >
                      <div className="space-y-3">
                        <div className="grid grid-cols-3 gap-1 rounded-starkSm border border-stark-border bg-stark-panel p-1 text-[10px] font-medium">
                          {(
                            [
                              ["elements", "Elements"],
                              ["scene", "Scene"],
                              ["templates", "Templates"],
                              ["materials", "Materials"],
                              ["uploads", "Uploads"],
                              ["my_assets", "My Assets"],
                            ] as const
                          ).map(([tabKey, tabLabel]) => (
                            <button
                              key={tabKey}
                              type="button"
                              onClick={() => setLeftTab(tabKey)}
                              className={`rounded px-1.5 py-1.5 transition-colors ${leftTab === tabKey
                                ? "bg-stark-accentMuted/40 text-stark-accent"
                                : "text-stark-muted hover:text-stark-text"
                                }`}
                            >
                              {tabLabel}
                            </button>
                          ))}
                        </div>
                        {leftTab === "scene" ? (
                          <SceneHierarchyTree
                            projectId={project.id}
                            sceneName={activeScene?.name ?? "Primary Scene"}
                            nodes={sceneNodes}
                          />
                        ) : leftTab === "elements" ? (
                          <ElementsLibraryPanel projectId={project.id} />
                        ) : leftTab === "templates" ? (
                          <TemplatesLibraryPanel projectId={project.id} />
                        ) : leftTab === "materials" ? (
                          <MaterialsLibraryPanel projectId={project.id} />
                        ) : leftTab === "my_assets" ? (
                          <MyAssetsPanel projectId={project.id} />
                        ) : (
                          <div className="space-y-4">
                            <AssetUploadPanel projectId={project.id} />
                            <CaptureSetManager
                              projectId={project.id}
                              captureSets={captureSets}
                            />
                          </div>
                        )}
                      </div>
                    </Drawer>

                    <Drawer
                      open={!fullscreenMode && rightPanelOpen}
                      onClose={toggleRightPanel}
                      side="right"
                      title={rightTab === "ai" ? "AI Design Assistant" : "Inspector"}
                    >
                      <div className="space-y-3">
                        <div className="grid grid-cols-2 gap-1 rounded-starkSm border border-stark-border bg-stark-panel p-1 text-xs font-medium">
                          <button
                            type="button"
                            onClick={() => setRightTab("inspector")}
                            className={`rounded px-2 py-1.5 ${rightTab === "inspector"
                              ? "bg-stark-accentMuted/40 text-stark-accent"
                              : "text-stark-muted"
                              }`}
                          >
                            Inspector
                          </button>
                          <button
                            type="button"
                            onClick={() => setRightTab("ai")}
                            className={`rounded px-2 py-1.5 ${rightTab === "ai"
                              ? "bg-stark-accentMuted/40 text-stark-accent"
                              : "text-stark-muted"
                              }`}
                          >
                            AI Assistant
                          </button>
                        </div>
                        {rightTab === "ai" ? (
                          <AIAssistantPanel
                            projectId={project.id}
                            project={project}
                            nodes={sceneNodes}
                            selectedNode={selectedNode}
                          />
                        ) : selectedAsset ? (
                          <AssetInspectorSection
                            projectId={project.id}
                            asset={selectedAsset}
                            captureSets={captureSets}
                          />
                        ) : (
                          <NodeAndDisplayInspector
                            projectId={project.id}
                            project={project}
                            sceneName={activeScene?.name ?? "Primary Scene"}
                            sceneCount={sceneCount}
                            nodes={sceneNodes}
                            selectedNode={selectedNode}
                            representation={selectedNodeRep}
                            totalAssets={totalProjectAssets}
                            scaleStatus={latestCompletedJob?.latestRun?.scaleMetadata?.status ?? latestCompletedJob?.latestRun?.qualityReport?.scaleStatus ?? "arbitrary"}
                          />
                        )}
                      </div>
                    </Drawer>
                  </div>
                )}

                <CommandPalette
                  disableGlobalShortcut
                  activeProjectId={project.id}
                  onOpenExportGlb={() => {
                    void downloadAuthenticatedFile(
                      getSceneExportGlbUrl(project.id),
                      `${project.name.replace(/[^a-z0-9-_]+/gi, "_") || "scene"}.glb`
                    ).catch((err) =>
                      toast.error(
                        "Export failed",
                        err instanceof Error ? err.message : "Could not export GLB"
                      )
                    );
                  }}
                  onStartReconstruction={() => setCenterTab("reconstruction")}
                />

                <AssetPreviewModal projectId={project.id} assets={assets} />
                <LibraryAssetPreviewModal projectId={project.id} />
                <MaterialPreviewModal projectId={project.id} />
                <TemplatePreviewModal projectId={project.id} />
                <SaveAsTemplateModal
                  projectId={project.id}
                  hasGroupSelected={selectedNode?.nodeType === "group"}
                />
                <Import3DModelModal
                  projectId={project.id}
                  defaultUnitSystem={project.unitSystem}
                />
                <SaveAsAssetModal projectId={project.id} nodes={sceneNodes} />
                <ComponentMasterEditorModal />
                <AttributionReportModal
                  projectId={project.id}
                  open={attributionOpen}
                  onClose={() => setAttributionOpen(false)}
                />
                <RenameProjectModal
                  project={renameModalOpen ? project : null}
                  onClose={() => setRenameModalOpen(false)}
                />
                <ShareAndEmbedModal
                  projectId={project.id}
                  projectName={project.name}
                />
                <PresentationAndRendersModal
                  projectId={project.id}
                  projectName={project.name}
                />
                <KeyboardShortcutsModal />
              </div>
            );
          })()
        )}
      </ErrorBoundary>
  );
}
