"use client";

import {
  createContext,
  useCallback,
  useContext,
  useState,
  type ReactNode,
} from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

type ToastTone = "info" | "success" | "warning" | "error";

interface ToastEntry {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
}

interface ToastContextValue {
  push: (entry: Omit<ToastEntry, "id">) => void;
  success: (title: string, description?: string) => void;
  error: (title: string, description?: string) => void;
  warning: (title: string, description?: string) => void;
  info: (title: string, description?: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastEntry[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const push = useCallback(
    (entry: Omit<ToastEntry, "id">) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { ...entry, id }]);
      window.setTimeout(() => dismiss(id), 4500);
    },
    [dismiss]
  );

  const api: ToastContextValue = {
    push,
    success: (title, description) => push({ title, description, tone: "success" }),
    error: (title, description) => push({ title, description, tone: "error" }),
    warning: (title, description) => push({ title, description, tone: "warning" }),
    info: (title, description) => push({ title, description, tone: "info" }),
  };

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2"
      >
        {toasts.map((t) => {
          const Icon =
            t.tone === "success"
              ? CheckCircle2
              : t.tone === "error"
                ? XCircle
                : t.tone === "warning"
                  ? AlertTriangle
                  : Info;
          const borderTone =
            t.tone === "success"
              ? "border-stark-ok/50"
              : t.tone === "error"
                ? "border-stark-fault/50"
                : t.tone === "warning"
                  ? "border-stark-warn/50"
                  : "border-stark-accent/50";
          const iconTone =
            t.tone === "success"
              ? "text-stark-ok"
              : t.tone === "error"
                ? "text-stark-fault"
                : t.tone === "warning"
                  ? "text-stark-warn"
                  : "text-stark-accent";

          return (
            <div
              key={t.id}
              className={`pointer-events-auto flex items-start gap-2.5 rounded-starkMd border ${borderTone} bg-stark-panel/95 p-3 shadow-2xl backdrop-blur-md`}
            >
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${iconTone}`} />
              <div className="min-w-0 flex-1">
                <div className="font-sans text-xs font-semibold text-stark-text">
                  {t.title}
                </div>
                {t.description && (
                  <p className="mt-0.5 font-sans text-[11px] text-stark-muted">
                    {t.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
                className="rounded p-0.5 text-stark-dim hover:bg-stark-elevated hover:text-stark-text"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return {
      push: () => {},
      success: () => {},
      error: () => {},
      warning: () => {},
      info: () => {},
    };
  }
  return ctx;
}
