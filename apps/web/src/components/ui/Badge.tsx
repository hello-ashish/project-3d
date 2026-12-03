import type { ReactNode } from "react";

type BadgeTone = "neutral" | "accent" | "info" | "ok" | "warn" | "fault";

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "border-stark-borderStrong bg-stark-elevated text-stark-muted",
  accent: "border-stark-accent/40 bg-stark-accentMuted/45 text-stark-accent",
  info: "border-blue-500/40 bg-blue-500/15 text-blue-700 dark:text-blue-300",
  ok: "border-stark-ok/40 bg-stark-ok/10 text-stark-ok",
  warn: "border-stark-warn/40 bg-stark-warn/10 text-stark-warn",
  fault: "border-stark-fault/40 bg-stark-fault/10 text-stark-fault",
};

export function Badge({ tone = "neutral", children, className = "" }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-sans text-[11px] font-medium leading-none ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
