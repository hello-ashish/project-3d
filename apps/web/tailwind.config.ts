import type { Config } from "tailwindcss";

const withAlpha = (varName: string) => `rgb(var(${varName}) / <alpha-value>)`;

const config: Config = {
  darkMode: "class",
  content: [
    "./src/app/**/*.{ts,tsx}",
    "./src/components/**/*.{ts,tsx}",
    "./src/lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        stark: {
          canvas: withAlpha("--stark-canvas-rgb"),
          surface: withAlpha("--stark-surface-rgb"),
          panel: withAlpha("--stark-panel-rgb"),
          elevated: withAlpha("--stark-elevated-rgb"),
          hover: withAlpha("--stark-hover-rgb"),
          border: withAlpha("--stark-border-rgb"),
          borderStrong: withAlpha("--stark-border-strong-rgb"),
          text: withAlpha("--stark-text-rgb"),
          muted: withAlpha("--stark-muted-rgb"),
          dim: withAlpha("--stark-dim-rgb"),
          accent: withAlpha("--stark-accent-rgb"),
          accentStrong: withAlpha("--stark-accent-strong-rgb"),
          accentMuted: withAlpha("--stark-accent-muted-rgb"),
          ok: withAlpha("--stark-ok-rgb"),
          warn: withAlpha("--stark-warn-rgb"),
          fault: withAlpha("--stark-fault-rgb"),
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      borderRadius: {
        starkSm: "var(--stark-radius-sm)",
        starkMd: "var(--stark-radius-md)",
        starkLg: "var(--stark-radius-lg)",
      },
    },
  },
  plugins: [],
};

export default config;
