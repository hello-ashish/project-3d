"use client";

import { useState } from "react";
import type { Asset, CaptureSet } from "@stark/shared-types";
import {
  AlertTriangle,
  ArrowDownAZ,
  ArrowUpAZ,
  Check,
  Eye,
  FolderPlus,
  Image as ImageIcon,
  Search,
  Trash2,
} from "lucide-react";

import { Badge, Button, Spinner } from "@/components/ui";
import { resolveApiUrl } from "@/lib/api";
import {
  useAddAssetsToCaptureSetMutation,
  useBatchDeleteAssetsMutation,
  useDeleteAssetMutation,
} from "@/lib/queries";
import {
  useWorkspaceStore,
  type AssetQualityFilter,
  type AssetSortField,
} from "@/stores/workspace-store";

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function qualityTone(grade?: string): "ok" | "warn" | "fault" | "neutral" {
  if (grade === "good") return "ok";
  if (grade === "fair") return "warn";
  if (grade === "poor") return "fault";
  return "neutral";
}

interface AssetGalleryProps {
  projectId: string;
  assets: Asset[];
  captureSets: CaptureSet[];
  isLoading: boolean;
}

export function AssetGallery({
  projectId,
  assets,
  captureSets,
  isLoading,
}: AssetGalleryProps) {
  const {
    selectedAssetId,
    selectedAssetIds,
    activeCaptureSetId,
    assetSearch,
    assetQualityFilter,
    assetSortBy,
    assetSortOrder,
    setSelectedAssetId,
    toggleMultiSelectAsset,
    setSelectedAssetIds,
    clearSelectedAssets,
    setPreviewAssetId,
    setActiveCaptureSetId,
    setAssetSearch,
    setAssetQualityFilter,
    setAssetSortBy,
    toggleAssetSortOrder,
  } = useWorkspaceStore();

  const deleteAssetMutation = useDeleteAssetMutation(projectId);
  const batchDeleteMutation = useBatchDeleteAssetsMutation(projectId);
  const addToSetMutation = useAddAssetsToCaptureSetMutation(projectId);
  const [targetSetId, setTargetSetId] = useState<string>("");

  const handleBatchDelete = async () => {
    if (selectedAssetIds.length === 0) return;
    await batchDeleteMutation.mutateAsync(selectedAssetIds);
    if (selectedAssetId && selectedAssetIds.includes(selectedAssetId)) {
      setSelectedAssetId(null);
    }
    clearSelectedAssets();
  };

  const handleAddSelectionToSet = async () => {
    if (!targetSetId || selectedAssetIds.length === 0) return;
    await addToSetMutation.mutateAsync({
      captureSetId: targetSetId,
      assetIds: selectedAssetIds,
    });
  };

  const allSelected =
    assets.length > 0 && assets.every((a) => selectedAssetIds.includes(a.id));

  return (
    <div className="flex h-full flex-col bg-stark-canvas">
      {/* Gallery Controls Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stark-border bg-stark-surface px-3 py-2">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative min-w-[180px] flex-1 max-w-xs">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stark-dim" />
            <input
              type="search"
              value={assetSearch}
              onChange={(e) => setAssetSearch(e.target.value)}
              placeholder="Filter images by filename..."
              className="w-full border border-stark-borderStrong bg-stark-panel py-1 pl-8 pr-2.5 font-mono text-[11px] text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by capture quality"
            value={assetQualityFilter}
            onChange={(e) =>
              setAssetQualityFilter(e.target.value as AssetQualityFilter)
            }
            className="border border-stark-borderStrong bg-stark-panel px-2 py-1 font-mono text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
          >
            <option value="all">All Quality</option>
            <option value="good">Good Only</option>
            <option value="issues">Warnings / Blurry</option>
          </select>

          <select
            aria-label="Filter by capture set"
            value={activeCaptureSetId ?? ""}
            onChange={(e) =>
              setActiveCaptureSetId(e.target.value ? e.target.value : null)
            }
            className="border border-stark-borderStrong bg-stark-panel px-2 py-1 font-mono text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
          >
            <option value="">All Project Images</option>
            {captureSets.map((cs) => (
              <option key={cs.id} value={cs.id}>
                Set: {cs.name} ({cs.assetIds.length})
              </option>
            ))}
          </select>

          <select
            aria-label="Sort assets"
            value={assetSortBy}
            onChange={(e) => setAssetSortBy(e.target.value as AssetSortField)}
            className="border border-stark-borderStrong bg-stark-panel px-2 py-1 font-mono text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
          >
            <option value="created_at">Upload Date</option>
            <option value="filename">Filename</option>
            <option value="file_size">File Size</option>
            <option value="sharpness">Sharpness</option>
            <option value="quality_score">Quality Score</option>
          </select>

          <Button size="sm" variant="secondary" onClick={toggleAssetSortOrder}>
            {assetSortOrder === "asc" ? (
              <ArrowUpAZ className="h-3.5 w-3.5" />
            ) : (
              <ArrowDownAZ className="h-3.5 w-3.5" />
            )}
          </Button>
        </div>

        {/* Multi-Selection Actions */}
        <div className="flex flex-wrap items-center gap-2">
          {assets.length > 0 && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                allSelected
                  ? clearSelectedAssets()
                  : setSelectedAssetIds(assets.map((a) => a.id))
              }
            >
              {allSelected ? "Deselect All" : "Select All"}
            </Button>
          )}

          {selectedAssetIds.length > 0 && (
            <>
              <Badge tone="accent">{selectedAssetIds.length} selected</Badge>
              {captureSets.length > 0 && (
                <div className="flex items-center gap-1">
                  <select
                    aria-label="Target capture set"
                    value={targetSetId}
                    onChange={(e) => setTargetSetId(e.target.value)}
                    className="border border-stark-borderStrong bg-stark-panel px-2 py-1 font-mono text-[10px] text-stark-text"
                  >
                    <option value="">Assign to set...</option>
                    {captureSets.map((cs) => (
                      <option key={cs.id} value={cs.id}>
                        {cs.name}
                      </option>
                    ))}
                  </select>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!targetSetId || addToSetMutation.isPending}
                    onClick={() => void handleAddSelectionToSet()}
                  >
                    <FolderPlus className="h-3 w-3" />
                    <span>Add</span>
                  </Button>
                </div>
              )}

              <Button
                size="sm"
                variant="danger"
                disabled={batchDeleteMutation.isPending}
                onClick={() => void handleBatchDelete()}
              >
                <Trash2 className="h-3 w-3" />
                <span>Delete Selected</span>
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Gallery Grid */}
      <div className="flex-1 overflow-y-auto p-4">
        {isLoading ? (
          <div className="flex h-full items-center justify-center gap-2 font-mono text-xs text-stark-muted">
            <Spinner size="sm" />
            <span>Loading asset gallery...</span>
          </div>
        ) : assets.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center border border-dashed border-stark-border p-8 text-center">
            <ImageIcon className="h-8 w-8 text-stark-dim" />
            <div className="mt-2 font-mono text-xs font-semibold uppercase tracking-wider text-stark-text">
              NO SOURCE IMAGES IN VIEW
            </div>
            <p className="mt-1 max-w-md text-xs text-stark-muted">
              Drag and drop JPG, JPEG, PNG, or WebP photographs into the left
              Assets panel to analyze quality and populate this gallery.
            </p>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
            {assets.map((asset) => {
              const isSelected = selectedAssetId === asset.id;
              const isChecked = selectedAssetIds.includes(asset.id);
              const thumbUrl = resolveApiUrl(
                `/api/v1/projects/${projectId}/assets/${asset.id}/thumbnail`
              );
              const report = asset.analysisReport;
              const hasWarnings = (report?.warnings.length ?? 0) > 0;

              return (
                <article
                  key={asset.id}
                  onClick={() => setSelectedAssetId(asset.id)}
                  onDoubleClick={() => setPreviewAssetId(asset.id)}
                  className={`group flex cursor-pointer flex-col border transition-colors ${
                    isSelected
                      ? "border-stark-accent bg-stark-elevated/80"
                      : "border-stark-border bg-stark-panel/90 hover:border-stark-borderStrong"
                  }`}
                >
                  <div className="relative aspect-[4/3] overflow-hidden border-b border-stark-border bg-stark-surface">
                    {thumbUrl && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={thumbUrl}
                        alt={asset.originalFilename}
                        className="h-full w-full object-cover"
                      />
                    )}

                    {/* Multi-select checkbox */}
                    <button
                      type="button"
                      aria-label={`Select ${asset.originalFilename}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleMultiSelectAsset(asset.id);
                      }}
                      className={`absolute left-2 top-2 flex h-5 w-5 items-center justify-center border transition-colors ${
                        isChecked
                          ? "border-stark-accent bg-stark-accent text-stark-canvas"
                          : "border-stark-borderStrong bg-stark-canvas/80 text-transparent hover:border-stark-accent"
                      }`}
                    >
                      <Check className="h-3 w-3 stroke-[3]" />
                    </button>

                    {/* Preview & Delete quick actions */}
                    <div className="absolute right-2 top-2 flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                      <button
                        type="button"
                        title="Preview full image"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedAssetId(asset.id);
                          setPreviewAssetId(asset.id);
                        }}
                        className="flex h-6 w-6 items-center justify-center border border-stark-borderStrong bg-stark-canvas/85 text-stark-text hover:border-stark-accent hover:text-stark-accent"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        title="Delete image"
                        disabled={deleteAssetMutation.isPending}
                        onClick={(e) => {
                          e.stopPropagation();
                          if (selectedAssetId === asset.id) {
                            setSelectedAssetId(null);
                          }
                          void deleteAssetMutation.mutateAsync(asset.id);
                        }}
                        className="flex h-6 w-6 items-center justify-center border border-stark-borderStrong bg-stark-canvas/85 text-stark-muted hover:border-stark-fault hover:text-stark-fault"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    <div className="absolute bottom-2 left-2 flex items-center gap-1">
                      <Badge tone={qualityTone(report?.qualityGrade)}>
                        {report ? `${report.qualityScore}/100` : asset.processingStatus}
                      </Badge>
                      {hasWarnings && (
                        <span
                          title={report?.warnings.join(" ")}
                          className="flex h-5 w-5 items-center justify-center border border-stark-warn/50 bg-stark-canvas/85 text-stark-warn"
                        >
                          <AlertTriangle className="h-3 w-3" />
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="p-2.5 font-mono">
                    <div
                      className="truncate text-[11px] font-medium text-stark-text"
                      title={asset.originalFilename}
                    >
                      {asset.originalFilename}
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[10px] text-stark-dim">
                      <span>
                        {asset.width && asset.height
                          ? `${asset.width}×${asset.height}`
                          : "—"}
                      </span>
                      <span>{formatFileSize(asset.fileSize)}</span>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
