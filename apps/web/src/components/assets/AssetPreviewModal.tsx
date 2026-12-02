"use client";

import type { Asset } from "@stark/shared-types";
import { ChevronLeft, ChevronRight, Trash2, X } from "lucide-react";

import { Badge, Button } from "@/components/ui";
import { resolveApiUrl } from "@/lib/api";
import { useDeleteAssetMutation } from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function AssetPreviewModal({
  projectId,
  assets,
}: {
  projectId: string;
  assets: Asset[];
}) {
  const {
    previewAssetId,
    setPreviewAssetId,
    setSelectedAssetId,
  } = useWorkspaceStore();
  const deleteMutation = useDeleteAssetMutation(projectId);

  if (!previewAssetId) return null;

  const index = assets.findIndex((a) => a.id === previewAssetId);
  if (index === -1) return null;

  const asset = assets[index];
  const fullUrl = resolveApiUrl(
    `/api/v1/projects/${projectId}/assets/${asset.id}/file`
  );

  const handleNavigate = (delta: number) => {
    const nextIdx = (index + delta + assets.length) % assets.length;
    const nextAsset = assets[nextIdx];
    setPreviewAssetId(nextAsset.id);
    setSelectedAssetId(nextAsset.id);
  };

  const handleDelete = async () => {
    await deleteMutation.mutateAsync(asset.id);
    setPreviewAssetId(null);
    setSelectedAssetId(null);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Preview ${asset.originalFilename}`}
      className="fixed inset-0 z-50 flex flex-col bg-black/90 backdrop-blur-sm"
    >
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-stark-border bg-stark-surface px-4 font-mono text-xs">
        <div className="flex min-w-0 items-center gap-3">
          <span className="truncate font-semibold text-stark-text">
            {asset.originalFilename}
          </span>
          <Badge tone="neutral">
            {asset.width}×{asset.height}
          </Badge>
          {asset.analysisReport && (
            <Badge
              tone={
                asset.analysisReport.qualityGrade === "good"
                  ? "ok"
                  : asset.analysisReport.qualityGrade === "fair"
                  ? "warn"
                  : "fault"
              }
            >
              QUALITY {asset.analysisReport.qualityScore}/100
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="danger"
            disabled={deleteMutation.isPending}
            onClick={() => void handleDelete()}
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>DELETE</span>
          </Button>
          <button
            type="button"
            aria-label="Close preview"
            onClick={() => setPreviewAssetId(null)}
            className="border border-stark-border p-1.5 text-stark-muted hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </header>

      <div className="relative flex min-h-0 flex-1 items-center justify-center p-6">
        {assets.length > 1 && (
          <button
            type="button"
            aria-label="Previous image"
            onClick={() => handleNavigate(-1)}
            className="absolute left-4 z-10 border border-stark-borderStrong bg-stark-panel/85 p-2 text-stark-text hover:border-stark-accent"
          >
            <ChevronLeft className="h-5 w-5" />
          </button>
        )}

        {fullUrl && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={fullUrl}
            alt={asset.originalFilename}
            className="max-h-full max-w-full border border-stark-border object-contain"
          />
        )}

        {assets.length > 1 && (
          <button
            type="button"
            aria-label="Next image"
            onClick={() => handleNavigate(1)}
            className="absolute right-4 z-10 border border-stark-borderStrong bg-stark-panel/85 p-2 text-stark-text hover:border-stark-accent"
          >
            <ChevronRight className="h-5 w-5" />
          </button>
        )}
      </div>

      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-stark-border bg-stark-surface px-4 py-2 font-mono text-[11px] text-stark-muted">
        <div>
          SHA-256: <span className="text-stark-dim">{asset.checksumSha256}</span>
        </div>
        <div>
          {index + 1} / {assets.length} ·{" "}
          {asset.orientationNormalized
            ? "ORIENTATION NORMALIZED"
            : "STANDARD ORIENTATION"}
        </div>
      </footer>
    </div>
  );
}
