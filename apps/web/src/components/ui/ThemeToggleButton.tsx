"use client";

import { Moon, Sun } from "lucide-react";

import { useThemeStore } from "@/stores/theme-store";

export function ThemeToggleButton({
  className = "",
  showLabel = false,
}: {
  className?: string;
  showLabel?: boolean;
}) {
  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);
  const isLight = theme === "light";

  return (
    <button
      type="button"
      data-testid="theme-toggle"
      onClick={toggleTheme}
      aria-label={isLight ? "Switch to dark mode" : "Switch to light mode"}
      title={isLight ? "Switch to Dark Mode" : "Switch to Light Mode"}
      className={`inline-flex h-8 items-center justify-center gap-1.5 rounded-starkSm border border-stark-border bg-stark-panel px-2 font-sans text-xs font-medium text-stark-muted transition-colors hover:border-stark-borderStrong hover:text-stark-text ${className}`}
    >
      {isLight ? (
        <Moon className="h-3.5 w-3.5 text-stark-accent" />
      ) : (
        <Sun className="h-3.5 w-3.5 text-amber-400" />
      )}
      {showLabel && (
        <span className="hidden xl:inline">{isLight ? "Dark" : "Light"}</span>
      )}
    </button>
  );
}
