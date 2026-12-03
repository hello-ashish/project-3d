"use client";

import { useEffect, useState, type FormEvent } from "react";
import type { SceneNode } from "@stark/scene-schema";
import type { Project, Representation, ScaleStatus } from "@stark/shared-types";
import {
  ArrowDownToLine,
  BookmarkPlus,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Eye,
  EyeOff,
  FolderMinus,
  Grid3x3,
  Layers,
  LayoutTemplate,
  Lock,
  Magnet,
  Maximize2,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Ruler,
  Sliders,
  Sparkles,
  Trash2,
  Unlock,
} from "lucide-react";
import * as THREE from "three";

import { formatUnitShort } from "@/components/projects/project-meta";
import { Badge, Button } from "@/components/ui";
import {
  downloadAuthenticatedFile,
  getNodeExportUrl,
  type ExportModelFormat,
} from "@/lib/api";
import {
  useDeleteSceneNodeMutation,
  useDuplicateSceneNodeMutation,
  useUngroupSceneNodeMutation,
  useUpdateNodeParametersMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";
import {
  buildNodeResizePayload,
  getNodeDimensions,
  isParametricNode,
  rotateQuaternionAroundWorldY,
} from "./manipulation-math";
import { computeLiveFloorAlignedTranslation } from "./spatial-data";
import { MaterialInspectorSection } from "./MaterialInspectorSection";
import { ComponentInstanceCard } from "./ComponentInstanceCard";
import { ParametricObjectInspector } from "./ParametricObjectInspector";

function quatToYawPitchRollDeg(q: {
  x: number;
  y: number;
  z: number;
  w: number;
}): [number, number, number] {
  const euler = new THREE.Euler().setFromQuaternion(
    new THREE.Quaternion(q.x, q.y, q.z, q.w),
    "XYZ"
  );
  return [
    Number(((euler.x * 180) / Math.PI).toFixed(1)),
    Number(((euler.y * 180) / Math.PI).toFixed(1)),
    Number(((euler.z * 180) / Math.PI).toFixed(1)),
  ];
}

function yawPitchRollDegToQuat(rx: number, ry: number, rz: number) {
  const euler = new THREE.Euler(
    (rx * Math.PI) / 180,
    (ry * Math.PI) / 180,
    (rz * Math.PI) / 180,
    "XYZ"
  );
  const q = new THREE.Quaternion().setFromEuler(euler);
  return {
    x: Number(q.x.toFixed(6)),
    y: Number(q.y.toFixed(6)),
    z: Number(q.z.toFixed(6)),
    w: Number(q.w.toFixed(6)),
  };
}

export function SimpleObjectInspector({
  projectId,
  project,
  sceneName,
  nodes,
  selectedNode,
  representation,
  scaleStatus = "arbitrary",
}: {
  projectId: string;
  project: Project;
  sceneName: string;
  nodes: SceneNode[];
  selectedNode: SceneNode | null;
  representation: Representation | null;
  scaleStatus?: ScaleStatus;
}) {
  const {
    showGrid,
    toggleGrid,
    snapEnabled,
    setSnapEnabled,
    translationSnap,
    setTranslationSnap,
    rotationSnapDeg,
    setRotationSnapDeg,
    showDimensionsOverlay,
    toggleDimensionsOverlay,
    resizeAspectLock,
    setResizeAspectLock,
    transformSpace,
    toggleTransformSpace,
    viewportAppearance,
    setViewportAppearance,
    setInteractionMode,
    setLeftTab,
    setRightTab,
    setSelectedNodeId,
    setReplaceTargetNodeId,
    setSaveAsAssetModalOpen,
    setSaveStatus,
  } = useWorkspaceStore();

  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const updateParamsMutation = useUpdateNodeParametersMutation(projectId);
  const duplicateNodeMutation = useDuplicateSceneNodeMutation(projectId);
  const deleteNodeMutation = useDeleteSceneNodeMutation(projectId);
  const ungroupNodeMutation = useUngroupSceneNodeMutation(projectId);

  const [nodeName, setNodeName] = useState("");
  const [dimW, setDimW] = useState("1");
  const [dimH, setDimH] = useState("1");
  const [dimD, setDimD] = useState("1");
  const [posX, setPosX] = useState("0");
  const [posY, setPosY] = useState("0");
  const [posZ, setPosZ] = useState("0");
  const [rotX, setRotX] = useState("0");
  const [rotY, setRotY] = useState("0");
  const [rotZ, setRotZ] = useState("0");
  const [showAdvancedDetails, setShowAdvancedDetails] = useState(false);

  const unitShort = formatUnitShort(project.unitSystem);

  useEffect(() => {
    if (!selectedNode) return;
    setNodeName(selectedNode.name);
    const dims = getNodeDimensions(selectedNode);
    setDimW(String(Number(dims.width.toFixed(3))));
    setDimH(String(Number(dims.height.toFixed(3))));
    setDimD(String(Number(dims.depth.toFixed(3))));
    const t = selectedNode.transform?.translation ?? { x: 0, y: 0, z: 0 };
    const r = selectedNode.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
    const [ex, ey, ez] = quatToYawPitchRollDeg(r);
    setPosX(String(Number(t.x.toFixed(3))));
    setPosY(String(Number(t.y.toFixed(3))));
    setPosZ(String(Number(t.z.toFixed(3))));
    setRotX(String(ex));
    setRotY(String(ey));
    setRotZ(String(ez));
  }, [selectedNode]);

  if (!selectedNode) {
    return (
      <div className="space-y-4 font-sans text-xs">
        <div className="rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-stark-text">{project.name}</span>
            <Badge tone="accent">{sceneName}</Badge>
          </div>
          <p className="mt-1 text-[11px] text-stark-muted">
            {nodes.length === 0
              ? "Your 3D canvas is ready. Drag elements from the left panel or click Quick Start actions in the canvas."
              : `${nodes.length} object${nodes.length === 1 ? "" : "s"} in scene. Click any object to move, resize, rotate, or recolor it.`}
          </p>
        </div>

        {/* Canvas Settings */}
        <div className="space-y-2.5 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-stark-muted">
            <Sliders className="h-3.5 w-3.5 text-stark-accent" />
            <span>Canvas Controls</span>
          </div>

          <label className="flex cursor-pointer items-center justify-between rounded-starkSm border border-stark-border bg-stark-surface px-2.5 py-2 text-xs text-stark-text">
            <span className="flex items-center gap-2">
              <Grid3x3 className="h-3.5 w-3.5 text-stark-accent" />
              <span>Show Floor Grid</span>
            </span>
            <input
              type="checkbox"
              checked={showGrid}
              onChange={toggleGrid}
              className="accent-stark-accent"
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between rounded-starkSm border border-stark-border bg-stark-surface px-2.5 py-2 text-xs text-stark-text">
            <span className="flex items-center gap-2">
              <Magnet className="h-3.5 w-3.5 text-emerald-400" />
              <span>Snap to Grid</span>
            </span>
            <input
              type="checkbox"
              checked={snapEnabled}
              onChange={(e) => setSnapEnabled(e.target.checked)}
              className="accent-stark-accent"
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between rounded-starkSm border border-stark-border bg-stark-surface px-2.5 py-2 text-xs text-stark-text">
            <span className="flex items-center gap-2">
              <Ruler className="h-3.5 w-3.5 text-sky-400" />
              <span>Dimension Labels</span>
            </span>
            <input
              type="checkbox"
              checked={showDimensionsOverlay}
              onChange={toggleDimensionsOverlay}
              className="accent-stark-accent"
            />
          </label>

          {snapEnabled && (
            <div className="grid grid-cols-2 gap-2 pt-1 text-[11px]">
              <label className="space-y-1 text-stark-muted">
                <span>Move Step ({unitShort})</span>
                <input
                  type="number"
                  step="0.05"
                  min="0.05"
                  value={translationSnap}
                  onChange={(e) =>
                    setTranslationSnap(Math.max(0.05, Number.parseFloat(e.target.value) || 0.25))
                  }
                  className="w-full rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-right text-stark-text"
                />
              </label>
              <label className="space-y-1 text-stark-muted">
                <span>Rotate Snap</span>
                <select
                  value={rotationSnapDeg}
                  onChange={(e) => setRotationSnapDeg(Number(e.target.value))}
                  className="w-full rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-text"
                >
                  {[5, 15, 45, 90].map((deg) => (
                    <option key={deg} value={deg}>
                      {deg}°
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          <div className="space-y-1 pt-1">
            <span className="text-[11px] text-stark-muted">Canvas Visual Style</span>
            <div className="grid grid-cols-3 gap-1">
              {(
                [
                  { id: "high_graphics", label: "Studio" },
                  { id: "sketch_3d", label: "Bright" },
                  { id: "low_graphics", label: "Fast" },
                ] as const
              ).map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => setViewportAppearance(preset.id)}
                  className={`rounded-starkSm border py-1 text-[11px] font-medium transition-colors ${
                    viewportAppearance === preset.id
                      ? "border-stark-accent bg-stark-accentMuted/40 text-stark-accent"
                      : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Helpful Shortcuts */}
        <div className="space-y-1.5 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-stark-muted">
            Quick Jump
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setLeftTab("elements")}
              className="justify-start"
            >
              <Layers className="h-3.5 w-3.5 text-stark-accent" />
              <span>Elements</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setLeftTab("templates")}
              className="justify-start"
            >
              <LayoutTemplate className="h-3.5 w-3.5 text-stark-accent" />
              <span>Templates</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setRightTab("ai")}
              className="col-span-2 justify-start"
            >
              <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
              <span>Create with AI Assistant</span>
            </Button>
          </div>
        </div>

        <div className="rounded-starkMd border border-stark-border/80 bg-stark-panel/60 p-2.5 text-[11px] text-stark-dim">
          Need 3D scan reconstruction, point clouds, or CAD measurements?{" "}
          <button
            type="button"
            onClick={() => setInteractionMode("advanced")}
            className="font-medium text-stark-accent hover:underline"
          >
            Switch to Advanced Mode
          </button>
          .
        </div>
      </div>
    );
  }

  const dims = getNodeDimensions(selectedNode);
  const librarySlug = String(selectedNode.metadata?.librarySlug ?? "");
  const isParametric = isParametricNode(selectedNode);

  const handleRenameSubmit = async () => {
    const trimmed = nodeName.trim();
    if (!trimmed || trimmed === selectedNode.name) return;
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: { name: trimmed },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Rename failed"
      );
    }
  };

  const handleApplyDimensions = async (e?: FormEvent) => {
    if (e) e.preventDefault();
    if (selectedNode.locked) return;
    const w = Math.max(0.05, Number.parseFloat(dimW) || dims.width);
    let h = Math.max(0.05, Number.parseFloat(dimH) || dims.height);
    let d = Math.max(0.05, Number.parseFloat(dimD) || dims.depth);

    if (resizeAspectLock) {
      const ratio = w / Math.max(0.05, dims.width);
      h = Number(Math.max(0.05, dims.height * ratio).toFixed(3));
      d = Number(Math.max(0.05, dims.depth * ratio).toFixed(3));
    }

    const payload = buildNodeResizePayload(selectedNode, {
      width: w,
      height: h,
      depth: d,
    });
    setSaveStatus("saving");
    try {
      if (payload.mode === "parametric") {
        const curT = selectedNode.transform?.translation ?? { x: 0, y: 0, z: 0 };
        const curR = selectedNode.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
        await updateParamsMutation.mutateAsync({
          nodeId: selectedNode.id,
          input: {
            parametricConfig: payload.parametricConfig,
            transform: {
              translation: curT,
              rotation: curR,
              scale: { x: 1, y: 1, z: 1 },
            },
          },
        });
      } else {
        await updateNodeMutation.mutateAsync({
          nodeId: selectedNode.id,
          input: {
            transform: {
              ...(selectedNode.transform ?? {
                translation: { x: 0, y: 0, z: 0 },
                rotation: { x: 0, y: 0, z: 0, w: 1 },
              }),
              scale: payload.scale,
            },
          },
        });
      }
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Resize failed"
      );
    }
  };

  const commitTransformSectionReset = async (
    patch: Partial<{
      translation: { x: number; y: number; z: number };
      rotation: { x: number; y: number; z: number; w: number };
      scale: { x: number; y: number; z: number };
    }>,
    errorMessage: string
  ) => {
    if (selectedNode.locked) return;
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: {
          transform: {
            translation:
              patch.translation ??
              selectedNode.transform?.translation ?? { x: 0, y: 0, z: 0 },
            rotation:
              patch.rotation ??
              selectedNode.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 },
            scale:
              patch.scale ??
              selectedNode.transform?.scale ?? { x: 1, y: 1, z: 1 },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : errorMessage
      );
    }
  };

  const handleApplyTransform = async (e?: FormEvent) => {
    if (e) e.preventDefault();
    if (selectedNode.locked) return;
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: {
          transform: {
            translation: {
              x: Number.parseFloat(posX) || 0,
              y: Number.parseFloat(posY) || 0,
              z: Number.parseFloat(posZ) || 0,
            },
            rotation: yawPitchRollDegToQuat(
              Number.parseFloat(rotX) || 0,
              Number.parseFloat(rotY) || 0,
              Number.parseFloat(rotZ) || 0
            ),
            scale: selectedNode.transform?.scale ?? { x: 1, y: 1, z: 1 },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Move/rotate update failed"
      );
    }
  };

  const handleRotateQuick90 = async () => {
    if (selectedNode.locked) return;
    const qNext = rotateQuaternionAroundWorldY(selectedNode.transform?.rotation, 90);
    const [rx, ry, rz] = quatToYawPitchRollDeg(qNext);
    setRotX(String(rx));
    setRotY(String(ry));
    setRotZ(String(rz));
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: {
          transform: {
            ...(selectedNode.transform ?? {
              translation: { x: 0, y: 0, z: 0 },
              scale: { x: 1, y: 1, z: 1 },
            }),
            rotation: qNext,
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Rotate failed"
      );
    }
  };

  const handleDropToFloor = async () => {
    if (selectedNode.locked) return;
    const curPos = selectedNode.transform?.translation ?? {
      x: Number.parseFloat(posX) || 0,
      y: Number.parseFloat(posY) || 0,
      z: Number.parseFloat(posZ) || 0,
    };
    const nextTranslation = computeLiveFloorAlignedTranslation({
      nodeId: selectedNode.id,
      currentTranslation: curPos,
      fallbackBoundsMinY: selectedNode.bounds?.min?.y ?? null,
      fallbackHeight: dims.height,
      surfaceY: 0,
    });
    setPosX(String(nextTranslation.x));
    setPosY(String(nextTranslation.y));
    setPosZ(String(nextTranslation.z));
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: {
          transform: {
            ...(selectedNode.transform ?? {
              rotation: { x: 0, y: 0, z: 0, w: 1 },
              scale: { x: 1, y: 1, z: 1 },
            }),
            translation: nextTranslation,
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Drop to floor failed"
      );
    }
  };

  return (
    <div className="space-y-3 font-sans text-xs">
      {/* 1. Selected Object Name & Quick Actions */}
      <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-2.5">
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={nodeName}
            disabled={selectedNode.locked}
            onChange={(e) => setNodeName(e.target.value)}
            onBlur={() => void handleRenameSubmit()}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.currentTarget.blur();
              }
            }}
            aria-label="Object Name"
            className="min-w-0 flex-1 rounded-starkSm border border-stark-borderStrong bg-stark-surface px-2 py-1 text-xs font-semibold text-stark-text focus:border-stark-accent focus:outline-none disabled:opacity-60"
          />
          <Badge tone={selectedNode.locked ? "warn" : "neutral"}>
            {selectedNode.locked
              ? "Locked"
              : selectedNode.nodeType.replace(/_/g, " ")}
          </Badge>
        </div>

        {/* Canva Quick Action Pill Strip */}
        <div className="grid grid-cols-5 gap-1">
          <button
            type="button"
            title="Duplicate (Ctrl/Cmd+D)"
            onClick={() => void duplicateNodeMutation.mutateAsync({ nodeId: selectedNode.id })}
            className="flex flex-col items-center gap-0.5 rounded-starkSm border border-stark-border bg-stark-surface py-1.5 text-[10px] text-stark-muted hover:border-stark-accent hover:text-stark-accent"
          >
            <Copy className="h-3.5 w-3.5" />
            <span>Copy</span>
          </button>
          <button
            type="button"
            disabled={selectedNode.locked}
            title="Rotate +90°"
            onClick={() => void handleRotateQuick90()}
            className="flex flex-col items-center gap-0.5 rounded-starkSm border border-stark-border bg-stark-surface py-1.5 text-[10px] text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
          >
            <RotateCw className="h-3.5 w-3.5" />
            <span>+90°</span>
          </button>
          <button
            type="button"
            disabled={selectedNode.locked}
            title="Place flush on floor (Y=0)"
            onClick={() => void handleDropToFloor()}
            className="flex flex-col items-center gap-0.5 rounded-starkSm border border-stark-border bg-stark-surface py-1.5 text-[10px] text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
          >
            <ArrowDownToLine className="h-3.5 w-3.5" />
            <span>Floor</span>
          </button>
          <button
            type="button"
            title={selectedNode.locked ? "Unlock object" : "Lock object"}
            onClick={() =>
              void updateNodeMutation.mutateAsync({
                nodeId: selectedNode.id,
                input: { locked: !selectedNode.locked },
              })
            }
            className={`flex flex-col items-center gap-0.5 rounded-starkSm border py-1.5 text-[10px] ${
              selectedNode.locked
                ? "border-amber-400/60 bg-amber-500/10 text-amber-300"
                : "border-stark-border bg-stark-surface text-stark-muted hover:border-stark-accent hover:text-stark-text"
            }`}
          >
            {selectedNode.locked ? (
              <Lock className="h-3.5 w-3.5" />
            ) : (
              <Unlock className="h-3.5 w-3.5" />
            )}
            <span>{selectedNode.locked ? "Locked" : "Lock"}</span>
          </button>
          <button
            type="button"
            disabled={selectedNode.locked}
            title="Delete Object"
            onClick={async () => {
              await deleteNodeMutation.mutateAsync(selectedNode.id);
              setSelectedNodeId(null);
            }}
            className="flex flex-col items-center gap-0.5 rounded-starkSm border border-stark-border bg-stark-surface py-1.5 text-[10px] text-stark-muted hover:border-stark-fault/70 hover:text-stark-fault disabled:opacity-40"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Delete</span>
          </button>
        </div>

        <div className="flex items-center gap-1.5 pt-0.5">
          <button
            type="button"
            onClick={() =>
              void updateNodeMutation.mutateAsync({
                nodeId: selectedNode.id,
                input: { visible: !selectedNode.visible },
              })
            }
            className="inline-flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-muted hover:text-stark-text"
          >
            {selectedNode.visible ? (
              <>
                <EyeOff className="h-3 w-3" />
                <span>Hide</span>
              </>
            ) : (
              <>
                <Eye className="h-3 w-3" />
                <span>Show</span>
              </>
            )}
          </button>
          {!selectedNode.locked && (
            <button
              type="button"
              title="Reset Position, Rotation & Scale (Alt+R)"
              onClick={async () => {
                setSaveStatus("saving");
                try {
                  const resetY = Number((dims.height * 0.5).toFixed(4));
                  await updateNodeMutation.mutateAsync({
                    nodeId: selectedNode.id,
                    input: {
                      transform: {
                        translation: { x: 0, y: resetY, z: 0 },
                        rotation: { x: 0, y: 0, z: 0, w: 1 },
                        scale: { x: 1, y: 1, z: 1 },
                      },
                    },
                  });
                  setSaveStatus("saved");
                } catch {
                  setSaveStatus("save_failed", "Reset transform failed");
                }
              }}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-muted hover:border-stark-accent hover:text-stark-text"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Reset</span>
            </button>
          )}
          {!selectedNode.locked && selectedNode.nodeType === "mesh" && (
            <button
              type="button"
              title="Replace selected object with another catalog element"
              onClick={() => setReplaceTargetNodeId(selectedNode.id)}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-accent hover:border-stark-accent"
            >
              <RefreshCw className="h-3 w-3" />
              <span>Replace</span>
            </button>
          )}
          {!selectedNode.locked && selectedNode.nodeType === "group" && (
            <button
              type="button"
              disabled={ungroupNodeMutation.isPending}
              onClick={async () => {
                await ungroupNodeMutation.mutateAsync(selectedNode.id);
                setSelectedNodeId(null);
              }}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface py-1 text-[11px] text-stark-muted hover:border-stark-accent hover:text-stark-text"
            >
              <FolderMinus className="h-3 w-3" />
              <span>Ungroup</span>
            </button>
          )}
          {(selectedNode.nodeType === "mesh" ||
            selectedNode.nodeType === "group" ||
            Boolean(selectedNode.representationId)) && (
            <button
              type="button"
              onClick={() => setSaveAsAssetModalOpen(true)}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-cyan-500/40 bg-cyan-500/10 py-1 text-[11px] font-medium text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-300"
            >
              <BookmarkPlus className="h-3 w-3" />
              <span>Save Asset</span>
            </button>
          )}
        </div>
      </div>

      {/* 2. Size / Dimensions (W × H × D) */}
      <form
        onSubmit={(e) => void handleApplyDimensions(e)}
        className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-2.5"
      >
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-stark-muted">
            <Maximize2 className="h-3 w-3 text-stark-accent" />
            <span>
              Size ({unitShort})
              {scaleStatus === "arbitrary" &&
              !selectedNode.assetDefinitionId &&
              selectedNode.geometryType !== "parametric" &&
              !selectedNode.metadata?.librarySlug &&
              !selectedNode.metadata?.parametricComponent
                ? " · rel"
                : ""}
            </span>
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setResizeAspectLock(!resizeAspectLock)}
              className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                resizeAspectLock
                  ? "bg-stark-accentMuted text-stark-accent"
                  : "text-stark-dim hover:text-stark-text"
              }`}
            >
              {resizeAspectLock ? "Aspect Locked" : "Free Resize"}
            </button>
            {!selectedNode.locked && (
              <button
                type="button"
                title="Reset scale to 1.0"
                onClick={() =>
                  void commitTransformSectionReset(
                    { scale: { x: 1, y: 1, z: 1 } },
                    "Reset size failed"
                  )
                }
                className="rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[10px] text-stark-dim hover:border-stark-accent hover:text-stark-text"
              >
                Reset Size
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-3 gap-1.5">
          {[
            { label: "W", val: dimW, set: setDimW },
            { label: "H", val: dimH, set: setDimH },
            { label: "D", val: dimD, set: setDimD },
          ].map((axis) => (
            <label
              key={axis.label}
              className="flex items-center justify-between gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1"
            >
              <span className="text-[10px] font-semibold text-stark-dim">
                {axis.label}
              </span>
              <input
                type="number"
                step="0.05"
                min="0.05"
                disabled={selectedNode.locked}
                value={axis.val}
                onChange={(e) => axis.set(e.target.value)}
                className="w-full bg-transparent text-right font-mono text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
              />
            </label>
          ))}
        </div>

        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] text-stark-dim">
            {isParametric ? "Updates parametric geometry" : "Scales 3D object"}
          </span>
          <Button
            type="submit"
            size="xs"
            variant="secondary"
            disabled={
              selectedNode.locked ||
              updateParamsMutation.isPending ||
              updateNodeMutation.isPending
            }
          >
            <Check className="h-3 w-3" />
            <span>Apply Size</span>
          </Button>
        </div>
      </form>

      {/* 3. Position & Rotation */}
      <form
        onSubmit={(e) => void handleApplyTransform(e)}
        className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-2.5"
      >
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-stark-muted">
            Position &amp; Rotation
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={toggleTransformSpace}
              title="Toggle Move/Rotate axes between World and Local space"
              className="rounded border border-stark-borderStrong bg-stark-surface px-1.5 py-0.5 text-[10px] font-medium uppercase text-stark-accent hover:border-stark-accent"
            >
              {transformSpace}
            </button>
            <select
              aria-label="Rotation snap increment"
              value={snapEnabled ? rotationSnapDeg : 0}
              onChange={(e) => {
                const v = Number(e.target.value);
                if (v === 0) {
                  setSnapEnabled(false);
                } else {
                  setSnapEnabled(true);
                  setRotationSnapDeg(v);
                }
              }}
              className="rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[10px] text-stark-muted"
            >
              <option value={0}>Rot Snap: Off</option>
              <option value={1}>Snap: 1°</option>
              <option value={5}>Snap: 5°</option>
              <option value={15}>Snap: 15°</option>
              <option value={45}>Snap: 45°</option>
              <option value={90}>Snap: 90°</option>
            </select>
          </div>
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] text-stark-dim">
            <span>Position ({unitShort})</span>
            {!selectedNode.locked && (
              <button
                type="button"
                title="Reset position to origin on floor"
                onClick={() =>
                  void commitTransformSectionReset(
                    { translation: { x: 0, y: Number((dims.height * 0.5).toFixed(4)), z: 0 } },
                    "Reset position failed"
                  )
                }
                className="text-[10px] text-stark-dim hover:text-stark-accent"
              >
                Reset Pos
              </button>
            )}
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            {[
              { label: "X", color: "text-rose-400", val: posX, set: setPosX },
              { label: "Y", color: "text-emerald-400", val: posY, set: setPosY },
              { label: "Z", color: "text-sky-400", val: posZ, set: setPosZ },
            ].map((axis) => (
              <label
                key={axis.label}
                className="flex items-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-1.5 py-1"
              >
                <span className={`text-[10px] font-bold ${axis.color}`}>
                  {axis.label}
                </span>
                <input
                  type="number"
                  step="0.05"
                  disabled={selectedNode.locked}
                  value={axis.val}
                  onChange={(e) => axis.set(e.target.value)}
                  className="w-full bg-transparent text-right font-mono text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
                />
              </label>
            ))}
          </div>
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] text-stark-dim">
            <span>Rotation (degrees)</span>
            {!selectedNode.locked && (
              <button
                type="button"
                title="Reset rotation to 0°"
                onClick={() =>
                  void commitTransformSectionReset(
                    { rotation: { x: 0, y: 0, z: 0, w: 1 } },
                    "Reset rotation failed"
                  )
                }
                className="text-[10px] text-stark-dim hover:text-stark-accent"
              >
                Reset Rot
              </button>
            )}
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            {[
              { label: "X°", val: rotX, set: setRotX },
              { label: "Y°", val: rotY, set: setRotY },
              { label: "Z°", val: rotZ, set: setRotZ },
            ].map((axis) => (
              <label
                key={axis.label}
                className="flex items-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-1.5 py-1"
              >
                <span className="text-[10px] text-stark-dim">{axis.label}</span>
                <input
                  type="number"
                  step="5"
                  disabled={selectedNode.locked}
                  value={axis.val}
                  onChange={(e) => axis.set(e.target.value)}
                  className="w-full bg-transparent text-right font-mono text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
                />
              </label>
            ))}
          </div>
        </div>

        <Button
          type="submit"
          size="xs"
          variant="secondary"
          disabled={selectedNode.locked || updateNodeMutation.isPending}
          className="w-full"
        >
          Apply Transform
        </Button>
      </form>

      {/* 4. Material / Appearance */}
      {(selectedNode.nodeType === "mesh" || Boolean(selectedNode.representationId)) && (
        <MaterialInspectorSection projectId={projectId} node={selectedNode} />
      )}

      {/* 4b. Reusable Component Instances */}
      {selectedNode.assetDefinitionId && (
        <ComponentInstanceCard
          projectId={projectId}
          node={selectedNode}
          nodes={nodes}
        />
      )}

      {/* 5. Parametric Doors / Windows / Rich Params when applicable */}
      {(selectedNode.assetDefinitionId || selectedNode.parametricConfig) &&
        (librarySlug === "arch.wall" ||
          librarySlug === "arch.interior_wall" ||
          showAdvancedDetails) && (
          <ParametricObjectInspector
            projectId={projectId}
            node={selectedNode}
            projectUnitSystem={project.unitSystem}
          />
        )}

      {/* 6. Collapsed Technical Details & Mode Switcher */}
      <div className="rounded-starkMd border border-stark-border bg-stark-panel">
        <button
          type="button"
          onClick={() => setShowAdvancedDetails((v) => !v)}
          className="flex w-full items-center justify-between px-2.5 py-2 text-[11px] font-medium text-stark-muted hover:text-stark-text"
        >
          <span>Advanced &amp; Export</span>
          {showAdvancedDetails ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
        </button>

        {showAdvancedDetails && (
          <div className="space-y-2.5 border-t border-stark-border p-2.5 text-[10px] text-stark-muted">
            {representation && (
              <div className="space-y-1">
                <div className="flex justify-between">
                  <span>Format</span>
                  <span className="uppercase text-stark-text">
                    {representation.format}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span>Geometry Count</span>
                  <span className="text-stark-text">
                    {representation.elementCount?.toLocaleString() ?? "—"}
                  </span>
                </div>
              </div>
            )}

            {(selectedNode.nodeType === "mesh" ||
              selectedNode.nodeType === "group" ||
              representation?.format.toLowerCase() === "glb") && (
              <div className="space-y-1">
                <div className="flex items-center gap-1 text-[10px] text-stark-dim">
                  <Download className="h-3 w-3" />
                  <span>Export Selected Object</span>
                </div>
                <div className="grid grid-cols-5 gap-1">
                  {(["glb", "gltf", "obj", "stl", "ply"] as ExportModelFormat[]).map(
                    (fmt) => (
                      <button
                        key={fmt}
                        type="button"
                        onClick={async () => {
                          try {
                            await downloadAuthenticatedFile(
                              getNodeExportUrl(projectId, selectedNode.id, fmt),
                              `${(selectedNode.name || "object").replace(/[^a-z0-9._-]+/gi, "_")}.${fmt}`
                            );
                          } catch (err) {
                            setSaveStatus(
                              "save_failed",
                              err instanceof Error ? err.message : "Export download failed"
                            );
                          }
                        }}
                        className="rounded border border-stark-borderStrong bg-stark-surface py-1 text-center text-[9px] uppercase text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                      >
                        {fmt}
                      </button>
                    )
                  )}
                </div>
              </div>
            )}

            {isParametric &&
              librarySlug !== "arch.wall" &&
              librarySlug !== "arch.interior_wall" && (
                <ParametricObjectInspector
                  projectId={projectId}
                  node={selectedNode}
                  projectUnitSystem={project.unitSystem}
                />
              )}

            <Button
              size="xs"
              variant="outline"
              onClick={() => setInteractionMode("advanced")}
              className="w-full"
            >
              Open Full Advanced Inspector
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
