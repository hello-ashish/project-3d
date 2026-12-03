"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import {
  Activity,
  Box,
  Clock,
  FolderKanban,
  FolderOpen,
  Layers,
  LayoutTemplate,
  Plus,
  Search,
} from "lucide-react";

import { AuthGuard } from "@/components/auth/AuthGuard";
import { ErrorBoundary } from "@/components/feedback/ErrorBoundary";
import { CommandPalette } from "@/components/layout/CommandPalette";
import { UserAccountMenu } from "@/components/layout/UserAccountMenu";
import { Breadcrumb, Button, ThemeToggleButton } from "@/components/ui";
import { getClientEnv } from "@/lib/env";
import {
  useWorkspaceStore,
  type DashboardSection,
} from "@/stores/workspace-store";

const SECTION_LABELS: Record<DashboardSection, string> = {
  projects: "Projects",
  recent: "Recent Work",
  templates: "Templates",
  my_assets: "My Assets",
  library: "Asset Library",
};

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const env = getClientEnv();

  const dashboardSection = useWorkspaceStore((s) => s.dashboardSection);
  const setDashboardSection = useWorkspaceStore((s) => s.setDashboardSection);
  const setCommandPaletteOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const setCreateModalOpen = useWorkspaceStore((s) => s.setCreateModalOpen);

  const isSystemPage = pathname.startsWith("/system");
  const activeContextLabel = isSystemPage
    ? "System Health"
    : SECTION_LABELS[dashboardSection];

  const handleSelectSection = (sec: DashboardSection) => {
    setDashboardSection(sec);
    if (!pathname.startsWith("/projects")) {
      router.push("/projects");
    }
  };

  return (
    <AuthGuard>
      <div className="flex h-screen w-screen flex-col overflow-hidden bg-stark-canvas text-stark-text">
        {/* Global Application Header */}
        <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b border-stark-border bg-stark-surface px-4 py-2">
          <div className="flex min-w-0 items-center gap-3">
            <Link href="/projects" className="flex items-center gap-2.5">
              <span className="flex h-7 w-7 items-center justify-center rounded-starkSm bg-stark-accentStrong text-white shadow-sm">
                <Layers className="h-4 w-4" />
              </span>
              <span className="font-sans text-sm font-semibold tracking-tight text-stark-text">
                {env.appName}
              </span>
            </Link>
            <span className="hidden h-4 w-px bg-stark-border sm:inline-block" />
            <Breadcrumb
              className="hidden sm:flex"
              items={[
                { label: "Studio", href: "/projects" },
                { label: activeContextLabel },
              ]}
            />
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setCommandPaletteOpen(true)}
              aria-label="Open command palette"
              className="hidden h-8 w-56 items-center justify-between rounded-starkSm border border-stark-border bg-stark-panel px-2.5 font-sans text-xs text-stark-dim transition-colors hover:border-stark-borderStrong hover:text-stark-muted md:flex lg:w-72"
            >
              <span className="flex items-center gap-2">
                <Search className="h-3.5 w-3.5" />
                <span>Search studio, assets...</span>
              </span>
              <kbd className="rounded border border-stark-border px-1 py-0.5 font-mono text-[10px]">
                Ctrl K
              </kbd>
            </button>

            <Link
              href="/system"
              aria-label="System health status"
              title="System Health & Telemetry"
              className={`inline-flex h-8 items-center gap-1.5 rounded-starkSm border px-2.5 font-sans text-xs transition-colors ${
                isSystemPage
                  ? "border-stark-accent/60 bg-stark-accentMuted/35 text-stark-accent"
                  : "border-stark-border bg-stark-panel text-stark-muted hover:border-stark-borderStrong hover:text-stark-text"
              }`}
            >
              <Activity className="h-3.5 w-3.5 text-stark-ok" />
              <span className="hidden lg:inline">Health</span>
            </Link>

            <ThemeToggleButton showLabel />

            <UserAccountMenu />
          </div>
        </header>

        {/* Main Navigation Rail + Content */}
        <div className="flex min-h-0 flex-1">
          <aside className="flex w-14 shrink-0 flex-col border-r border-stark-border bg-stark-surface py-3 md:w-56 md:px-3">
            <div className="mb-3 hidden md:block">
              <Button
                variant="primary"
                size="md"
                className="w-full"
                onClick={() => {
                  if (!pathname.startsWith("/projects")) {
                    router.push("/projects");
                  }
                  setCreateModalOpen(true);
                }}
              >
                <Plus className="h-4 w-4" />
                <span>New Project</span>
              </Button>
            </div>

            <nav aria-label="Studio sections" className="flex flex-1 flex-col gap-1">
              {(
                [
                  { id: "projects", label: "Projects", icon: FolderKanban },
                  { id: "recent", label: "Recent Work", icon: Clock },
                  { id: "templates", label: "Templates", icon: LayoutTemplate },
                  { id: "my_assets", label: "My Assets", icon: FolderOpen },
                  { id: "library", label: "Asset Library", icon: Box },
                ] as const
              ).map((item) => {
                const Icon = item.icon;
                const active = !isSystemPage && dashboardSection === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelectSection(item.id)}
                    title={item.label}
                    className={`flex items-center justify-center gap-2.5 rounded-starkSm px-2.5 py-2 font-sans text-xs font-medium transition-colors md:justify-start ${
                      active
                        ? "bg-stark-accentMuted/45 text-stark-accent"
                        : "text-stark-muted hover:bg-stark-panel hover:text-stark-text"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="hidden md:inline">{item.label}</span>
                  </button>
                );
              })}

              <div className="my-2 border-t border-stark-border" />

              <Link
                href="/system"
                title="System Health"
                className={`flex items-center justify-center gap-2.5 rounded-starkSm px-2.5 py-2 font-sans text-xs font-medium transition-colors md:justify-start ${
                  isSystemPage
                    ? "bg-stark-accentMuted/45 text-stark-accent"
                    : "text-stark-muted hover:bg-stark-panel hover:text-stark-text"
                }`}
              >
                <Activity className="h-4 w-4 shrink-0" />
                <span className="hidden md:inline">System Health</span>
              </Link>
            </nav>

            <div className="hidden border-t border-stark-border pt-3 md:block">
              <div className="rounded-starkSm bg-stark-panel/70 px-2.5 py-2 font-sans text-[11px] text-stark-dim">
                <div className="font-medium text-stark-muted">3D Studio Workspace</div>
                <div className="mt-0.5 font-mono text-[10px] stark-tabular">
                  +Y Up · Metric (m)
                </div>
              </div>
            </div>
          </aside>

          <main className="stark-grid-bg min-w-0 flex-1 overflow-y-auto p-5 md:p-7">
            <ErrorBoundary>{children}</ErrorBoundary>
          </main>
        </div>

        <CommandPalette />
      </div>
    </AuthGuard>
  );
}
