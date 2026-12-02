"use client";

import { useState, type FormEvent } from "react";
import { BookmarkPlus, X } from "lucide-react";

import { Button, Spinner } from "@/components/ui";
import type { TemplateCategoryId } from "@/lib/api";
import { useSaveAsTemplateMutation } from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function SaveAsTemplateModal({
  projectId,
  hasGroupSelected,
}: {
  projectId: string;
  hasGroupSelected: boolean;
}) {
  const {
    saveTemplateModalOpen,
    setSaveTemplateModalOpen,
    selectedNodeId,
    selectedNodeIds,
    setLeftTab,
  } = useWorkspaceStore();

  const saveMutation = useSaveAsTemplateMutation(projectId);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState<TemplateCategoryId>("interior");
  const [scope, setScope] = useState<"scene" | "group" | "selection">("scene");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!saveTemplateModalOpen) return null;

  const activeIds =
    selectedNodeIds.length > 0
      ? selectedNodeIds
      : selectedNodeId
        ? [selectedNodeId]
        : [];

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!name.trim()) {
      setErrorMsg("Template name is required.");
      return;
    }
    try {
      await saveMutation.mutateAsync({
        name: name.trim(),
        description: description.trim(),
        category,
        scope,
        nodeIds: scope === "scene" ? [] : activeIds,
      });
      setName("");
      setDescription("");
      setSaveTemplateModalOpen(false);
      setLeftTab("templates");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to save template."
      );
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-md border border-stark-borderStrong bg-stark-panel shadow-2xl">
        <header className="flex items-center justify-between border-b border-stark-border bg-stark-surface px-4 py-3">
          <div className="flex items-center gap-2 font-mono text-xs font-semibold uppercase tracking-wider text-stark-text">
            <BookmarkPlus className="h-4 w-4 text-stark-accent" />
            <span>Save as Personal 3D Template</span>
          </div>
          <button
            type="button"
            onClick={() => setSaveTemplateModalOpen(false)}
            className="p-1 text-stark-muted hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 p-4 font-mono text-xs">
          {errorMsg && (
            <div className="border border-stark-fault/50 bg-stark-fault/10 px-2.5 py-1.5 text-[11px] text-stark-fault">
              {errorMsg}
            </div>
          )}

          <div className="space-y-1">
            <label className="block text-[10px] uppercase text-stark-muted">
              Template Scope
            </label>
            <div className="grid grid-cols-3 gap-1.5">
              <button
                type="button"
                onClick={() => setScope("scene")}
                className={`border py-1.5 text-[10px] uppercase ${
                  scope === "scene"
                    ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                    : "border-stark-border bg-stark-canvas text-stark-muted"
                }`}
              >
                Entire Scene
              </button>
              <button
                type="button"
                disabled={!hasGroupSelected}
                onClick={() => setScope("group")}
                className={`border py-1.5 text-[10px] uppercase disabled:opacity-35 ${
                  scope === "group"
                    ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                    : "border-stark-border bg-stark-canvas text-stark-muted"
                }`}
              >
                Selected Group
              </button>
              <button
                type="button"
                disabled={activeIds.length === 0}
                onClick={() => setScope("selection")}
                className={`border py-1.5 text-[10px] uppercase disabled:opacity-35 ${
                  scope === "selection"
                    ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                    : "border-stark-border bg-stark-canvas text-stark-muted"
                }`}
              >
                Selected ({activeIds.length})
              </button>
            </div>
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] uppercase text-stark-muted">
              Template Name *
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Custom Loft Living Kit"
              className="w-full border border-stark-border bg-stark-canvas px-2.5 py-1.5 text-stark-text focus:border-stark-accent focus:outline-none"
            />
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] uppercase text-stark-muted">
              Category
            </label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as TemplateCategoryId)}
              className="w-full border border-stark-border bg-stark-canvas px-2.5 py-1.5 text-stark-text focus:border-stark-accent focus:outline-none"
            >
              <option value="architecture">Architecture</option>
              <option value="interior">Interior Design</option>
              <option value="construction">Construction</option>
              <option value="outdoor">Outdoor</option>
              <option value="mechanical">Mechanical &amp; Industrial</option>
            </select>
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] uppercase text-stark-muted">
              Description
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe room dimensions, furniture kit, or layout intent..."
              className="w-full resize-none border border-stark-border bg-stark-canvas px-2.5 py-1.5 text-stark-text focus:border-stark-accent focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 border-t border-stark-border pt-3">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => setSaveTemplateModalOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={saveMutation.isPending}
            >
              {saveMutation.isPending ? <Spinner size="sm" /> : <BookmarkPlus className="h-3.5 w-3.5" />}
              <span>Save Template</span>
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
