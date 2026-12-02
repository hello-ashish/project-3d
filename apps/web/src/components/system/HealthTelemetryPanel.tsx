"use client";

import { useCallback, useEffect, useState } from "react";
import type { HealthResponse } from "@stark/shared-types";
import { RefreshCw } from "lucide-react";

import { Badge, Button, Panel, Spinner, StatusDot } from "@/components/ui";
import { fetchSystemHealth } from "@/lib/api";

function mapStatusTone(status: string): "ok" | "warn" | "fault" | "idle" {
  if (status === "healthy") return "ok";
  if (status === "degraded") return "warn";
  if (status === "unhealthy") return "fault";
  return "idle";
}

function mapBadgeTone(status: string): "ok" | "warn" | "fault" | "neutral" {
  if (status === "healthy") return "ok";
  if (status === "degraded") return "warn";
  if (status === "unhealthy") return "fault";
  return "neutral";
}

export function HealthTelemetryPanel({
  initialData,
  initialError,
}: {
  initialData: HealthResponse | null;
  initialError: string | null;
}) {
  const [health, setHealth] = useState<HealthResponse | null>(initialData);
  const [error, setError] = useState<string | null>(initialError);
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    const result = await fetchSystemHealth();
    setHealth(result.data);
    setError(result.error);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!health && !error) {
      void refresh();
    }
  }, [health, error, refresh]);

  return (
    <Panel
      title="DEPENDENCY TELEMETRY"
      subtitle="GET /api/v1/health"
      headerAction={
        <Button size="sm" onClick={() => void refresh()} disabled={loading}>
          {loading ? <Spinner size="sm" /> : <RefreshCw className="h-3 w-3" />}
          <span>PROBE</span>
        </Button>
      }
    >
      {error ? (
        <div className="border border-stark-fault/40 bg-stark-fault/10 p-3 font-mono text-xs text-stark-fault">
          API UNREACHABLE: {error}
        </div>
      ) : !health ? (
        <div className="flex items-center gap-2 py-4 font-mono text-xs text-stark-muted">
          <Spinner size="sm" />
          <span>Querying backend health endpoint...</span>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border border-stark-border bg-stark-surface px-3 py-2">
            <div className="flex items-center gap-2 font-mono text-xs">
              <StatusDot tone={mapStatusTone(health.status)} />
              <span className="font-semibold text-stark-text">{health.service}</span>
              <span className="text-stark-dim">v{health.version}</span>
            </div>
            <div className="flex items-center gap-2">
              <Badge tone={mapBadgeTone(health.status)}>{health.status}</Badge>
              <span className="font-mono text-[10px] text-stark-dim">
                {new Date(health.timestamp).toLocaleTimeString()}
              </span>
            </div>
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            {[
              ...Object.values(health.dependencies),
              ...(health.services ? Object.values(health.services) : []),
            ].map((dep) => (
              <div
                key={dep.name}
                className="flex flex-col justify-between rounded-starkSm border border-stark-border bg-stark-surface/70 p-2.5"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 font-mono text-xs font-medium uppercase text-stark-text">
                    <StatusDot tone={mapStatusTone(dep.status)} />
                    <span>{dep.name}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {dep.latencyMs !== null && (
                      <span className="font-mono text-[10px] stark-tabular text-stark-dim">
                        {dep.latencyMs.toFixed(1)} ms
                      </span>
                    )}
                    <Badge tone={mapBadgeTone(dep.status)}>{dep.status}</Badge>
                  </div>
                </div>
                {dep.detail && (
                  <p className="mt-1.5 truncate font-sans text-[11px] text-stark-muted" title={dep.detail}>
                    {dep.detail}
                  </p>
                )}
              </div>
            ))}
          </div>

          {health.queue && (
            <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-surface/60 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-sans text-xs font-semibold text-stark-text">
                  Background Reconstruction Queue
                </span>
                <div className="flex items-center gap-2 font-mono text-[11px] stark-tabular">
                  <Badge tone="neutral">Queued: {health.queue.queuedCount}</Badge>
                  <Badge tone="accent">Running: {health.queue.runningCount}</Badge>
                  <Badge tone={health.queue.failedCount > 0 ? "warn" : "ok"}>
                    Failed: {health.queue.failedCount}
                  </Badge>
                </div>
              </div>
              {health.queue.recentErrors.length > 0 && (
                <div className="space-y-1 border-t border-stark-border/60 pt-2">
                  <div className="font-sans text-[11px] font-medium text-stark-muted">
                    Recent Job Failures (Sanitized)
                  </div>
                  {health.queue.recentErrors.map((err) => (
                    <div
                      key={err.jobId}
                      className="flex items-center justify-between gap-2 font-mono text-[10px] text-stark-fault"
                    >
                      <span className="truncate">
                        Job {err.jobId}: {err.summary}
                      </span>
                      <span className="shrink-0 text-stark-dim">
                        {new Date(err.updatedAt).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
