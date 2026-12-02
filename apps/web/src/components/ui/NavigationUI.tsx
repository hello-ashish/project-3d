"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

export interface TabOption<T extends string> {
  id: T;
  label: string;
  icon?: ReactNode;
  badge?: string | number;
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  className = "",
}: {
  tabs: TabOption<T>[];
  value: T;
  onChange: (val: T) => void;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      className={`flex items-center gap-1 border-b border-stark-border ${className}`}
    >
      {tabs.map((tab) => {
        const active = tab.id === value;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.id)}
            className={`inline-flex items-center gap-1.5 border-b-2 px-2.5 py-2 font-sans text-xs font-medium transition-colors ${
              active
                ? "border-stark-accent text-stark-accent"
                : "border-transparent text-stark-muted hover:text-stark-text"
            }`}
          >
            {tab.icon}
            <span>{tab.label}</span>
            {tab.badge !== undefined && (
              <span className="rounded bg-stark-elevated px-1.5 py-0.5 font-mono text-[10px] text-stark-muted stark-tabular">
                {tab.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  size = "sm",
  ariaLabel,
  className = "",
}: {
  options: Array<{ id: T; label: string; icon?: ReactNode; disabled?: boolean }>;
  value: T;
  onChange: (val: T) => void;
  size?: "xs" | "sm";
  ariaLabel?: string;
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className={`inline-flex items-center rounded-starkSm border border-stark-border bg-stark-surface p-0.5 ${className}`}
    >
      {options.map((opt) => {
        const active = opt.id === value;
        return (
          <button
            key={opt.id}
            type="button"
            disabled={opt.disabled}
            onClick={() => onChange(opt.id)}
            className={`inline-flex items-center gap-1 rounded px-2 font-sans font-medium transition-colors disabled:opacity-40 ${
              size === "xs" ? "h-6 text-[11px]" : "h-7 text-xs"
            } ${
              active
                ? "bg-stark-elevated text-stark-text shadow-sm"
                : "text-stark-muted hover:text-stark-text"
            }`}
          >
            {opt.icon}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function Divider({
  vertical = false,
  className = "",
}: {
  vertical?: boolean;
  className?: string;
}) {
  return vertical ? (
    <span aria-hidden="true" className={`inline-block h-4 w-px bg-stark-border ${className}`} />
  ) : (
    <hr className={`border-0 border-t border-stark-border ${className}`} />
  );
}

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export function Breadcrumb({
  items,
  className = "",
}: {
  items: BreadcrumbItem[];
  className?: string;
}) {
  return (
    <nav aria-label="Breadcrumb" className={`flex items-center gap-1.5 text-xs ${className}`}>
      {items.map((item, idx) => {
        const isLast = idx === items.length - 1;
        return (
          <span key={`${item.label}-${idx}`} className="flex items-center gap-1.5">
            {idx > 0 && <ChevronRight className="h-3.5 w-3.5 text-stark-dim" />}
            {item.href && !isLast ? (
              <Link
                href={item.href}
                className="font-sans text-stark-muted transition-colors hover:text-stark-text"
              >
                {item.label}
              </Link>
            ) : (
              <span className="truncate font-sans font-medium text-stark-text">
                {item.label}
              </span>
            )}
          </span>
        );
      })}
    </nav>
  );
}
