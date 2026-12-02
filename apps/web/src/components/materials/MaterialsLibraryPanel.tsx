"use client";

import { useMemo, useState } from "react";
import {
  Check,
  Eye,
  Palette,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import { getMaterialThumbnailUrl, type MaterialItem } from "@/lib/api";
import {
  useApplyMaterialMutation,
  useMaterialsQuery,
  useProjectPalettesQuery,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function MaterialsLibraryPanel({ projectId }: { projectId: string }) {
  const {
    selectedNodeId,
    selectedNodeIds,
    nodeMaterialMeta,
    setPreviewMaterialId,
    setSaveStatus,
  } = useWorkspaceStore();

  const [category, setCategory] = useState<string>("all");
  const [searchInput, setSearchInput] = useState<string>("");
  const [targetSlot, setTargetSlot] = useState<string>("all");
  const [appliedFlashId, setAppliedFlashId] = useState<string | null>(null);

  const materialsQuery = useMaterialsQuery({
    category: category === "all" ? null : category,
    q: searchInput,
  });
  const palettesQuery = useProjectPalettesQuery(projectId);
  const applyMutation = useApplyMaterialMutation(projectId);

  const activeNodeIds = useMemo(() => {
    if (selectedNodeIds.length > 0) return selectedNodeIds;
    if (selectedNodeId) return [selectedNodeId];
    return [];
  }, [selectedNodeId, selectedNodeIds]);

  const singleSlots = useMemo(() => {
    if (activeNodeIds.length !== 1) return [];
    return nodeMaterialMeta[activeNodeIds[0]]?.slots ?? [];
  }, [activeNodeIds, nodeMaterialMeta]);

  const effectiveSlot =
    singleSlots.length > 1 && singleSlots.includes(targetSlot)
      ? targetSlot
      : "all";

  const handleApplyMaterial = async (
    mat: MaterialItem,
    slotOverride?: string
  ) => {
    if (activeNodeIds.length === 0) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: activeNodeIds,
        materialId: mat.id,
        slotName: slotOverride ?? effectiveSlot,
      });
      setSaveStatus("saved");
      setAppliedFlashId(mat.id);
      setTimeout(() => setAppliedFlashId(null), 1100);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to apply material"
      );
    }
  };

  const handleApplyQuickColor = async (hex: string) => {
    if (activeNodeIds.length === 0) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: activeNodeIds,
        slotName: effectiveSlot,
        overrides: {
          baseColorHex: hex,
          useTextures: false,
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to apply color"
      );
    }
  };

  const handleRestoreOriginal = async () => {
    if (activeNodeIds.length === 0) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: activeNodeIds,
        slotName: effectiveSlot,
        restoreOriginal: true,
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to restore material"
      );
    }
  };

  const categories = materialsQuery.data?.categories ?? [];
  const items = materialsQuery.data?.items ?? [];
  const palettes = palettesQuery.data?.palettes ?? [];

  return (
    <div className="flex h-full flex-col gap-2.5 font-sans text-xs">
      {/* Search Box */}
      <div className="relative">
        <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-stark-dim" />
        <input
          type="text"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search PBR materials (concrete, oak, glass)..."
          className="w-full rounded-starkSm border border-stark-border bg-stark-canvas py-1.5 pl-7 pr-7 text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
        />
        {searchInput && (
          <button
            type="button"
            onClick={() => setSearchInput("")}
            aria-label="Clear material search"
            className="absolute right-2 top-2 text-stark-dim hover:text-stark-text"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {/* Category Filter Strip */}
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

      {/* Selection & Slot Target Bar */}
      <div className="space-y-1.5 rounded-starkSm border border-stark-border bg-stark-panel p-2">
        <div className="flex items-center justify-between gap-1">
          <div className="flex items-center gap-1.5 text-[11px] text-stark-muted">
            <Palette className="h-3 w-3 text-stark-accent" />
            {activeNodeIds.length > 0 ? (
              <span className="text-stark-text">
                {activeNodeIds.length} object
                {activeNodeIds.length > 1 ? "s" : ""} selected
              </span>
            ) : (
              <span>Select or drag material onto 3D object</span>
            )}
          </div>
          {activeNodeIds.length > 0 && (
            <button
              type="button"
              onClick={() => void handleRestoreOriginal()}
              disabled={applyMutation.isPending}
              title="Restore Original Material"
              className="flex items-center gap-1 border border-stark-border px-1.5 py-0.5 font-mono text-[9px] uppercase text-stark-muted hover:border-stark-accent hover:text-stark-text disabled:opacity-40"
            >
              <RotateCcw className="h-2.5 w-2.5" />
              <span>Reset</span>
            </button>
          )}
        </div>

        {singleSlots.length > 1 && (
          <div className="flex items-center justify-between gap-1.5">
            <span className="font-mono text-[9px] uppercase text-stark-dim">
              Target Slot
            </span>
            <select
              value={effectiveSlot}
              onChange={(e) => setTargetSlot(e.target.value)}
              className="flex-1 border border-stark-border bg-stark-canvas px-1.5 py-0.5 font-mono text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
            >
              <option value="all">All Surfaces</option>
              {singleSlots.map((slot) => (
                <option key={slot} value={slot}>
                  {slot}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Saved Project Swatches Quick Strip */}
      {palettes.length > 0 && (
        <div className="border border-stark-border bg-stark-panel/70 p-2">
          <div className="mb-1 flex items-center justify-between font-mono text-[9px] uppercase tracking-wider text-stark-dim">
            <span>Quick Palettes</span>
            <span>{palettes[0]?.name}</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {palettes[0]?.colors.map((hex) => (
              <button
                key={hex}
                type="button"
                disabled={activeNodeIds.length === 0 || applyMutation.isPending}
                onClick={() => void handleApplyQuickColor(hex)}
                title={`Apply ${hex}`}
                style={{ backgroundColor: hex }}
                className="h-4 w-4 border border-stark-borderStrong transition-transform hover:scale-110 disabled:cursor-not-allowed disabled:opacity-40"
              />
            ))}
          </div>
        </div>
      )}

      {/* Material Grid */}
      <div className="min-h-0 flex-1 overflow-y-auto pr-0.5">
        {materialsQuery.isLoading ? (
          <div className="py-8 text-center font-mono text-[10px] text-stark-dim">
            Loading PBR material library...
          </div>
        ) : items.length === 0 ? (
          <div className="border border-stark-border bg-stark-panel p-4 text-center font-mono text-[10px] text-stark-dim">
            No materials matched &quot;{searchInput}&quot;.
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            {items.map((mat) => {
              const isFlashed = appliedFlashId === mat.id;
              return (
                <div
                  key={mat.id}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData(
                      "application/x-stark-material",
                      JSON.stringify({ materialId: mat.id, name: mat.name })
                    );
                    e.dataTransfer.effectAllowed = "copy";
                  }}
                  className="group flex flex-col border border-stark-border bg-stark-panel transition-colors hover:border-stark-accent"
                >
                  <div className="relative flex h-20 items-center justify-center bg-stark-canvas p-1.5">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={getMaterialThumbnailUrl(mat.id)}
                      alt={mat.name}
                      className="h-16 w-16 select-none object-contain"
                      draggable={false}
                    />
                    <button
                      type="button"
                      onClick={() => setPreviewMaterialId(mat.id)}
                      title={`Preview ${mat.name} in 3D`}
                      className="absolute right-1.5 top-1.5 border border-stark-border bg-stark-surface/90 p-1 text-stark-muted opacity-80 transition-opacity hover:border-stark-accent hover:text-stark-accent group-hover:opacity-100"
                    >
                      <Eye className="h-3 w-3" />
                    </button>
                    <span
                      style={{ backgroundColor: mat.baseColorHex }}
                      className="absolute bottom-1.5 left-1.5 h-2.5 w-2.5 border border-stark-borderStrong"
                    />
                  </div>

                  <div className="flex flex-1 flex-col justify-between gap-1.5 p-2">
                    <div>
                      <div className="truncate font-mono text-[10px] font-semibold text-stark-text">
                        {mat.name}
                      </div>
                      <div className="mt-0.5 flex items-center justify-between font-mono text-[9px] text-stark-dim">
                        <span className="uppercase">{mat.category}</span>
                        <span>R:{mat.roughness.toFixed(1)}</span>
                      </div>
                    </div>

                    <Button
                      type="button"
                      size="sm"
                      variant={isFlashed ? "primary" : "secondary"}
                      disabled={
                        activeNodeIds.length === 0 || applyMutation.isPending
                      }
                      onClick={() => void handleApplyMaterial(mat)}
                      className="w-full py-1 text-[9px]"
                    >
                      {isFlashed ? (
                        <>
                          <Check className="h-2.5 w-2.5" />
                          <span>Applied</span>
                        </>
                      ) : (
                        <>
                          <Sparkles className="h-2.5 w-2.5" />
                          <span>
                            Apply
                            {activeNodeIds.length > 1
                              ? ` (${activeNodeIds.length})`
                              : ""}
                          </span>
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-stark-border pt-1.5 font-mono text-[9px] text-stark-dim">
        <span>{materialsQuery.data?.total ?? 0} PBR Materials</span>
        <Badge tone="neutral">Drag &amp; Drop Ready</Badge>
      </div>
    </div>
  );
}
