"use client";

import type { Asset, CaptureSet } from "@stark/shared-types";
import { AlertTriangle, CheckCircle2, FileBarChart, Info, XOctagon } from "lucide-react";

import { Badge, EmptyState, Panel, ProgressBar } from "@/components/ui";
import type { ProjectCaptureQualitySummary } from "@/lib/api";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function CaptureQualityReportView({
  summary,
  assets,
  captureSets,
}: {
  summary: ProjectCaptureQualitySummary | undefined;
  assets: Asset[];
  captureSets: CaptureSet[];
}) {
  const { setSelectedAssetId, setCenterTab, setPreviewAssetId } =
    useWorkspaceStore();

  const flagged = assets.filter(
    (a) =>
      Boolean(a.analysisReport?.isBlurry) ||
      Boolean(a.analysisReport?.warnings.length)
  );

  return (
    <div className="h-full overflow-y-auto bg-stark-canvas p-4">
      <div className="mx-auto flex max-w-5xl flex-col gap-4">
        <Panel
          title="CAPTURE QUALITY REPORT"
          subtitle="PREPROCESSING DIAGNOSTICS"
          headerAction={
            <Badge
              tone={
                !summary || summary.totalAssets === 0
                  ? "neutral"
                  : (summary.averageQualityScore ?? 0) >= 75
                  ? "ok"
                  : "warn"
              }
            >
              {summary?.averageQualityScore !== null &&
              summary?.averageQualityScore !== undefined
                ? `AVG SCORE ${summary.averageQualityScore}/100`
                : "NO DATA"}
            </Badge>
          }
        >
          {!summary ? (
            <EmptyState
              icon={<FileBarChart className="h-5 w-5" />}
              title="No capture quality data loaded"
              description="Upload source photos to inspect sharpness, exposure, and spatial coverage diagnostics."
            />
          ) : (
            <div className="space-y-4 font-sans">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-starkMd border border-stark-border bg-stark-surface p-3">
                  <div className="text-xs font-medium text-stark-dim">Total Images</div>
                  <div className="mt-1 font-mono text-lg font-semibold stark-tabular text-stark-text">
                    {summary.totalAssets}
                  </div>
                </div>
                <div className="rounded-starkMd border border-stark-border bg-stark-surface p-3">
                  <div className="text-xs font-medium text-stark-dim">Average Sharpness</div>
                  <div className="mt-1 font-mono text-lg font-semibold stark-tabular text-stark-accent">
                    {summary.averageSharpness ?? "—"}
                  </div>
                </div>
                <div className="rounded-starkMd border border-stark-border bg-stark-surface p-3">
                  <div className="text-xs font-medium text-stark-dim">Blurry Images</div>
                  <div
                    className={`mt-1 font-mono text-lg font-semibold stark-tabular ${
                      summary.blurryCount > 0 ? "text-stark-warn" : "text-stark-ok"
                    }`}
                  >
                    {summary.blurryCount}
                  </div>
                </div>
                <div className="rounded-starkMd border border-stark-border bg-stark-surface p-3">
                  <div className="text-xs font-medium text-stark-dim">Near Duplicates</div>
                  <div className="mt-1 font-mono text-lg font-semibold stark-tabular text-stark-text">
                    {summary.nearDuplicateCount}
                  </div>
                </div>
              </div>

              {summary.averageQualityScore !== null &&
                summary.averageQualityScore !== undefined && (
                  <div className="rounded-starkMd border border-stark-border bg-stark-surface p-3">
                    <ProgressBar
                      value={summary.averageQualityScore}
                      label="Overall Capture Readiness"
                      tone={
                        summary.averageQualityScore >= 75
                          ? "ok"
                          : summary.averageQualityScore >= 45
                            ? "warn"
                            : "fault"
                      }
                    />
                  </div>
                )}

              {summary.totalAssets < 3 && summary.totalAssets > 0 && (
                <div className="flex items-start gap-2.5 rounded-starkMd border border-stark-fault/40 bg-stark-fault/10 p-3 text-xs text-red-200">
                  <XOctagon className="mt-0.5 h-4 w-4 shrink-0 text-stark-fault" />
                  <div>
                    <div className="font-semibold text-stark-fault">
                      Reconstruction Blocker
                    </div>
                    <p className="mt-0.5 text-red-200/85">
                      At least 3 overlapping source photos are required before running 3D photogrammetry reconstruction.
                    </p>
                  </div>
                </div>
              )}

              {summary.warnings.length > 0 ? (
                <div className="space-y-1.5 rounded-starkMd border border-stark-warn/40 bg-stark-warn/10 p-3 text-xs text-amber-200">
                  <div className="flex items-center gap-1.5 font-semibold text-stark-warn">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    <span>Quality Concerns ({summary.warnings.length})</span>
                  </div>
                  {summary.warnings.map((warning, i) => (
                    <div key={i} className="flex items-start gap-2 pl-5">
                      <span>• {warning}</span>
                    </div>
                  ))}
                </div>
              ) : summary.totalAssets >= 3 ? (
                <div className="flex items-center gap-2 rounded-starkMd border border-stark-ok/40 bg-stark-ok/10 p-3 text-xs text-emerald-200">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-stark-ok" />
                  <span>All uploaded images pass baseline sharpness and exposure checks.</span>
                </div>
              ) : (
                <div className="flex items-center gap-2 rounded-starkMd border border-stark-accent/35 bg-stark-accentMuted/20 p-3 text-xs text-stark-text">
                  <Info className="h-4 w-4 shrink-0 text-stark-accent" />
                  <span>Upload images in the Assets tab to populate capture quality metrics.</span>
                </div>
              )}
            </div>
          )}
        </Panel>

        <Panel
          title="CAPTURE SET COVERAGE"
          subtitle={`${captureSets.length} SETS`}
        >
          {captureSets.length === 0 ? (
            <EmptyState
              title="No capture sets yet"
              description="Group uploaded photos into a capture set to track viewpoint coverage."
            />
          ) : (
            <div className="space-y-2 font-sans">
              {captureSets.map((cs) => (
                <div
                  key={cs.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-starkMd border border-stark-border bg-stark-surface p-3 text-xs"
                >
                  <div>
                    <div className="font-semibold text-stark-text">{cs.name}</div>
                    <div className="mt-0.5 text-[11px] text-stark-dim">
                      {cs.coverageStatus.warnings.join(" · ") || "Ready for calibration."}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] stark-tabular text-stark-muted">
                      {cs.coverageStatus.totalImages} images
                    </span>
                    <Badge
                      tone={
                        cs.coverageStatus.level === "good" ||
                        cs.coverageStatus.level === "moderate"
                          ? "ok"
                          : cs.coverageStatus.level === "minimal"
                          ? "warn"
                          : "fault"
                      }
                    >
                      {cs.coverageStatus.level}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="FLAGGED ASSETS"
          subtitle={`${flagged.length} ITEMS WITH WARNINGS`}
        >
          {flagged.length === 0 ? (
            <div className="flex items-center gap-2 font-sans text-xs text-stark-dim">
              <FileBarChart className="h-4 w-4" />
              <span>No image quality warnings flagged.</span>
            </div>
          ) : (
            <div className="space-y-2 font-sans">
              {flagged.map((asset) => (
                <button
                  key={asset.id}
                  type="button"
                  onClick={() => {
                    setSelectedAssetId(asset.id);
                    setPreviewAssetId(asset.id);
                    setCenterTab("gallery");
                  }}
                  className="flex w-full items-center justify-between gap-3 rounded-starkMd border border-stark-border bg-stark-surface p-2.5 text-left text-xs transition-colors hover:border-stark-accent"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-stark-text">
                      {asset.originalFilename}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-stark-warn">
                      {asset.analysisReport?.warnings.join(" · ")}
                    </div>
                  </div>
                  <Badge tone="warn">
                    {asset.analysisReport?.qualityScore ?? "—"} / 100
                  </Badge>
                </button>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
