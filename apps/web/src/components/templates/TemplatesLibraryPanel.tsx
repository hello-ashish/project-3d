"use client";

import { useState } from "react";
import {
  BookmarkPlus,
  Copy,
  Eye,
  LayoutTemplate,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import {
  getTemplateThumbnailUrl,
  type TemplateCategoryId,
  type TemplateSummaryItem,
} from "@/lib/api";
import {
  useDeletePersonalTemplateMutation,
  useDuplicateTemplateMutation,
  useInsertTemplateMutation,
  useTemplatesQuery,
  useUpdatePersonalTemplateMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function TemplatesLibraryPanel({ projectId }: { projectId: string }) {
  const { setPreviewTemplateId, setSaveTemplateModalOpen, setSaveStatus } =
    useWorkspaceStore();

  const [scope, setScope] = useState<"all" | "built_in" | "mine">("all");
  const [category, setCategory] = useState<string>("all");
  const [searchInput, setSearchInput] = useState<string>("");
  const [editingTpl, setEditingTpl] = useState<TemplateSummaryItem | null>(
    null
  );
  const [editName, setEditName] = useState<string>("");
  const [editCategory, setEditCategory] =
    useState<TemplateCategoryId>("interior");

  const templatesQuery = useTemplatesQuery({
    category: category === "all" ? null : category,
    scope,
    q: searchInput,
  });
  const insertMutation = useInsertTemplateMutation(projectId);
  const duplicateMutation = useDuplicateTemplateMutation();
  const updateMutation = useUpdatePersonalTemplateMutation();
  const deleteMutation = useDeletePersonalTemplateMutation();

  const handleQuickInsert = async (tpl: TemplateSummaryItem) => {
    setSaveStatus("saving");
    try {
      await insertMutation.mutateAsync({
        templateId: tpl.id,
        placementOrigin: { x: 0, y: 0, z: 0 },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Template insert failed"
      );
    }
  };

  const handleSaveRename = async () => {
    if (!editingTpl || !editName.trim()) return;
    await updateMutation.mutateAsync({
      templateId: editingTpl.id,
      name: editName.trim(),
      category: editCategory,
    });
    setEditingTpl(null);
  };

  const categories = templatesQuery.data?.categories ?? [];
  const items = templatesQuery.data?.items ?? [];

  return (
    <div className="flex h-full flex-col gap-2.5 font-sans text-xs">
      {/* Save Current Scene / Selection as Template CTA */}
      <div className="flex items-center justify-between gap-1.5 rounded-starkSm border border-stark-border bg-stark-panel p-2">
        <div className="flex items-center gap-1.5 text-[11px] font-medium text-stark-text">
          <LayoutTemplate className="h-3.5 w-3.5 text-stark-accent" />
          <span>3D Design Kits</span>
        </div>
        <Button
          type="button"
          size="sm"
          variant="primary"
          onClick={() => setSaveTemplateModalOpen(true)}
          className="px-2 py-1 text-[10px]"
        >
          <BookmarkPlus className="h-3 w-3" />
          <span>Save as Template</span>
        </Button>
      </div>

      {/* Scope Switch: All / Built-In / My Templates */}
      <div className="grid grid-cols-3 rounded-starkSm border border-stark-border bg-stark-canvas text-[10px] font-medium">
        {[
          { id: "all", label: "All Kits" },
          { id: "built_in", label: "Built-In" },
          { id: "mine", label: "My Templates" },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setScope(tab.id as "all" | "built_in" | "mine")}
            className={`py-1.5 transition-colors ${
              scope === tab.id
                ? "bg-stark-accent/20 font-semibold text-stark-accent"
                : "text-stark-muted hover:text-stark-text"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Search */}
      <div className="relative">
        <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-stark-dim" />
        <input
          type="text"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search living room, house, workshop..."
          className="w-full rounded-starkSm border border-stark-border bg-stark-canvas py-1.5 pl-7 pr-7 text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
        />
        {searchInput && (
          <button
            type="button"
            onClick={() => setSearchInput("")}
            aria-label="Clear template search"
            className="absolute right-2 top-2 text-stark-dim hover:text-stark-text"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {/* Category Filter Pills */}
      <div className="flex flex-wrap gap-1">
        <button
          type="button"
          onClick={() => setCategory("all")}
          className={`rounded-starkSm border px-2 py-0.5 text-[10px] font-medium transition-colors ${
            category === "all"
              ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
              : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
          }`}
        >
          All
        </button>
        {categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => setCategory(cat.id)}
            className={`rounded-starkSm border px-2 py-0.5 text-[10px] font-medium transition-colors ${
              category === cat.id
                ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
            }`}
          >
            {cat.name} ({cat.count})
          </button>
        ))}
      </div>

      {/* Inline Rename / Recategorize Bar for Personal Templates */}
      {editingTpl && (
        <div className="space-y-1.5 border border-stark-accent bg-stark-panel p-2">
          <div className="flex items-center justify-between font-mono text-[9px] uppercase text-stark-accent">
            <span>Edit Personal Template</span>
            <button
              type="button"
              onClick={() => setEditingTpl(null)}
              className="text-stark-muted hover:text-stark-text"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
          <input
            type="text"
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
            className="w-full border border-stark-border bg-stark-canvas px-1.5 py-1 text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
          />
          <div className="flex gap-1">
            <select
              value={editCategory}
              onChange={(e) =>
                setEditCategory(e.target.value as TemplateCategoryId)
              }
              className="flex-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px] text-stark-text"
            >
              <option value="architecture">Architecture</option>
              <option value="interior">Interior Design</option>
              <option value="construction">Construction</option>
              <option value="outdoor">Outdoor</option>
              <option value="mechanical">Mechanical &amp; Industrial</option>
            </select>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={updateMutation.isPending}
              onClick={() => void handleSaveRename()}
              className="px-2 py-1 text-[9px]"
            >
              Save
            </Button>
          </div>
        </div>
      )}

      {/* Template Cards */}
      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-0.5">
        {templatesQuery.isLoading ? (
          <div className="py-8 text-center font-mono text-[10px] text-stark-dim">
            Loading 3D templates...
          </div>
        ) : items.length === 0 ? (
          <div className="border border-stark-border bg-stark-panel p-4 text-center font-mono text-[10px] text-stark-dim">
            {scope === "mine"
              ? "No personal templates yet. Use 'Save as Template' to create one."
              : "No templates match your filters."}
          </div>
        ) : (
          items.map((tpl) => {
            const dims = tpl.dimensions;
            const dimLabel =
              dims?.width && dims?.length && dims?.height
                ? `${dims.width}×${dims.length}×${dims.height}m`
                : null;
            return (
              <div
                key={tpl.id}
                className="flex flex-col border border-stark-border bg-stark-panel transition-colors hover:border-stark-accent"
              >
                <div className="relative bg-stark-canvas">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={getTemplateThumbnailUrl(tpl.id)}
                    alt={tpl.name}
                    className="h-28 w-full object-cover"
                  />
                  <div className="absolute left-1.5 top-1.5 flex items-center gap-1">
                    <Badge tone={tpl.sourceKind === "user" ? "accent" : "neutral"}>
                      {tpl.sourceKind === "user" ? "My Kit" : tpl.category}
                    </Badge>
                    <Badge tone="neutral">{tpl.objectCount} obj</Badge>
                  </div>
                  <button
                    type="button"
                    onClick={() => setPreviewTemplateId(tpl.id)}
                    title={`Inspect & preview ${tpl.name}`}
                    className="absolute right-1.5 top-1.5 border border-stark-border bg-stark-surface/90 p-1 text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                  >
                    <Eye className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="space-y-1.5 p-2">
                  <div className="flex items-start justify-between gap-1">
                    <div className="font-mono text-[11px] font-semibold text-stark-text">
                      {tpl.name}
                    </div>
                    {dimLabel && (
                      <span className="shrink-0 font-mono text-[9px] text-stark-accent">
                        {dimLabel}
                      </span>
                    )}
                  </div>
                  <p className="line-clamp-2 font-mono text-[9px] leading-relaxed text-stark-dim">
                    {tpl.description}
                  </p>

                  <div className="flex items-center gap-1 pt-1">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => setPreviewTemplateId(tpl.id)}
                      className="flex-1 py-1 text-[9px]"
                    >
                      <Eye className="h-3 w-3" />
                      <span>Preview</span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      disabled={insertMutation.isPending}
                      onClick={() => void handleQuickInsert(tpl)}
                      className="flex-1 py-1 text-[9px]"
                    >
                      <Plus className="h-3 w-3" />
                      <span>Insert</span>
                    </Button>
                    <button
                      type="button"
                      title="Duplicate to My Templates"
                      disabled={duplicateMutation.isPending}
                      onClick={() => void duplicateMutation.mutateAsync(tpl.id)}
                      className="border border-stark-border p-1.5 text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                    >
                      <Copy className="h-3 w-3" />
                    </button>
                    {tpl.isOwner && (
                      <>
                        <button
                          type="button"
                          title="Rename / Recategorize"
                          onClick={() => {
                            setEditingTpl(tpl);
                            setEditName(tpl.name);
                            setEditCategory(
                              (tpl.category as TemplateCategoryId) || "interior"
                            );
                          }}
                          className="border border-stark-border p-1.5 text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          title="Delete Personal Template"
                          disabled={deleteMutation.isPending}
                          onClick={() => void deleteMutation.mutateAsync(tpl.id)}
                          className="border border-stark-border p-1.5 text-stark-muted hover:border-stark-fault hover:text-stark-fault"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="flex items-center justify-between border-t border-stark-border pt-1.5 font-mono text-[9px] text-stark-dim">
        <span>{templatesQuery.data?.total ?? 0} Editable 3D Kits</span>
        <span>All Objects Independent</span>
      </div>
    </div>
  );
}
