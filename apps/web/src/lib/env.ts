export interface ClientEnv {
  appName: string;
  appPhase: string;
  apiUrl: string;
  environment: string;
}

export function getClientEnv(): ClientEnv {
  return {
    appName: process.env.NEXT_PUBLIC_APP_NAME ?? "STARK INTERFACE",
    appPhase: process.env.NEXT_PUBLIC_APP_PHASE ?? "Phase 0",
    apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
    environment: process.env.NEXT_PUBLIC_ENVIRONMENT ?? "development",
  };
}

export function getServerApiBaseUrl(): string {
  return (
    process.env.INTERNAL_API_URL ??
    process.env.NEXT_PUBLIC_API_URL ??
    "http://localhost:8000"
  );
}
