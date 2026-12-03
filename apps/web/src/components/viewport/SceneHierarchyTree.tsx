"use client";

import { useState, type FormEvent } from "react";
import type { SceneNode } from "@stark/scene-schema";
import {
  Box,
  Camera,
  Check,
  ChevronDown,
  ChevronRight,
  Crosshair,
  Eye,
  EyeOff,
  Folder,
  FolderPlus,
  Lock,
  MapPin,
  MoreHorizontal,
  Network,
  Sparkles,
  Unlock,
  X,
} from "lucide-react";

import {
  useCreateSceneGroupMutation,
  useCreateSceneMutation,
  useDeleteSceneNodeMutation,
  useDuplicateSceneNodeMutation,
  useGroupSceneNodesMutation,
  usePasteSceneNodesMutation,
  useProjectScenesQuery,
  useUngroupSceneNodeMutation,
  useUpdateSceneMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import { nodeToPasteSnapshot } from "@/lib/api";
import { useWorkspaceStore } from "@/stores/workspace-store";

function NodeIcon({ type }: { type: SceneNode["nodeType"] }) {
  switch (type) {
    case "group":
      return <Folder className="h-3.5 w-3.5 text-stark-accent" />;
    case "point_cloud":
      return <Sparkles className="h-3.5 w-3.5 text-stark-ok" />;
    case "mesh":
      return <Box className="h-3.5 w-3.5 text-stark-accent" />;
    case "spatial_graph":
      return <Network className="h-3.5 w-3.5 text-stark-accent" />;
    case "gaussian_splat":
      return <Sparkles className="h-3.5 w-3.5 text-purple-400" />;
    case "camera":
      return <Camera className="h-3.5 w-3.5 text-stark-warn" />;
    case "annotation":
      return <MapPin className="h-3.5 w-3.5 text-stark-accent" />;
    default:
      return <Box className="h-3.5 w-3.5 text-stark-muted" />;
  }
}

interface ContextMenuState {
  node: SceneNode;
  x: number;
  y: number;
}

interface TreeBranchProps {
  projectId: string;
  parentId: string | null;
  depth: number;
  nodesByParent: Map<string | null, SceneNode[]>;
  allGroups: SceneNode[];
  onOpenContextMenu: (menu: ContextMenuState) => void;
  editingNodeId: string | null;
  setEditingNodeId: (id: string | null) => void;
  draftName: string;
  setDraftName: (name: string) => void;
}

function TreeBranch({
  projectId,
  parentId,
  depth,
  nodesByParent,
  allGroups,
  onOpenContextMenu,
  editingNodeId,
  setEditingNodeId,
  draftName,
  setDraftName,
}: TreeBranchProps) {
  const {
    selectedNodeId,
    selectedNodeIds,
    expandedNodeIds,
    setSelectedNodeId,
    toggleSelectNodeId,
    toggleNodeExpanded,
    triggerCameraCommand,
    setSaveStatus,
  } = useWorkspaceStore();

  const updateMutation = useUpdateSceneNodeMutation(projectId);
  const [dragOverId, setDragOverId] = useState<string | null>(null);

  const children = nodesByParent.get(parentId) ?? [];
  if (children.length === 0) return null;

  const handleRenameSubmit = async (e: FormEvent, nodeId: string) => {
    e.preventDefault();
    if (!draftName.trim()) return;
    setSaveStatus("saving");
    try {
      await updateMutation.mutateAsync({
        nodeId,
        input: { name: draftName.trim() },
      });
      setEditingNodeId(null);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Rename failed"
      );
    }
  };

  const handleRowDrop = async (targetNode: SceneNode, draggedId: string) => {
    setDragOverId(null);
    if (!draggedId || draggedId === targetNode.id) return;
    setSaveStatus("saving");
    try {
      if (targetNode.nodeType === "group") {
        await updateMutation.mutateAsync({
          nodeId: draggedId,
          input: { parentId: targetNode.id },
        });
      } else {
        await updateMutation.mutateAsync({
          nodeId: draggedId,
          input: {
            parentId: targetNode.parentId ?? null,
            clearParent: !targetNode.parentId,
            sortOrder: Math.max(0, (targetNode.sortOrder ?? 0) + 1),
          },
        });
      }
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Move failed"
      );
    }
  };

  return (
    <div className="space-y-0.5">
      {children.map((node) => {
        const nodeChildren = nodesByParent.get(node.id) ?? [];
        const hasChildren = nodeChildren.length > 0;
        const isExpanded = expandedNodeIds[node.id] !== false;
        const isSelected =
          selectedNodeId === node.id || selectedNodeIds.includes(node.id);
        const isEditing = editingNodeId === node.id;

        const eligibleGroups = allGroups.filter((g) => g.id !== node.id);

        return (
          <div key={node.id}>
            <div
              draggable={!node.locked && !isEditing}
              onDragStart={(e) => {
                e.dataTransfer.setData("application/x-stark-scene-node", node.id);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragOver={(e) => {
                if (
                  e.dataTransfer.types.includes("application/x-stark-scene-node")
                ) {
                  e.preventDefault();
                  setDragOverId(node.id);
                }
              }}
              onDragLeave={() => {
                if (dragOverId === node.id) setDragOverId(null);
              }}
              onDrop={(e) => {
                const dragged = e.dataTransfer.getData(
                  "application/x-stark-scene-node"
                );
                if (dragged) {
                  e.preventDefault();
                  e.stopPropagation();
                  void handleRowDrop(node, dragged);
                }
              }}
              onContextMenu={(e) => {
                e.preventDefault();
                e.stopPropagation();
                if (!isSelected) setSelectedNodeId(node.id);
                onOpenContextMenu({
                  node,
                  x: e.clientX,
                  y: e.clientY,
                });
              }}
              onClick={(e) => {
                if (e.shiftKey || e.metaKey || e.ctrlKey) {
                  toggleSelectNodeId(node.id);
                } else {
                  setSelectedNodeId(node.id);
                }
              }}
              style={{ paddingLeft: `${8 + depth * 14}px` }}
              className={`group flex cursor-pointer items-center justify-between gap-1 border py-1 pr-1.5 font-mono text-[11px] transition-colors ${
                dragOverId === node.id
                  ? "border-cyan-400 bg-cyan-500/20 text-stark-text"
                  : isSelected
                    ? "border-stark-accent/60 bg-stark-accentMuted/30 text-stark-text"
                    : "border-transparent text-stark-muted hover:border-stark-border hover:bg-stark-panel hover:text-stark-text"
              }`}
            >
              <div className="flex min-w-0 flex-1 items-center gap-1.5">
                {hasChildren || node.nodeType === "group" ? (
                  <button
                    type="button"
                    aria-label={isExpanded ? "Collapse" : "Expand"}
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleNodeExpanded(node.id);
                    }}
                    className="p-0.5 text-stark-dim hover:text-stark-text"
                  >
                    {isExpanded ? (
                      <ChevronDown className="h-3 w-3" />
                    ) : (
                      <ChevronRight className="h-3 w-3" />
                    )}
                  </button>
                ) : (
                  <span className="w-4 shrink-0" />
                )}

                <NodeIcon type={node.nodeType} />

                {isEditing ? (
                  <form
                    onSubmit={(e) => void handleRenameSubmit(e, node.id)}
                    onClick={(e) => e.stopPropagation()}
                    className="flex min-w-0 flex-1 items-center gap-1"
                  >
                    <input
                      type="text"
                      autoFocus
                      value={draftName}
                      onChange={(e) => setDraftName(e.target.value)}
                      className="min-w-0 flex-1 border border-stark-accent bg-stark-surface px-1 py-0.5 text-[11px] text-stark-text focus:outline-none"
                    />
                    <button type="submit" className="text-stark-ok">
                      <Check className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingNodeId(null)}
                      className="text-stark-dim"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </form>
                ) : (
                  <div className="flex min-w-0 flex-1 items-center gap-1.5">
                    <span
                      className={`truncate ${
                        !node.visible ? "opacity-45 line-through" : ""
                      }`}
                      title={node.name}
                    >
                      {node.name}
                    </span>
                    {typeof node.metadata?.predictedCategory === "string" && (
                      <span
                        className={`shrink-0 border px-1 text-[9px] ${
                          node.metadata?.manuallyCorrected
                            ? "border-stark-ok/50 text-stark-ok"
                            : "border-stark-warn/50 text-stark-warn"
                        }`}
                      >
                        {node.metadata.predictedCategory}
                        {!node.metadata?.manuallyCorrected &&
                        typeof node.metadata?.confidence === "number"
                          ? ` ${Math.round(node.metadata.confidence * 100)}%`
                          : ""}
                      </span>
                    )}
                  </div>
                )}
              </div>

              {!isEditing && (
                <div className="flex shrink-0 items-center gap-0.5">
                  <button
                    type="button"
                    title="Focus camera on node (F)"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedNodeId(node.id);
                      triggerCameraCommand("focus");
                    }}
                    className="hidden p-0.5 text-stark-dim hover:text-stark-accent group-hover:inline-flex"
                  >
                    <Crosshair className="h-3 w-3" />
                  </button>

                  <button
                    type="button"
                    title="Node actions (Rename, Reorder, Delete)"
                    aria-label={`Actions for ${node.name}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenContextMenu({ node, x: e.clientX, y: e.clientY });
                    }}
                    className="hidden p-0.5 text-stark-dim hover:text-stark-text group-hover:inline-flex"
                  >
                    <MoreHorizontal className="h-3 w-3" />
                  </button>

                  <button
                    type="button"
                    title={node.locked ? "Unlock node" : "Lock node"}
                    onClick={(e) => {
                      e.stopPropagation();
                      void updateMutation.mutateAsync({
                        nodeId: node.id,
                        input: { locked: !node.locked },
                      });
                    }}
                    className={`p-0.5 ${
                      node.locked
                        ? "text-stark-warn"
                        : "text-stark-dim opacity-0 hover:text-stark-text group-hover:opacity-100"
                    }`}
                  >
                    {node.locked ? (
                      <Lock className="h-3 w-3" />
                    ) : (
                      <Unlock className="h-3 w-3" />
                    )}
                  </button>

                  <button
                    type="button"
                    title={node.visible ? "Hide node" : "Show node"}
                    aria-label={
                      node.visible ? `Hide ${node.name}` : `Show ${node.name}`
                    }
                    onClick={(e) => {
                      e.stopPropagation();
                      void updateMutation.mutateAsync({
                        nodeId: node.id,
                        input: { visible: !node.visible },
                      });
                    }}
                    className={`p-0.5 ${
                      node.visible
                        ? "text-stark-muted hover:text-stark-text"
                        : "text-stark-dim hover:text-stark-accent"
                    }`}
                  >
                    {node.visible ? (
                      <Eye className="h-3.5 w-3.5" />
                    ) : (
                      <EyeOff className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>
              )}
            </div>

            {isSelected &&
              selectedNodeIds.length <= 1 &&
              eligibleGroups.length > 0 &&
              !isEditing && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  style={{ paddingLeft: `${24 + depth * 14}px` }}
                  className="flex items-center gap-1.5 py-0.5 pr-1 font-mono text-[10px] text-stark-dim"
                >
                  <span>Parent:</span>
                  <select
                    aria-label={`Move ${node.name} to group`}
                    disabled={node.locked}
                    value={node.parentId ?? ""}
                    onChange={(e) => {
                      const parentVal = e.target.value || null;
                      void updateMutation.mutateAsync({
                        nodeId: node.id,
                        input: {
                          parentId: parentVal,
                          clearParent: !parentVal,
                        },
                      });
                    }}
                    className="min-w-0 flex-1 border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                  >
                    <option value="">Scene Root</option>
                    {eligibleGroups.map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

            {(hasChildren || node.nodeType === "group") && isExpanded && (
              <TreeBranch
                projectId={projectId}
                parentId={node.id}
                depth={depth + 1}
                nodesByParent={nodesByParent}
                allGroups={allGroups}
                onOpenContextMenu={onOpenContextMenu}
                editingNodeId={editingNodeId}
                setEditingNodeId={setEditingNodeId}
                draftName={draftName}
                setDraftName={setDraftName}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

export function SceneHierarchyTree({
  projectId,
  sceneName,
  nodes,
}: {
  projectId: string;
  sceneName: string;
  nodes: SceneNode[];
}) {
  const {
    selectedNodeIds,
    clipboardNodeIds,
    clipboardSnapshots,
    selectAllNodes,
    invertSelectedNodes,
    setSelectedNodeId,
    setClipboardSnapshots,
    triggerCameraCommand,
  } = useWorkspaceStore();

  const createGroupMutation = useCreateSceneGroupMutation(projectId);
  const groupNodesMutation = useGroupSceneNodesMutation(projectId);
  const ungroupNodeMutation = useUngroupSceneNodeMutation(projectId);
  const scenesQuery = useProjectScenesQuery(projectId);
  const createSceneMutation = useCreateSceneMutation(projectId);
  const updateSceneMutation = useUpdateSceneMutation(projectId);
  const [newSceneOpen, setNewSceneOpen] = useState(false);
  const [newSceneTitle, setNewSceneTitle] = useState("");
  const duplicateMutation = useDuplicateSceneNodeMutation(projectId);
  const pasteMutation = usePasteSceneNodesMutation(projectId);
  const updateMutation = useUpdateSceneNodeMutation(projectId);
  const deleteMutation = useDeleteSceneNodeMutation(projectId);

  const [creatingGroup, setCreatingGroup] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [searchFilter, setSearchFilter] = useState("");
  const [ctxMenu, setCtxMenu] = useState<ContextMenuState | null>(null);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [draftName, setDraftName] = useState("");

  const sortedNodes = [...nodes].sort(
    (a, b) => (a.sortOrder ?? 0) - (b.sortOrder ?? 0)
  );
  const normalizedQuery = searchFilter.trim().toLowerCase();
  const visibleNodeSet = (() => {
    if (!normalizedQuery) return null;
    const byId = new Map(sortedNodes.map((n) => [n.id, n]));
    const matched = new Set<string>();
    for (const n of sortedNodes) {
      if (
        n.name.toLowerCase().includes(normalizedQuery) ||
        n.nodeType.toLowerCase().includes(normalizedQuery) ||
        (typeof n.metadata?.librarySlug === "string" &&
          n.metadata.librarySlug.toLowerCase().includes(normalizedQuery))
      ) {
        let cur: SceneNode | undefined = n;
        while (cur) {
          matched.add(cur.id);
          cur = cur.parentId ? byId.get(cur.parentId) : undefined;
        }
      }
    }
    return matched;
  })();
  const displayNodes = visibleNodeSet
    ? sortedNodes.filter((n) => visibleNodeSet.has(n.id))
    : sortedNodes;
  const nodesByParent = new Map<string | null, SceneNode[]>();
  for (const node of displayNodes) {
    const key = node.parentId ?? null;
    const arr = nodesByParent.get(key) ?? [];
    arr.push(node);
    nodesByParent.set(key, arr);
  }
  const allGroups = sortedNodes.filter((n) => n.nodeType === "group");
  const selectableIds = sortedNodes
    .filter((n) => n.nodeType !== "camera")
    .map((n) => n.id);

  const handleCreateGroup = async (e: FormEvent) => {
    e.preventDefault();
    if (!groupName.trim()) return;
    await createGroupMutation.mutateAsync({ name: groupName.trim() });
    setGroupName("");
    setCreatingGroup(false);
  };

  const scenes = scenesQuery.data?.items ?? [];

  return (
    <div
      className="relative space-y-2"
      onClick={() => {
        if (ctxMenu) setCtxMenu(null);
      }}
    >
      {/* Multi-Scene Switcher & Creator */}
      {scenes.length > 0 && (
        <div className="space-y-1 rounded-starkSm border border-stark-border bg-stark-canvas/60 p-1.5">
          <div className="flex items-center gap-1">
            <select
              aria-label="Active project scene"
              value={scenes.find((s) => s.name === sceneName)?.id ?? scenes[0]?.id ?? ""}
              onChange={(e) => {
                if (e.target.value) {
                  void updateSceneMutation.mutateAsync({
                    sceneId: e.target.value,
                    input: { setActive: true },
                  });
                }
              }}
              className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-panel px-1.5 py-1 text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
            >
              {scenes.map((sc) => (
                <option key={sc.id} value={sc.id}>
                  Scene: {sc.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              title="Create new scene in project"
              onClick={() => setNewSceneOpen((v) => !v)}
              className="rounded-starkSm border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] font-medium text-stark-accent hover:border-stark-accent"
            >
              + Scene
            </button>
          </div>
          {newSceneOpen && (
            <div className="flex items-center gap-1 pt-1">
              <input
                type="text"
                value={newSceneTitle}
                onChange={(e) => setNewSceneTitle(e.target.value)}
                placeholder="New scene name..."
                className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
              />
              <button
                type="button"
                disabled={!newSceneTitle.trim() || createSceneMutation.isPending}
                onClick={() => {
                  if (!newSceneTitle.trim()) return;
                  void createSceneMutation
                    .mutateAsync({ name: newSceneTitle.trim(), setActive: true })
                    .then(() => {
                      setNewSceneTitle("");
                      setNewSceneOpen(false);
                    });
                }}
                className="rounded-starkSm bg-stark-accentStrong px-2 py-0.5 text-[10px] font-medium text-white disabled:opacity-50"
              >
                Create
              </button>
            </div>
          )}
        </div>
      )}

      <div
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes("application/x-stark-scene-node")) {
            e.preventDefault();
          }
        }}
        onDrop={(e) => {
          const dragged = e.dataTransfer.getData("application/x-stark-scene-node");
          if (dragged) {
            e.preventDefault();
            void updateMutation.mutateAsync({
              nodeId: dragged,
              input: { clearParent: true },
            });
          }
        }}
        className="flex items-center justify-between border border-stark-border bg-stark-panel px-2.5 py-1.5 font-mono text-[11px]"
      >
        <span className="truncate font-semibold text-stark-text">
          {sceneName}
        </span>
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-stark-dim">{nodes.length}</span>
          <button
            type="button"
            title="New Group"
            onClick={() => setCreatingGroup((v) => !v)}
            className="text-stark-accent hover:text-stark-text"
          >
            <FolderPlus className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Hierarchy Search Filter */}
      {nodes.length > 0 && (
        <div className="flex items-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1">
          <input
            type="text"
            value={searchFilter}
            onChange={(e) => setSearchFilter(e.target.value)}
            placeholder="Search scene objects..."
            aria-label="Search scene hierarchy"
            className="min-w-0 flex-1 bg-transparent font-sans text-[11px] text-stark-text placeholder:text-stark-dim focus:outline-none"
          />
          {searchFilter && (
            <button
              type="button"
              onClick={() => setSearchFilter("")}
              aria-label="Clear scene search"
              className="text-stark-dim hover:text-stark-text"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
      )}

      {/* Multi-Select & Grouping Quick Bar */}
      {nodes.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 font-mono text-[9px]">
          <button
            type="button"
            onClick={() => selectAllNodes(selectableIds)}
            className="border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
          >
            Select All
          </button>
          <button
            type="button"
            onClick={() => invertSelectedNodes(selectableIds)}
            className="border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
          >
            Invert
          </button>
          {selectedNodeIds.length >= 2 && (
            <button
              type="button"
              onClick={() =>
                void groupNodesMutation.mutateAsync({
                  nodeIds: selectedNodeIds,
                  name: `Group (${selectedNodeIds.length})`,
                })
              }
              className="border border-stark-accent/60 bg-stark-accentMuted px-1.5 py-0.5 text-stark-accent"
            >
              Group ({selectedNodeIds.length})
            </button>
          )}
          <span className="ml-auto text-[9px] text-stark-dim">
            Shift/Ctrl: Multi
          </span>
        </div>
      )}

      {creatingGroup && (
        <form
          onSubmit={(e) => void handleCreateGroup(e)}
          className="flex items-center gap-1 border border-stark-accent/50 bg-stark-surface p-1.5 font-mono text-[11px]"
        >
          <input
            type="text"
            autoFocus
            placeholder="Group name..."
            value={groupName}
            onChange={(e) => setGroupName(e.target.value)}
            className="min-w-0 flex-1 bg-transparent px-1 text-stark-text focus:outline-none"
          />
          <button type="submit" className="text-stark-ok">
            <Check className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setCreatingGroup(false)}
            className="text-stark-dim"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </form>
      )}

      {nodes.length === 0 ? (
        <div className="border border-dashed border-stark-border p-3 text-center font-mono text-[11px] text-stark-dim">
          Scene graph is empty. Drag an element from the Elements tab or run a reconstruction.
        </div>
      ) : (
        <TreeBranch
          projectId={projectId}
          parentId={null}
          depth={0}
          nodesByParent={nodesByParent}
          allGroups={allGroups}
          onOpenContextMenu={setCtxMenu}
          editingNodeId={editingNodeId}
          setEditingNodeId={setEditingNodeId}
          draftName={draftName}
          setDraftName={setDraftName}
        />
      )}

      {/* Scene Hierarchy Right-Click Context Menu */}
      {ctxMenu && (
        <div
          onClick={(e) => e.stopPropagation()}
          style={{
            position: "fixed",
            left: `${ctxMenu.x}px`,
            top: `${ctxMenu.y}px`,
          }}
          className="z-50 w-40 border border-stark-borderStrong bg-stark-panel py-1 font-mono text-[11px] shadow-2xl"
        >
          <button
            type="button"
            onClick={() => {
              const target = ctxMenu.node;
              setCtxMenu(null);
              void duplicateMutation.mutateAsync({ nodeId: target.id });
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
          >
            Duplicate
          </button>
          <button
            type="button"
            onClick={() => {
              const target = ctxMenu.node;
              const ids = selectedNodeIds.includes(target.id)
                ? selectedNodeIds
                : [target.id];
              setClipboardSnapshots(nodes.filter((n) => ids.includes(n.id)));
              setCtxMenu(null);
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
          >
            Copy
          </button>
          {!ctxMenu.node.locked && (
            <button
              type="button"
              onClick={async () => {
                const target = ctxMenu.node;
                const ids = selectedNodeIds.includes(target.id)
                  ? selectedNodeIds
                  : [target.id];
                const snaps = nodes.filter((n) => ids.includes(n.id) && !n.locked);
                setCtxMenu(null);
                if (snaps.length > 0) {
                  setClipboardSnapshots(snaps);
                  await Promise.all(
                    snaps.map((s) => deleteMutation.mutateAsync(s.id))
                  );
                  setSelectedNodeId(null);
                }
              }}
              className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
            >
              Cut
            </button>
          )}
          {(clipboardSnapshots.length > 0 || clipboardNodeIds.length > 0) && (
            <button
              type="button"
              onClick={() => {
                setCtxMenu(null);
                if (clipboardSnapshots.length > 0) {
                  void pasteMutation.mutateAsync({
                    items: clipboardSnapshots.map(nodeToPasteSnapshot),
                  });
                } else {
                  for (const cid of clipboardNodeIds) {
                    void duplicateMutation.mutateAsync({ nodeId: cid });
                  }
                }
              }}
              className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
            >
              Paste
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setEditingNodeId(ctxMenu.node.id);
              setDraftName(ctxMenu.node.name);
              setCtxMenu(null);
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
          >
            Rename
          </button>
          {!ctxMenu.node.locked && (() => {
            const siblings = nodesByParent.get(ctxMenu.node.parentId ?? null) ?? [];
            const idx = siblings.findIndex((s) => s.id === ctxMenu.node.id);
            const swapSibling = async (delta: -1 | 1) => {
              const targetIdx = idx + delta;
              if (idx < 0 || targetIdx < 0 || targetIdx >= siblings.length) return;
              const current = siblings[idx];
              const neighbor = siblings[targetIdx];
              const curOrder = current.sortOrder ?? idx;
              const neiOrder = neighbor.sortOrder ?? targetIdx;
              const newCur = curOrder === neiOrder ? targetIdx : neiOrder;
              const newNei = curOrder === neiOrder ? idx : curOrder;
              await updateMutation.mutateAsync({
                nodeId: current.id,
                input: { sortOrder: newCur },
              });
              await updateMutation.mutateAsync({
                nodeId: neighbor.id,
                input: { sortOrder: newNei },
              });
            };
            return (
              <>
                {idx > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setCtxMenu(null);
                      void swapSibling(-1);
                    }}
                    className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
                  >
                    Move Up
                  </button>
                )}
                {idx >= 0 && idx < siblings.length - 1 && (
                  <button
                    type="button"
                    onClick={() => {
                      setCtxMenu(null);
                      void swapSibling(1);
                    }}
                    className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
                  >
                    Move Down
                  </button>
                )}
              </>
            );
          })()}
          {selectedNodeIds.length >= 2 && (
            <button
              type="button"
              onClick={() => {
                setCtxMenu(null);
                void groupNodesMutation.mutateAsync({
                  nodeIds: selectedNodeIds,
                  name: `Group (${selectedNodeIds.length})`,
                });
              }}
              className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
            >
              Group Selected
            </button>
          )}
          {ctxMenu.node.nodeType === "group" && (
            <button
              type="button"
              onClick={() => {
                const gid = ctxMenu.node.id;
                setCtxMenu(null);
                void ungroupNodeMutation.mutateAsync(gid);
              }}
              className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
            >
              Ungroup
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              const target = ctxMenu.node;
              setCtxMenu(null);
              void updateMutation.mutateAsync({
                nodeId: target.id,
                input: { visible: !target.visible },
              });
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
          >
            {ctxMenu.node.visible ? "Hide" : "Show"}
          </button>
          <button
            type="button"
            onClick={() => {
              const target = ctxMenu.node;
              setCtxMenu(null);
              void updateMutation.mutateAsync({
                nodeId: target.id,
                input: { locked: !target.locked },
              });
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
          >
            {ctxMenu.node.locked ? "Unlock" : "Lock"}
          </button>
          <button
            type="button"
            onClick={() => {
              const nid = ctxMenu.node.id;
              setCtxMenu(null);
              setSelectedNodeId(nid);
              triggerCameraCommand("focus");
            }}
            className="block w-full px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
          >
            Focus (F)
          </button>
          {!ctxMenu.node.locked && (
            <button
              type="button"
              onClick={() => {
                const nid = ctxMenu.node.id;
                setCtxMenu(null);
                void deleteMutation.mutateAsync(nid);
                if (selectedNodeIds.includes(nid)) setSelectedNodeId(null);
              }}
              className="block w-full border-t border-stark-border px-3 py-1 text-left text-stark-fault hover:bg-stark-fault/15"
            >
              Delete (Del)
            </button>
          )}
        </div>
      )}
    </div>
  );
}
