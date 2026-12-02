"use client";

import type { HTMLAttributes, ReactNode } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";

interface PanelProps extends HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  headerAction?: ReactNode;
  collapsible?: boolean;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  noPadding?: boolean;
  children: ReactNode;
}

export function Panel({
  title,
  subtitle,
  headerAction,
  collapsible = false,
  collapsed = false,
  onToggleCollapse,
  noPadding = false,
  children,
  className = "",
  ...props
}: PanelProps) {
  return (
    <section
      className={`rounded-starkMd border border-stark-border bg-stark-panel/95 shadow-sm ${className}`}
      {...props}
    >
      {(title || headerAction) && (
        <header className="flex items-center justify-between gap-2 border-b border-stark-border bg-stark-surface/75 px-3.5 py-2.5">
          <div className="flex min-w-0 items-center gap-2">
            {collapsible && onToggleCollapse && (
              <button
                type="button"
                onClick={onToggleCollapse}
                aria-label={collapsed ? `Expand ${title ?? "section"}` : `Collapse ${title ?? "section"}`}
                className="text-stark-muted hover:text-stark-text"
              >
                {collapsed ? (
                  <ChevronRight className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>
            )}
            {title && (
              <h2 className="truncate font-sans text-xs font-semibold tracking-tight text-stark-text">
                {title}
              </h2>
            )}
            {subtitle && (
              <span className="truncate font-sans text-[11px] text-stark-dim">
                {subtitle}
              </span>
            )}
          </div>
          {headerAction && <div className="shrink-0">{headerAction}</div>}
        </header>
      )}
      {!collapsed && (
        <div className={noPadding ? "" : "p-3.5"}>{children}</div>
      )}
    </section>
  );
}
