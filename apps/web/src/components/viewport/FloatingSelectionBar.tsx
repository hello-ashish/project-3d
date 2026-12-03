"use client";

import type { SceneNode } from "@stark/scene-schema";
import {
  ArrowDownToLine,
  BookmarkPlus,
  BrickWall,
  Compass,
  Copy,
  Eye,
  EyeOff,
  FolderMinus,
  Lock,
  MoreHorizontal,
  Palette,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Scissors,
  Trash2,
  Unlock,
} from "lucide-react";

import { Divider, IconButton, Popover } from "@/components/ui";
import {
  useDeleteSceneNodeMutation,
  useDuplicateSceneNodeMutation,
  useUngroupSceneNodeMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";
import type { ScreenAnchorInfo } from "./DirectTransformHandles";
import {
  getNodeDimensions,
  rotateQuaternionAroundWorldY,
} from "./manipulation-math";
import { computeLiveFloorAlignedTranslation } from "./spatial-data";

export function FloatingSelectionBar({
  projectId,
  selectedNode,
  anchor,
  containerWidth,
  containerHeight,
}: {
  projectId: string;
  selectedNode: SceneNode | null;
  anchor: ScreenAnchorInfo | null;
  containerWidth: number;
  containerHeight: number;
}) {
  const {
    setSelectedNodeId,
    setClipboardSnapshots,
    setReplaceTargetNodeId,
    setSaveAsAssetModalOpen,
    setLeftTab,
    setRightTab,
    setLeftPanelOpen,
    rightPanelOpen,
    toggleRightPanel,
    triggerCameraCommand,
    setSaveStatus,
  } = useWorkspaceStore();

  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const duplicateNodeMutation = useDuplicateSceneNodeMutation(projectId);
  const deleteNodeMutation = useDeleteSceneNodeMutation(projectId);
  const ungroupNodeMutation = useUngroupSceneNodeMutation(projectId);

  if (!selectedNode || !anchor || !anchor.visible) return null;

  const slug = String(selectedNode.metadata?.librarySlug ?? "");
  const isWall = slug === "arch.wall" || slug === "arch.interior_wall";
  const isFurnitureOrMesh = selectedNode.nodeType === "mesh" && !isWall;

  const clampedX = Math.max(
    130,
    Math.min(Math.max(130, containerWidth - 130), anchor.x)
  );
  const clampedY = Math.max(54, Math.min(Math.max(54, containerHeight - 80), anchor.y - 52));

  const rotateBy90 = async () => {
    if (selectedNode.locked) return;
    const qNext = rotateQuaternionAroundWorldY(selectedNode.transform?.rotation, 90);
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
    } catch {
      setSaveStatus("save_failed", "Rotate failed");
    }
  };

  const dropToFloor = async () => {
    if (selectedNode.locked) return;
    const dims = getNodeDimensions(selectedNode);
    const curPos = selectedNode.transform?.translation ?? { x: 0, y: 0, z: 0 };
    const nextTranslation = computeLiveFloorAlignedTranslation({
      nodeId: selectedNode.id,
      currentTranslation: curPos,
      fallbackBoundsMinY: selectedNode.bounds?.min?.y ?? null,
      fallbackHeight: dims.height,
      surfaceY: 0,
    });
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
    } catch {
      setSaveStatus("save_failed", "Floor align failed");
    }
  };

  return (
    <div
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      style={{
        left: `${clampedX}px`,
        top: `${clampedY}px`,
      }}
      className="absolute z-30 flex -translate-x-1/2 items-center gap-0.5 rounded-full border border-stark-borderStrong bg-stark-panel/95 px-2 py-1 shadow-2xl backdrop-blur-md"
    >
      <IconButton
        size="sm"
        label="Duplicate (Ctrl/Cmd+D)"
        disabled={duplicateNodeMutation.isPending}
        onClick={async () => {
          setSaveStatus("saving");
          try {
            await duplicateNodeMutation.mutateAsync({ nodeId: selectedNode.id });
            setSaveStatus("saved");
          } catch (err) {
            setSaveStatus(
              "save_failed",
              err instanceof Error ? err.message : "Duplicate failed"
            );
          }
        }}
      >
        <Copy className="h-3.5 w-3.5" />
      </IconButton>

      <IconButton
        size="sm"
        label="Rotate +90°"
        disabled={selectedNode.locked}
        onClick={() => void rotateBy90()}
      >
        <RotateCw className="h-3.5 w-3.5" />
      </IconButton>

      <IconButton
        size="sm"
        label="Place on Floor"
        disabled={selectedNode.locked}
        onClick={() => void dropToFloor()}
      >
        <ArrowDownToLine className="h-3.5 w-3.5" />
      </IconButton>

      {isWall && (
        <IconButton
          size="sm"
          label="Wall Openings & Parameters"
          onClick={() => {
            setRightTab("inspector");
            if (!rightPanelOpen) toggleRightPanel();
          }}
        >
          <BrickWall className="h-3.5 w-3.5 text-stark-accent" />
        </IconButton>
      )}

      {isFurnitureOrMesh && (
        <IconButton
          size="sm"
          label="Materials & Appearance"
          onClick={() => {
            setLeftTab("materials");
            setLeftPanelOpen(true);
          }}
        >
          <Palette className="h-3.5 w-3.5 text-stark-accent" />
        </IconButton>
      )}

      <IconButton
        size="sm"
        label={selectedNode.visible ? "Hide Object" : "Show Object"}
        active={!selectedNode.visible}
        onClick={async () => {
          setSaveStatus("saving");
          try {
            await updateNodeMutation.mutateAsync({
              nodeId: selectedNode.id,
              input: { visible: !selectedNode.visible },
            });
            setSaveStatus("saved");
          } catch (err) {
            setSaveStatus(
              "save_failed",
              err instanceof Error ? err.message : "Failed to toggle visibility"
            );
          }
        }}
      >
        {selectedNode.visible ? (
          <Eye className="h-3.5 w-3.5" />
        ) : (
          <EyeOff className="h-3.5 w-3.5 text-stark-warn" />
        )}
      </IconButton>

      <IconButton
        size="sm"
        label={selectedNode.locked ? "Unlock" : "Lock"}
        active={selectedNode.locked}
        onClick={async () => {
          setSaveStatus("saving");
          try {
            await updateNodeMutation.mutateAsync({
              nodeId: selectedNode.id,
              input: { locked: !selectedNode.locked },
            });
            setSaveStatus("saved");
          } catch (err) {
            setSaveStatus(
              "save_failed",
              err instanceof Error ? err.message : "Failed to toggle lock"
            );
          }
        }}
      >
        {selectedNode.locked ? (
          <Lock className="h-3.5 w-3.5 text-amber-600 dark:text-amber-300" />
        ) : (
          <Unlock className="h-3.5 w-3.5" />
        )}
      </IconButton>

      {selectedNode.nodeType === "group" && (
        <IconButton
          size="sm"
          label="Ungroup (Ctrl/Cmd+Shift+G)"
          disabled={selectedNode.locked || ungroupNodeMutation.isPending}
          onClick={async () => {
            setSaveStatus("saving");
            try {
              await ungroupNodeMutation.mutateAsync(selectedNode.id);
              setSelectedNodeId(null);
              setSaveStatus("saved");
            } catch (err) {
              setSaveStatus(
                "save_failed",
                err instanceof Error ? err.message : "Ungroup failed"
              );
            }
          }}
        >
          <FolderMinus className="h-3.5 w-3.5" />
        </IconButton>
      )}

      <IconButton
        size="sm"
        label="Delete"
        disabled={selectedNode.locked}
        onClick={async () => {
          setSaveStatus("saving");
          try {
            await deleteNodeMutation.mutateAsync(selectedNode.id);
            setSelectedNodeId(null);
            setSaveStatus("saved");
          } catch (err) {
            setSaveStatus(
              "save_failed",
              err instanceof Error ? err.message : "Delete failed"
            );
          }
        }}
        className="hover:text-stark-fault"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </IconButton>

      <Popover
        align="right"
        trigger={({ toggle }) => (
          <IconButton size="sm" label="More Object Actions" onClick={toggle}>
            <MoreHorizontal className="h-3.5 w-3.5" />
          </IconButton>
        )}
      >
        {(close) => (
          <div className="w-48 space-y-0.5 p-1 font-sans text-xs">
            <button
              type="button"
              onClick={() => {
                triggerCameraCommand("focus");
                close();
              }}
              className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
            >
              <Compass className="h-3.5 w-3.5 text-stark-accent" />
              <span>Focus Camera (F)</span>
            </button>
            {!selectedNode.locked && selectedNode.nodeType === "mesh" && (
              <button
                type="button"
                onClick={() => {
                  setReplaceTargetNodeId(selectedNode.id);
                  close();
                }}
                className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
              >
                <RefreshCw className="h-3.5 w-3.5 text-stark-accent" />
                <span>Replace Asset</span>
              </button>
            )}
            {!selectedNode.locked && (
              <>
                <button
                  type="button"
                  onClick={async () => {
                    close();
                    setSaveStatus("saving");
                    try {
                      const dims = getNodeDimensions(selectedNode);
                      const baseY = Number((dims.height * 0.5).toFixed(4));
                      await updateNodeMutation.mutateAsync({
                        nodeId: selectedNode.id,
                        input: {
                          transform: {
                            translation: { x: 0, y: baseY, z: 0 },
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
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Reset Transform</span>
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    close();
                    setClipboardSnapshots([selectedNode]);
                    setSaveStatus("saving");
                    try {
                      await deleteNodeMutation.mutateAsync(selectedNode.id);
                      setSelectedNodeId(null);
                      setSaveStatus("saved");
                    } catch {
                      setSaveStatus("save_failed", "Cut failed");
                    }
                  }}
                  className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
                >
                  <Scissors className="h-3.5 w-3.5" />
                  <span>Cut (Ctrl/Cmd+X)</span>
                </button>
              </>
            )}
            <button
              type="button"
              onClick={async () => {
                close();
                setSaveStatus("saving");
                try {
                  await updateNodeMutation.mutateAsync({
                    nodeId: selectedNode.id,
                    input: { visible: !selectedNode.visible },
                  });
                  setSaveStatus("saved");
                } catch (err) {
                  setSaveStatus(
                    "save_failed",
                    err instanceof Error ? err.message : "Failed to toggle visibility"
                  );
                }
              }}
              className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left text-stark-text hover:bg-stark-hover"
            >
              {selectedNode.visible ? (
                <EyeOff className="h-3.5 w-3.5" />
              ) : (
                <Eye className="h-3.5 w-3.5" />
              )}
              <span>{selectedNode.visible ? "Hide Object" : "Show Object"}</span>
            </button>
            <Divider className="my-1" />
            <button
              type="button"
              onClick={() => {
                setSaveAsAssetModalOpen(true);
                close();
              }}
              className="flex w-full items-center gap-2 rounded-starkSm px-2 py-1.5 text-left font-medium text-cyan-700 hover:bg-cyan-500/10 dark:text-cyan-300"
            >
              <BookmarkPlus className="h-3.5 w-3.5" />
              <span>Save to My Assets</span>
            </button>
          </div>
        )}
      </Popover>
    </div>
  );
}
