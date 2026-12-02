"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";

type ButtonVariant = "primary" | "secondary" | "outline" | "ghost" | "danger";
type ButtonSize = "xs" | "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "border-stark-accentStrong bg-stark-accentStrong text-white shadow-sm hover:bg-blue-500 active:bg-blue-700",
  secondary:
    "border-stark-borderStrong bg-stark-elevated text-stark-text hover:bg-stark-hover",
  outline:
    "border-stark-borderStrong bg-transparent text-stark-text hover:border-stark-accent/60 hover:bg-stark-accentMuted/25 hover:text-stark-accent",
  ghost:
    "border-transparent bg-transparent text-stark-muted hover:bg-stark-elevated hover:text-stark-text",
  danger:
    "border-stark-fault/45 bg-stark-fault/10 text-stark-fault hover:bg-stark-fault/20",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  xs: "h-6 rounded px-2 text-[11px]",
  sm: "h-7 rounded-starkSm px-2.5 text-xs",
  md: "h-8 rounded-starkSm px-3.5 text-[13px]",
  lg: "h-10 rounded-starkMd px-4 text-sm",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  className = "",
  disabled,
  children,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center gap-1.5 border font-sans font-medium tracking-tight transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stark-accent/70 disabled:cursor-not-allowed disabled:opacity-45 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...props}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}
