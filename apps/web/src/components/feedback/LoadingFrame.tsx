import { Spinner } from "@/components/ui";

export function LoadingFrame({ label = "INITIALIZING SUBSYSTEM..." }: { label?: string }) {
  return (
    <div className="flex h-full min-h-[240px] w-full flex-col items-center justify-center gap-3 border border-stark-border bg-stark-surface/60">
      <Spinner size="md" />
      <p className="font-mono text-[11px] uppercase tracking-widest text-stark-muted">
        {label}
      </p>
    </div>
  );
}
