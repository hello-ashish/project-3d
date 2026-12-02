"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  active?: boolean;
  size?: "sm" | "md";
  label: string;
  children: ReactNode;
}

export function IconButton({
  active = false,
  size = "md",
  label,
  className = "",
  type = "button",
  children,
  ...props
}: IconButtonProps) {
  const sizeClass = size === "sm" ? "h-7 w-7 rounded" : "h-8 w-8 rounded-starkSm";
  return (
    <button
      type={type}
      aria-label={label}
      title={props.title ?? label}
      className={`inline-flex items-center justify-center border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stark-accent/70 disabled:cursor-not-allowed disabled:opacity-40 ${sizeClass} ${
        active
          ? "border-stark-accent/55 bg-stark-accentMuted/45 text-stark-accent"
          : "border-transparent text-stark-muted hover:border-stark-border hover:bg-stark-elevated hover:text-stark-text"
      } ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
