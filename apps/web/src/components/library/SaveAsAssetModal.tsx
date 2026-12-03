"use client";

import { useState } from "react";
import type { SceneNode } from "@stark/scene-schema";
import { BookmarkPlus, Loader2, X } from "lucide-react";

import { useToast } from "@/components/ui";
import { useMyAssetsQuery, useSaveAsAssetMutation } from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface SaveAsAssetModalProps {
  projectId: string;
  nodes: SceneNode[];
}

const CATEGORIES = [
  "custom",
  "furniture",
  "architecture",
  "household",
  "machines",
  "vehicles",
  "nature",
  "shapes",
  "construction",
];

export function SaveAsAssetModal({ projectId, nodes }: SaveAsAssetModalProps) {
  const open = useWorkspaceStore((s) => s.saveAsAssetModalOpen);
  const setOpen = useWorkspaceStore((s) => s.setSaveAsAssetModalOpen);
  const setLeftPanelOpen = useWorkspaceStore((s) => s.setLeftPanelOpen);
  const setLeftTab = useWorkspaceStore((s) => s.setLeftTab);
  const selectedNodeId = useWorkspaceStore((s) => s.selectedNodeId);
  const selectedNodeIds = useWorkspaceStore((s) => s.selectedNodeIds);
  const toast = useToast();

  const effectiveIds =
    selectedNodeIds.length > 0
      ? selectedNodeIds
      : selectedNodeId
        ? [selectedNodeId]
        : [];
  const selectedNodes = nodes.filter((n) => effectiveIds.includes(n.id));
  const defaultName =
    selectedNodes.length === 1
      ? selectedNodes[0].name
      : selectedNodes.length > 1
        ? `${selectedNodes[0].name} Assembly`
        : "Saved Asset";

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("custom");
  const [folderId, setFolderId] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [convertToComponent, setConvertToComponent] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const myAssetsQuery = useMyAssetsQuery({});
  const saveMutation = useSaveAsAssetMutation(projectId);

  if (!open) return null;

  const folders = myAssetsQuery.data?.folders ?? [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (effectiveIds.length === 0) {
      setError("Select at least one scene object or group first.");
      return;
    }
    setError(null);
    const savedName = name.trim() || defaultName;
    try {
      await saveMutation.mutateAsync({
        nodeIds: effectiveIds,
        name: savedName,
        description: description.trim(),
        category,
        folderId: folderId || null,
        convertSelectionToComponent: convertToComponent,
        tags: tagsText
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
      });
      setName("");
      setDescription("");
      setTagsText("");
      setOpen(false);
      setLeftPanelOpen(true);
      setLeftTab("my_assets");
      toast.success("Saved to My Assets", `"${savedName}" is now reusable across projects.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save personal asset.");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 font-mono backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Save Selection as Personal Asset"
    >
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="w-full max-w-md border border-stark-borderStrong bg-stark-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-stark-border bg-stark-panel px-4 py-3">
          <div className="flex items-center gap-2">
            <BookmarkPlus className="h-4 w-4 text-stark-accent" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-stark-text">
              Save to My Assets
            </h2>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="text-stark-dim hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-4 text-xs">
          <div className="border border-stark-border bg-stark-panel px-2.5 py-2 text-[10px] text-stark-muted">
            Packaging{" "}
            <span className="font-semibold text-stark-text">
              {selectedNodes.length}
            </span>{" "}
            selected node{selectedNodes.length === 1 ? "" : "s"}{" "}
            {selectedNodes.length === 1 && selectedNodes[0].geometryType === "parametric"
              ? "(preserves editable parametric parameters)"
              : "(preserves geometry, materials & child hierarchy)"}
          </div>

          <label className="block space-y-1">
            <span className="block text-[9px] uppercase text-stark-dim">Asset Name</span>
            <input
              type="text"
              required
              value={name || defaultName}
              onChange={(e) => setName(e.target.value)}
              className="w-full border border-stark-borderStrong bg-stark-panel px-2.5 py-1.5 text-[11px] text-stark-text"
            />
          </label>

          <label className="block space-y-1">
            <span className="block text-[9px] uppercase text-stark-dim">Description</span>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional notes about materials or usage..."
              className="w-full border border-stark-borderStrong bg-stark-panel px-2.5 py-1.5 text-[11px] text-stark-text"
            />
          </label>

          <div className="grid grid-cols-2 gap-2.5">
            <label className="block space-y-1">
              <span className="block text-[9px] uppercase text-stark-dim">Category</span>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full border border-stark-borderStrong bg-stark-panel px-2 py-1.5 text-[11px] text-stark-text"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <span className="block text-[9px] uppercase text-stark-dim">Folder</span>
              <select
                value={folderId}
                onChange={(e) => setFolderId(e.target.value)}
                className="w-full border border-stark-borderStrong bg-stark-panel px-2 py-1.5 text-[11px] text-stark-text"
              >
                <option value="">Unfiled (Root)</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="block space-y-1">
            <span className="block text-[9px] uppercase text-stark-dim">
              Tags (comma separated)
            </span>
            <input
              type="text"
              value={tagsText}
              onChange={(e) => setTagsText(e.target.value)}
              placeholder="office, custom, walnut"
              className="w-full border border-stark-borderStrong bg-stark-panel px-2.5 py-1.5 text-[11px] text-stark-text"
            />
          </label>

          <label className="flex items-start gap-2 border border-stark-border bg-stark-panel px-2.5 py-2 text-[10px] text-stark-text">
            <input
              type="checkbox"
              checked={convertToComponent}
              onChange={(e) => setConvertToComponent(e.target.checked)}
              className="mt-0.5 accent-stark-accent"
            />
            <span>
              <strong className="block text-[10px] font-semibold">
                Convert selection into linked Component Instance
              </strong>
              <span className="text-[9px] text-stark-muted">
                Preserves hierarchy, materials, and provenance so Master Component edits propagate across instances.
              </span>
            </span>
          </label>

          {error && (
            <div className="border border-rose-500/40 bg-rose-950/30 p-2 text-[10px] text-rose-300">
              {error}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-stark-border bg-stark-panel px-4 py-2.5 text-[11px]">
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="border border-stark-border px-3 py-1 text-stark-muted hover:text-stark-text"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saveMutation.isPending}
            className="flex items-center gap-1.5 border border-stark-accent bg-stark-accentMuted px-3.5 py-1 font-medium text-stark-accent hover:bg-stark-accent/20 disabled:opacity-50"
          >
            {saveMutation.isPending ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Saving...
              </>
            ) : (
              "Save Asset"
            )}
          </button>
        </div>
      </form>
    </div>
  );
}
