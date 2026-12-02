"use client";

import { useState, type FormEvent } from "react";
import type { CaptureSet } from "@stark/shared-types";
import { Check, FolderKanban, Pencil, Plus, Trash2, X } from "lucide-react";

import { Badge, Button } from "@/components/ui";
import {
  useCreateCaptureSetMutation,
  useDeleteCaptureSetMutation,
  useUpdateCaptureSetMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

function coverageTone(
  level: CaptureSet["coverageStatus"]["level"]
): "ok" | "warn" | "fault" | "neutral" {
  if (level === "good" || level === "moderate") return "ok";
  if (level === "minimal") return "warn";
  if (level === "insufficient") return "fault";
  return "neutral";
}

export function CaptureSetManager({
  projectId,
  captureSets,
}: {
  projectId: string;
  captureSets: CaptureSet[];
}) {
  const {
    activeCaptureSetId,
    selectedAssetIds,
    setActiveCaptureSetId,
    setCenterTab,
  } = useWorkspaceStore();

  const createMutation = useCreateCaptureSetMutation(projectId);
  const updateMutation = useUpdateCaptureSetMutation(projectId);
  const deleteMutation = useDeleteCaptureSetMutation(projectId);

  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    const created = await createMutation.mutateAsync({
      name: newName.trim(),
      assetIds: selectedAssetIds,
    });
    setNewName("");
    setCreating(false);
    setActiveCaptureSetId(created.id);
    setCenterTab("gallery");
  };

  const handleSaveRename = async (captureSetId: string) => {
    if (!editName.trim()) return;
    await updateMutation.mutateAsync({
      captureSetId,
      name: editName.trim(),
    });
    setEditingId(null);
  };

  return (
    <div className="space-y-2 border-t border-stark-border pt-3">
      <div className="flex items-center justify-between font-mono text-[10px]">
        <span className="flex items-center gap-1.5 uppercase tracking-wider text-stark-muted">
          <FolderKanban className="h-3.5 w-3.5 text-stark-accent" />
          <span>CAPTURE SETS ({captureSets.length})</span>
        </span>
        <button
          type="button"
          onClick={() => setCreating((v) => !v)}
          className="flex items-center gap-1 border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-accent hover:border-stark-accent"
        >
          <Plus className="h-3 w-3" />
          <span>NEW</span>
        </button>
      </div>

      {creating && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="space-y-2 border border-stark-borderStrong bg-stark-panel p-2"
        >
          <input
            type="text"
            required
            autoFocus
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="e.g. Exterior Orbit Pass 1"
            className="w-full border border-stark-border bg-stark-surface px-2 py-1 font-mono text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
          />
          <div className="flex items-center justify-between gap-1">
            <span className="font-mono text-[9px] text-stark-dim">
              {selectedAssetIds.length > 0
                ? `Includes ${selectedAssetIds.length} selected`
                : "Empty set"}
            </span>
            <div className="flex gap-1">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setCreating(false)}
              >
                <X className="h-3 w-3" />
              </Button>
              <Button
                type="submit"
                size="sm"
                variant="primary"
                disabled={createMutation.isPending}
              >
                Create
              </Button>
            </div>
          </div>
        </form>
      )}

      {captureSets.length === 0 ? (
        <div className="border border-dashed border-stark-border p-2.5 text-center font-mono text-[10px] text-stark-dim">
          No capture sets defined. Group related photographs for reconstruction.
        </div>
      ) : (
        <div className="space-y-1.5">
          {captureSets.map((cs) => {
            const isActive = activeCaptureSetId === cs.id;
            const isEditing = editingId === cs.id;

            return (
              <div
                key={cs.id}
                className={`border p-2 font-mono text-[11px] transition-colors ${
                  isActive
                    ? "border-stark-accent/60 bg-stark-accentMuted/20"
                    : "border-stark-border bg-stark-panel/80 hover:border-stark-borderStrong"
                }`}
              >
                {isEditing ? (
                  <div className="flex items-center gap-1">
                    <input
                      type="text"
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className="min-w-0 flex-1 border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => void handleSaveRename(cs.id)}
                      className="p-1 text-stark-ok"
                    >
                      <Check className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="p-1 text-stark-dim"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <div className="flex items-start justify-between gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setActiveCaptureSetId(isActive ? null : cs.id);
                        setCenterTab("gallery");
                      }}
                      className="min-w-0 flex-1 text-left"
                    >
                      <div className="truncate font-medium text-stark-text">
                        {cs.name}
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5">
                        <Badge tone={coverageTone(cs.coverageStatus.level)}>
                          {cs.coverageStatus.level}
                        </Badge>
                        <span className="text-[10px] text-stark-dim">
                          {cs.coverageStatus.totalImages} img
                        </span>
                      </div>
                    </button>

                    <div className="flex shrink-0 items-center gap-0.5">
                      <button
                        type="button"
                        title="Rename capture set"
                        onClick={() => {
                          setEditingId(cs.id);
                          setEditName(cs.name);
                        }}
                        className="p-1 text-stark-dim hover:text-stark-text"
                      >
                        <Pencil className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        title="Delete capture set"
                        disabled={deleteMutation.isPending}
                        onClick={() => {
                          if (isActive) setActiveCaptureSetId(null);
                          void deleteMutation.mutateAsync(cs.id);
                        }}
                        className="p-1 text-stark-dim hover:text-stark-fault"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
