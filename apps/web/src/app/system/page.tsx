import { DashboardShell } from "@/components/layout/DashboardShell";
import { HealthTelemetryPanel } from "@/components/system/HealthTelemetryPanel";
import { Badge, Panel } from "@/components/ui";
import { fetchSystemHealth } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function SystemDiagnosticsPage() {
  const { data, error } = await fetchSystemHealth();

  return (
    <DashboardShell>
      <div className="mx-auto flex max-w-5xl flex-col gap-4">
        <Panel
          title="System Diagnostics"
          subtitle="Runtime & Dependency Verification"
          headerAction={<Badge tone="accent">Live Probe</Badge>}
        >
          <p className="font-sans text-xs text-stark-muted">
            Queries the FastAPI backend at{" "}
            <code className="rounded bg-stark-elevated px-1.5 py-0.5 font-mono text-[11px] text-stark-text">
              GET /api/v1/health
            </code>{" "}
            to verify PostgreSQL, Redis, local storage adapter, and Celery worker
            availability.
          </p>
        </Panel>

        <HealthTelemetryPanel initialData={data} initialError={error} />
      </div>
    </DashboardShell>
  );
}
