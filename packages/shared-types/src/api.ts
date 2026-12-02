import type { ISODateTime } from "./primitives";

export type DependencyState = "healthy" | "degraded" | "unhealthy" | "unconfigured";

export interface DependencyHealth {
  name: string;
  status: DependencyState;
  latencyMs: number | null;
  detail: string | null;
}

export interface QueueErrorSummary {
  jobId: string;
  status: string;
  summary: string;
  updatedAt: ISODateTime;
}

export interface QueueTelemetry {
  queuedCount: number;
  runningCount: number;
  failedCount: number;
  recentErrors: QueueErrorSummary[];
}

export interface HealthResponse {
  status: "healthy" | "degraded" | "unhealthy";
  service: string;
  version: string;
  environment: string;
  timestamp: ISODateTime;
  dependencies: Record<string, DependencyHealth>;
  services?: Record<string, DependencyHealth>;
  queue?: QueueTelemetry | null;
}

export interface ErrorDetail {
  code: string;
  message: string;
  details?: Record<string, unknown> | null;
}

export interface ErrorEnvelope {
  error: ErrorDetail;
  requestId: string | null;
  timestamp: ISODateTime;
}
