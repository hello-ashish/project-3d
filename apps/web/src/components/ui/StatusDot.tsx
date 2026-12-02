type StatusTone = "ok" | "warn" | "fault" | "idle";

const TONE_COLOR: Record<StatusTone, string> = {
  ok: "bg-stark-ok shadow-[0_0_8px_rgba(16,185,129,0.65)]",
  warn: "bg-stark-warn shadow-[0_0_8px_rgba(245,158,11,0.65)]",
  fault: "bg-stark-fault shadow-[0_0_8px_rgba(239,68,68,0.65)]",
  idle: "bg-stark-dim",
};

export function StatusDot({ tone = "idle" }: { tone?: StatusTone }) {
  return <span className={`inline-block h-2 w-2 rounded-full ${TONE_COLOR[tone]}`} />;
}

export function Spinner({ size = "sm" }: { size?: "sm" | "md" }) {
  const dim = size === "sm" ? "h-3.5 w-3.5" : "h-5 w-5";
  return (
    <span
      aria-label="Loading"
      className={`inline-block ${dim} animate-spin rounded-full border-2 border-stark-borderStrong border-t-stark-accent`}
    />
  );
}

export function Kbd({ children }: { children: string }) {
  return (
    <kbd className="border border-stark-borderStrong bg-stark-canvas px-1.5 py-0.5 font-mono text-[10px] text-stark-muted">
      {children}
    </kbd>
  );
}
