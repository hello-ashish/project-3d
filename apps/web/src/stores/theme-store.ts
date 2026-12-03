"use client";

import { create } from "zustand";

export type StarkTheme = "dark" | "light";

export const STARK_THEME_STORAGE_KEY = "stark_theme";

export function readStoredTheme(): StarkTheme {
  if (typeof window === "undefined") return "dark";
  try {
    const raw = window.localStorage.getItem(STARK_THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark") return raw;
  } catch {
    // ignore storage restriction
  }
  return "dark";
}

export function applyThemeToDocument(theme: StarkTheme): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.classList.toggle("dark", theme === "dark");
  root.classList.toggle("light", theme === "light");
  root.style.colorScheme = theme;
}

interface ThemeState {
  theme: StarkTheme;
  hydrated: boolean;
  hydrateTheme: () => void;
  setTheme: (theme: StarkTheme) => void;
  toggleTheme: () => void;
}

export const useThemeStore = create<ThemeState>((set, get) => ({
  theme: "dark",
  hydrated: false,

  hydrateTheme: () => {
    const stored = readStoredTheme();
    applyThemeToDocument(stored);
    set({ theme: stored, hydrated: true });
  },

  setTheme: (theme) => {
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(STARK_THEME_STORAGE_KEY, theme);
      } catch {
        // ignore storage quota/privacy restrictions
      }
    }
    applyThemeToDocument(theme);
    set({ theme, hydrated: true });
  },

  toggleTheme: () => {
    const next: StarkTheme = get().theme === "light" ? "dark" : "light";
    get().setTheme(next);
  },
}));
