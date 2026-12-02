"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, X } from "lucide-react";

import { Button } from "./Button";

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  icon,
  maxWidthClass = "max-w-lg",
  footer,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  icon?: ReactNode;
  maxWidthClass?: string;
  footer?: ReactNode;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className={`flex max-h-[90vh] w-full ${maxWidthClass} flex-col overflow-hidden rounded-starkLg border border-stark-borderStrong bg-stark-panel shadow-2xl`}
      >
        <header className="flex items-center justify-between border-b border-stark-border bg-stark-surface px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            {icon && <span className="text-stark-accent">{icon}</span>}
            <div className="min-w-0">
              <h2 className="truncate font-sans text-sm font-semibold text-stark-text">
                {title}
              </h2>
              {subtitle && (
                <p className="truncate font-sans text-xs text-stark-muted">
                  {subtitle}
                </p>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={`Close ${title}`}
            className="rounded-starkSm p-1 text-stark-muted transition-colors hover:bg-stark-elevated hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
        {footer && (
          <footer className="flex items-center justify-end gap-2 border-t border-stark-border bg-stark-surface/90 px-5 py-3">
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  side = "left",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  side?: "left" | "right";
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={onClose}
      className="fixed inset-0 z-50 flex bg-black/70 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className={`flex h-full w-80 max-w-[90vw] flex-col border-stark-borderStrong bg-stark-surface shadow-2xl ${
          side === "right" ? "ml-auto border-l" : "mr-auto border-r"
        }`}
      >
        <header className="flex items-center justify-between border-b border-stark-border px-4 py-3">
          <h2 className="font-sans text-sm font-semibold text-stark-text">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={`Close ${title}`}
            className="rounded-starkSm p-1 text-stark-muted hover:bg-stark-elevated hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto p-3">{children}</div>
      </div>
    </div>
  );
}

export function Popover({
  trigger,
  children,
  align = "right",
}: {
  trigger: (props: { open: boolean; toggle: () => void }) => ReactNode;
  children: (close: () => void) => ReactNode;
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

  return (
    <div ref={rootRef} className="relative inline-block">
      {trigger({ open, toggle: () => setOpen((v) => !v) })}
      {open && (
        <div
          className={`absolute z-40 mt-1.5 min-w-48 rounded-starkMd border border-stark-borderStrong bg-stark-panel p-1.5 shadow-2xl ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

export function Dropdown({
  label,
  icon,
  items,
  align = "right",
}: {
  label: string;
  icon?: ReactNode;
  items: Array<{
    id: string;
    label: string;
    icon?: ReactNode;
    danger?: boolean;
    disabled?: boolean;
    onClick: () => void;
  }>;
  align?: "left" | "right";
}) {
  return (
    <Popover
      align={align}
      trigger={({ toggle }) => (
        <Button variant="secondary" size="sm" onClick={toggle}>
          {icon}
          <span>{label}</span>
        </Button>
      )}
    >
      {(close) => (
        <div role="menu" className="space-y-0.5">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              onClick={() => {
                close();
                item.onClick();
              }}
              className={`flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs transition-colors disabled:opacity-40 ${
                item.danger
                  ? "text-stark-fault hover:bg-stark-fault/10"
                  : "text-stark-text hover:bg-stark-elevated"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </Popover>
  );
}

export function ContextMenu({
  x,
  y,
  onClose,
  items,
}: {
  x: number;
  y: number;
  onClose: () => void;
  items: Array<{
    id: string;
    label: string;
    icon?: ReactNode;
    shortcut?: string;
    danger?: boolean;
    disabled?: boolean;
    onClick: () => void;
  }>;
}) {
  return (
    <div
      role="menu"
      onClick={(e) => e.stopPropagation()}
      style={{ left: x, top: y }}
      className="fixed z-50 w-52 rounded-starkMd border border-stark-borderStrong bg-stark-panel p-1.5 shadow-2xl"
    >
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="menuitem"
          disabled={item.disabled}
          onClick={() => {
            onClose();
            item.onClick();
          }}
          className={`flex w-full items-center justify-between gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs transition-colors disabled:opacity-40 ${
            item.danger
              ? "text-stark-fault hover:bg-stark-fault/10"
              : "text-stark-text hover:bg-stark-elevated"
          }`}
        >
          <span className="flex items-center gap-2">
            {item.icon}
            <span>{item.label}</span>
          </span>
          {item.shortcut && (
            <kbd className="font-mono text-[10px] text-stark-dim">{item.shortcut}</kbd>
          )}
        </button>
      ))}
    </div>
  );
}

export function ConfirmationDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  confirmLabel = "Confirm",
  danger = true,
  loading = false,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  description: string;
  confirmLabel?: string;
  danger?: boolean;
  loading?: boolean;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      icon={<AlertTriangle className="h-4 w-4 text-stark-warn" />}
      maxWidthClass="max-w-md"
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant={danger ? "danger" : "primary"}
            size="sm"
            loading={loading}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      <p className="font-sans text-xs leading-relaxed text-stark-muted">
        {description}
      </p>
    </Modal>
  );
}
