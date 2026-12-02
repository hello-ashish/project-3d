"use client";

import { ExternalLink, ShieldCheck } from "lucide-react";

import { Badge, Button, Modal, Spinner } from "@/components/ui";
import { useAttributionReportQuery } from "@/lib/queries";

const ORIGIN_LABELS: Record<string, string> = {
  built_in: "Built-In Library",
  personal_upload: "User Uploaded",
  user_uploaded: "User Uploaded",
  reconstructed: "Photogrammetry Capture",
  ai_generated: "AI Generated",
  procedural_scene: "Procedural Geometry",
  external: "External Licensed",
};

export function AttributionReportModal({
  projectId,
  open,
  onClose,
}: {
  projectId: string;
  open: boolean;
  onClose: () => void;
}) {
  const reportQuery = useAttributionReportQuery(projectId, open);
  const report = reportQuery.data;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Project Asset Attribution & License Report"
      maxWidthClass="max-w-3xl"
    >
      <div className="space-y-4 font-sans text-xs">
        {reportQuery.isLoading ? (
          <div className="flex items-center gap-2 py-8 text-stark-muted">
            <Spinner size="sm" />
            <span>Collecting provenance and license metadata...</span>
          </div>
        ) : !report ? (
          <div className="rounded-starkSm border border-stark-fault/40 bg-stark-fault/10 p-3 text-stark-fault">
            Unable to load attribution report.
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-starkMd border border-stark-border bg-stark-surface p-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-stark-ok" />
                <span className="font-semibold text-stark-text">
                  {report.totalNodes} Scene Elements Audited
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(report.originSummary).map(([origin, count]) => (
                  <Badge key={origin} tone="neutral">
                    {ORIGIN_LABELS[origin] ?? origin}: {count}
                  </Badge>
                ))}
              </div>
            </div>

            {report.items.length === 0 ? (
              <div className="rounded-starkMd border border-stark-border bg-stark-surface p-6 text-center text-stark-dim">
                Scene is currently empty. Add elements or models to inspect attribution details.
              </div>
            ) : (
              <div className="max-h-96 overflow-y-auto rounded-starkMd border border-stark-border">
                <table className="w-full text-left text-[11px]">
                  <thead className="sticky top-0 border-b border-stark-border bg-stark-panel text-[10px] uppercase tracking-wider text-stark-dim">
                    <tr>
                      <th className="px-3 py-2">Node</th>
                      <th className="px-3 py-2">Origin</th>
                      <th className="px-3 py-2">Creator</th>
                      <th className="px-3 py-2">License</th>
                      <th className="px-3 py-2">Rights</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stark-border/60 bg-stark-surface">
                    {report.items.map((item) => (
                      <tr key={item.nodeId} className="hover:bg-stark-hover/40">
                        <td className="px-3 py-2 font-medium text-stark-text">
                          {item.nodeName}
                          <span className="ml-1.5 text-[10px] text-stark-dim">
                            v{item.assetVersion}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-stark-muted">
                          {ORIGIN_LABELS[item.origin] ?? item.origin}
                        </td>
                        <td className="px-3 py-2 text-stark-muted">{item.creator}</td>
                        <td className="px-3 py-2">
                          <span className="font-mono text-[10px] text-stark-accent">
                            {item.licenseName}
                          </span>
                          {item.licenseUrl && (
                            <a
                              href={item.licenseUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="ml-1 inline-flex items-center text-stark-dim hover:text-stark-accent"
                            >
                              <ExternalLink className="h-2.5 w-2.5" />
                            </a>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap gap-1">
                            {item.commercialUseAllowed && (
                              <Badge tone="ok">Commercial</Badge>
                            )}
                            {item.redistributionAllowed && (
                              <Badge tone="neutral">Redistributable</Badge>
                            )}
                            {item.attributionRequired && (
                              <Badge tone="warn">Attr. Req.</Badge>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}

        <div className="flex justify-end border-t border-stark-border pt-3">
          <Button variant="secondary" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </Modal>
  );
}
