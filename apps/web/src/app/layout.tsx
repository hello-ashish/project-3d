import type { CSSProperties, ReactNode } from "react";
import type { Metadata } from "next";

import { QueryProvider } from "@/components/providers/QueryProvider";
import { ToastProvider } from "@/components/ui/Toast";
import "./globals.css";

export const metadata: Metadata = {
  title: "STARK INTERFACE — 3D Design & Reconstruction Studio",
  description:
    "AI-powered 3D design, architectural construction, personal asset library, and spatial reconstruction workstation.",
};

const FONT_VARS = {
  "--font-inter": '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
  "--font-mono": '"JetBrains Mono", "SFMono-Regular", Menlo, Monaco, Consolas, monospace',
} as CSSProperties;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark" style={FONT_VARS}>
      <body className="bg-stark-canvas font-sans text-stark-text antialiased">
        <QueryProvider>
          <ToastProvider>{children}</ToastProvider>
        </QueryProvider>
      </body>
    </html>
  );
}
