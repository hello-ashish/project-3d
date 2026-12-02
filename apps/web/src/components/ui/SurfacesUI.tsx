"use client";

import type { HTMLAttributes, ReactNode } from "react";

export function Card({
  className = "",
  interactive = false,
  selected = false,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement> & {
  interactive?: boolean;
  selected?: boolean;
}) {
  return (
    <div
      className={`rounded-starkMd border bg-stark-panel transition-colors ${
        selected
          ? "border-stark-accent/70 ring-1 ring-stark-accent/35"
          : interactive
            ? "border-stark-border hover:border-stark-borderStrong hover:bg-stark-elevated/70"
            : "border-stark-border"
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  secondaryAction,
  className = "",
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
  secondaryAction?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-starkMd border border-dashed border-stark-borderStrong bg-stark-panel/70 px-6 py-10 text-center ${className}`}
    >
      {icon && (
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-starkMd border border-stark-borderStrong bg-stark-surface text-stark-accent">
          {icon}
        </div>
      )}
      <h3 className="font-sans text-sm font-semibold text-stark-text">{title}</h3>
      <p className="mt-1.5 max-w-md font-sans text-xs leading-relaxed text-stark-muted">
        {description}
      </p>
      {(action || secondaryAction) && (
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
          {action}
          {secondaryAction}
        </div>
      )}
    </div>
  );
}

export function ProgressBar({
  value,
  tone = "accent",
  label,
  className = "",
}: {
  value: number;
  tone?: "accent" | "ok" | "warn" | "fault";
  label?: string;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  const barTone =
    tone === "ok"
      ? "bg-stark-ok"
      : tone === "warn"
        ? "bg-stark-warn"
        : tone === "fault"
          ? "bg-stark-fault"
          : "bg-stark-accent";
  return (
    <div className={`space-y-1 ${className}`}>
      {label && (
        <div className="flex items-center justify-between text-[11px]">
          <span className="font-sans text-stark-muted">{label}</span>
          <span className="font-mono text-stark-text stark-tabular">{Math.round(clamped)}%</span>
        </div>
      )}
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-stark-elevated">
        <div
          className={`h-full transition-all duration-200 ${barTone}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded-starkSm bg-stark-elevated/80 ${className}`}
    />
  );
}

export function Tooltip({
  content,
  children,
}: {
  content: string;
  children: ReactNode;
}) {
  return (
    <span className="group/tip relative inline-flex">
      {children}
      <span
        role="tooltip"
        className="pointer-events-none absolute -bottom-8 left-1/2 z-50 -translate-x-1/2 whitespace-nowrap rounded border border-stark-borderStrong bg-stark-surface px-2 py-0.5 font-sans text-[11px] text-stark-text opacity-0 shadow-lg transition-opacity group-hover/tip:opacity-100"
      >
        {content}
      </span>
    </span>
  );
}
