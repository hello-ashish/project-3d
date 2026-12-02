"use client";

import type { Asset, CaptureSet } from "@stark/shared-types";
import { AlertTriangle, Camera, Eye, Info, Trash2 } from "lucide-react";

import { Badge, Button } from "@/components/ui";
import { resolveApiUrl } from "@/lib/api";
import {
  useAddAssetsToCaptureSetMutation,
  useDeleteAssetMutation,
  useRemoveAssetsFromCaptureSetMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function AssetInspectorSection({
  projectId,
  asset,
  captureSets,
}: {
  projectId: string;
  asset: Asset;
  captureSets: CaptureSet[];
}) {
  const { setPreviewAssetId, setSelectedAssetId } = useWorkspaceStore();
  const deleteMutation = useDeleteAssetMutation(projectId);
  const addToSetMutation = useAddAssetsToCaptureSetMutation(projectId);
  const removeFromSetMutation = useRemoveAssetsFromCaptureSetMutation(projectId);

  const thumbUrl = resolveApiUrl(
    `/api/v1/projects/${projectId}/assets/${asset.id}/thumbnail`
  );
  const report = asset.analysisReport;
  const cam = asset.cameraMetadata as Record<string, unknown>;

  const handleToggleCaptureSet = async (cs: CaptureSet) => {
    const member = cs.assetIds.includes(asset.id);
    if (member) {
      await removeFromSetMutation.mutateAsync({
        captureSetId: cs.id,
        assetIds: [asset.id],
      });
    } else {
      await addToSetMutation.mutateAsync({
        captureSetId: cs.id,
        assetIds: [asset.id],
      });
    }
  };

  return (
    <div className="space-y-4 font-mono text-[11px]">
      {/* Thumbnail Preview + Actions */}
      <div className="border border-stark-border bg-stark-panel p-2">
        {thumbUrl && (
          <div className="relative aspect-[16/10] overflow-hidden border border-stark-border bg-stark-surface">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={thumbUrl}
              alt={asset.originalFilename}
              className="h-full w-full object-cover"
            />
          </div>
        )}
        <div className="mt-2 truncate font-semibold text-stark-text" title={asset.originalFilename}>
          {asset.originalFilename}
        </div>
        <div className="mt-2 flex items-center gap-1.5">
          <Button
            size="sm"
            variant="primary"
            className="flex-1"
            onClick={() => setPreviewAssetId(asset.id)}
          >
            <Eye className="h-3 w-3" />
            <span>Preview</span>
          </Button>
          <Button
            size="sm"
            variant="danger"
            disabled={deleteMutation.isPending}
            onClick={() => {
              void deleteMutation.mutateAsync(asset.id).then(() => {
                setSelectedAssetId(null);
              });
            }}
          >
            <Trash2 className="h-3 w-3" />
          </Button>
        </div>
      </div>

      {/* File & Storage Metadata */}
      <div>
        <div className="mb-1 text-[10px] uppercase tracking-widest text-stark-dim">
          Source Asset Record
        </div>
        <dl className="space-y-1 border border-stark-border bg-stark-panel p-2.5">
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">DIMENSIONS</dt>
            <dd className="text-stark-text">
              {asset.width} × {asset.height} px
            </dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">FILE SIZE</dt>
            <dd className="text-stark-text">
              {(asset.fileSize / 1024).toFixed(1)} KB
            </dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">MIME</dt>
            <dd className="text-stark-muted">{asset.mimeType}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">STATUS</dt>
            <dd className="uppercase text-stark-ok">{asset.processingStatus}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">BACKEND</dt>
            <dd className="uppercase text-stark-text">{asset.storageBackend}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">ORIENTATION</dt>
            <dd className="text-stark-muted">
              {asset.orientationNormalized ? "Normalized" : "Standard"}
            </dd>
          </div>
          {asset.checksumSha256 && (
            <div className="pt-1 text-[10px] text-stark-dim">
              SHA256: {asset.checksumSha256.slice(0, 16)}…
            </div>
          )}
        </dl>
      </div>

      {/* Capture Quality Analysis */}
      {report && (
        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
            <span>Quality Analysis</span>
            <Badge
              tone={
                report.qualityGrade === "good"
                  ? "ok"
                  : report.qualityGrade === "fair"
                  ? "warn"
                  : "fault"
              }
            >
              {report.qualityScore}/100 ({report.qualityGrade})
            </Badge>
          </div>
          <dl className="space-y-1 border border-stark-border bg-stark-panel p-2.5">
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">SHARPNESS</dt>
              <dd className="text-stark-text">
                {report.sharpnessScore} ({report.blurLevel})
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">EXPOSURE</dt>
              <dd className="text-stark-text">{report.exposureStatus}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">MEAN LUMA</dt>
              <dd className="text-stark-muted">{report.meanLuminance} / 255</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">RESOLUTION</dt>
              <dd className="text-stark-muted">
                {report.megapixels} MP ({report.resolutionTier})
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">NEAR DUPS</dt>
              <dd className="text-stark-text">
                {report.nearDuplicateAssetIds.length}
              </dd>
            </div>
          </dl>

          {report.warnings.length > 0 && (
            <div className="mt-2 space-y-1 border border-stark-warn/40 bg-stark-warn/10 p-2 text-[10px] text-stark-warn">
              {report.warnings.map((w, idx) => (
                <div key={idx} className="flex items-start gap-1.5">
                  <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Camera / EXIF Metadata */}
      <div>
        <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-stark-dim">
          <Camera className="h-3 w-3 text-stark-accent" />
          <span>Camera &amp; EXIF</span>
        </div>
        <dl className="space-y-1 border border-stark-border bg-stark-panel p-2.5">
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">CAMERA</dt>
            <dd className="truncate text-stark-text">
              {[cam?.make, cam?.model].filter(Boolean).join(" ") || "Unknown"}
            </dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">FOCAL LENGTH</dt>
            <dd className="text-stark-muted">
              {cam?.focalLengthMm ? `${String(cam.focalLengthMm)} mm` : "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">APERTURE / ISO</dt>
            <dd className="text-stark-muted">
              {cam?.apertureFNumber ? `f/${String(cam.apertureFNumber)}` : "—"} ·{" "}
              {cam?.iso ? `ISO ${String(cam.iso)}` : "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-stark-dim">POSE</dt>
            <dd className="text-stark-warn">UNCALIBRATED</dd>
          </div>
        </dl>
        <div className="mt-1.5 flex items-start gap-1.5 border border-stark-border bg-stark-panel/60 p-2 text-[10px] text-stark-dim">
          <Info className="mt-0.5 h-3 w-3 shrink-0 text-stark-accent" />
          <span>
            Exact 6DoF camera positions cannot be known from EXIF metadata alone;
            SfM calibration is required in reconstruction.
          </span>
        </div>
      </div>

      {/* Capture Set Membership */}
      {captureSets.length > 0 && (
        <div>
          <div className="mb-1 text-[10px] uppercase tracking-widest text-stark-dim">
            Capture Set Membership
          </div>
          <div className="space-y-1 border border-stark-border bg-stark-panel p-2">
            {captureSets.map((cs) => {
              const checked = cs.assetIds.includes(asset.id);
              return (
                <label
                  key={cs.id}
                  className="flex cursor-pointer items-center justify-between gap-2 py-0.5 text-[11px] text-stark-text"
                >
                  <span className="truncate">{cs.name}</span>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => void handleToggleCaptureSet(cs)}
                    className="accent-stark-accent"
                  />
                </label>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
