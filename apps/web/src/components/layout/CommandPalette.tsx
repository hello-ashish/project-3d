"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Activity,
  Box,
  Compass,
  Download,
  FolderKanban,
  LayoutTemplate,
  Library,
  Maximize2,
  Moon,
  Plus,
  Search,
  Sparkles,
  Sun,
  UserCheck,
} from "lucide-react";

import {
  isEditableTarget,
} from "@/components/workspace/workspace-shortcuts";
import {
  useInstantiateLibraryAssetMutation,
  useLibraryAssetsQuery,
  useProjectsQuery,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { useThemeStore } from "@/stores/theme-store";
import { useToast } from "@/components/ui/Toast";

interface CommandItem {
  id: string;
  group: "Actions" | "Navigation" | "Projects" | "3D Elements";
  label: string;
  subtitle?: string;
  shortcut?: string;
  icon: ReactNode;
  run: () => void;
}

export function CommandPalette({
  activeProjectId,
  onOpenExportGlb,
  onStartReconstruction,
  disableGlobalShortcut = false,
}: {
  activeProjectId?: string | null;
  onOpenExportGlb?: () => void;
  onStartReconstruction?: () => void;
  disableGlobalShortcut?: boolean;
}) {
  const router = useRouter();
  const toast = useToast();
  const open = useWorkspaceStore((s) => s.commandPaletteOpen);
  const setOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const setDashboardSection = useWorkspaceStore((s) => s.setDashboardSection);
  const setCreateModalOpen = useWorkspaceStore((s) => s.setCreateModalOpen);
  const rightPanelOpen = useWorkspaceStore((s) => s.rightPanelOpen);
  const toggleRightPanel = useWorkspaceStore((s) => s.toggleRightPanel);
  const setLeftPanelOpen = useWorkspaceStore((s) => s.setLeftPanelOpen);
  const setRightTab = useWorkspaceStore((s) => s.setRightTab);
  const setLeftTab = useWorkspaceStore((s) => s.setLeftTab);
  const toggleFullscreenMode = useWorkspaceStore((s) => s.toggleFullscreenMode);
  const setSelectedNodeId = useWorkspaceStore((s) => s.setSelectedNodeId);
  const setImportModelModalOpen = useWorkspaceStore((s) => s.setImportModelModalOpen);
  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  const [query, setQuery] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);

  const projectsQuery = useProjectsQuery({
    search: "",
    sortBy: "updated_at",
    sortOrder: "desc",
    status: "active",
  });
  const catalogQuery = useLibraryAssetsQuery({
    q: query.trim() || undefined,
    page: 1,
    pageSize: 8,
  });
  const instantiateMutation = useInstantiateLibraryAssetMutation(activeProjectId ?? "");

  useEffect(() => {
    if (disableGlobalShortcut && !open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && open) {
        e.preventDefault();
        setOpen(false);
        return;
      }
      if (disableGlobalShortcut) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        if (
          isEditableTarget(e.target) ||
          isEditableTarget(document.activeElement)
        ) {
          return;
        }
        const otherDialogOpen = Array.from(
          document.querySelectorAll('[role="dialog"][aria-modal="true"]')
        ).some(
          (el) =>
            el instanceof HTMLElement &&
            el.getClientRects().length > 0 &&
            el.getAttribute("aria-label") !== "Command Palette"
        );
        if (otherDialogOpen && !open) return;
        e.preventDefault();
        setOpen(!open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, setOpen, disableGlobalShortcut]);

  const commands = useMemo<CommandItem[]>(() => {
    const items: CommandItem[] = [
      {
        id: "act-toggle-theme",
        group: "Actions",
        label: theme === "light" ? "Switch to Dark Mode" : "Switch to Light Mode",
        subtitle: "Toggle studio interface appearance theme",
        icon:
          theme === "light" ? (
            <Moon className="h-4 w-4 text-stark-accent" />
          ) : (
            <Sun className="h-4 w-4 text-amber-400" />
          ),
        run: toggleTheme,
      },
      {
        id: "act-new-project",
        group: "Actions",
        label: "Create New Project",
        subtitle: "Open blank workspace or starter 3D template",
        icon: <Plus className="h-4 w-4 text-stark-accent" />,
        run: () => {
          router.push("/projects");
          setCreateModalOpen(true);
        },
      },
      {
        id: "nav-projects",
        group: "Navigation",
        label: "Projects Hub",
        subtitle: "Browse all workspaces",
        icon: <FolderKanban className="h-4 w-4 text-stark-muted" />,
        run: () => {
          setDashboardSection("projects");
          router.push("/projects");
        },
      },
      {
        id: "nav-templates",
        group: "Navigation",
        label: "3D Templates Library",
        subtitle: "Start from rooms, interiors, and layouts",
        icon: <LayoutTemplate className="h-4 w-4 text-stark-muted" />,
        run: () => {
          if (activeProjectId) {
            setLeftTab("templates");
            setLeftPanelOpen(true);
          } else {
            setDashboardSection("templates");
            router.push("/projects");
          }
        },
      },
      {
        id: "nav-my-assets",
        group: "Navigation",
        label: "My Assets (Personal Library)",
        subtitle: "Open uploaded models and saved assemblies",
        icon: <UserCheck className="h-4 w-4 text-stark-muted" />,
        run: () => {
          setDashboardSection("my_assets");
          if (!activeProjectId) {
            router.push("/projects");
          } else {
            setLeftTab("my_assets");
            setLeftPanelOpen(true);
          }
        },
      },
      {
        id: "nav-library",
        group: "Navigation",
        label: "Open Elements Library",
        subtitle: "Browse primitives, architecture & furniture",
        icon: <Library className="h-4 w-4 text-stark-muted" />,
        run: () => {
          if (activeProjectId) {
            setLeftTab("elements");
            setLeftPanelOpen(true);
          } else {
            setDashboardSection("library");
            router.push("/projects");
          }
        },
      },
      {
        id: "nav-health",
        group: "Navigation",
        label: "System Health & Telemetry",
        subtitle: "Inspect API, PostgreSQL, Redis & storage status",
        icon: <Activity className="h-4 w-4 text-stark-ok" />,
        run: () => router.push("/system"),
      },
    ];

    if (activeProjectId) {
      items.push(
        {
          id: "ws-toggle-inspector",
          group: "Actions",
          label: "Toggle Inspector Panel",
          subtitle: "Show or hide property & transform inspector",
          icon: <Compass className="h-4 w-4 text-stark-accent" />,
          run: () => {
            setRightTab("inspector");
            toggleRightPanel();
          },
        },
        {
          id: "ws-open-ai",
          group: "Actions",
          label: "Open AI Design Assistant",
          subtitle: "Generate or modify 3D layouts naturally",
          icon: <Sparkles className="h-4 w-4 text-stark-accent" />,
          run: () => {
            setRightTab("ai");
            if (!rightPanelOpen) toggleRightPanel();
          },
        },
        {
          id: "ws-import-3d",
          group: "Actions",
          label: "Import Custom 3D Model",
          subtitle: "Upload GLB, glTF, OBJ, STL, or PLY",
          icon: <Box className="h-4 w-4 text-stark-accent" />,
          run: () => setImportModelModalOpen(true),
        },
        {
          id: "ws-fullscreen",
          group: "Actions",
          label: "Toggle Fullscreen Viewport",
          subtitle: "Maximize 3D canvas workspace",
          icon: <Maximize2 className="h-4 w-4 text-stark-muted" />,
          run: () => toggleFullscreenMode(),
        }
      );

      if (onOpenExportGlb) {
        items.push({
          id: "ws-export-glb",
          group: "Actions",
          label: "Export Scene as GLB",
          subtitle: "Download compiled binary glTF 2.0",
          icon: <Download className="h-4 w-4 text-stark-accent" />,
          run: onOpenExportGlb,
        });
      }

      if (onStartReconstruction) {
        items.push({
          id: "ws-recon",
          group: "Actions",
          label: "Open 3D Reconstruction",
          subtitle: "Switch to photo-to-3D reconstruction panel",
          icon: <Activity className="h-4 w-4 text-stark-warn" />,
          run: onStartReconstruction,
        });
      }
    }

    for (const proj of (projectsQuery.data?.items ?? []).slice(0, 6)) {
      items.push({
        id: `proj-${proj.id}`,
        group: "Projects",
        label: proj.name,
        subtitle: `${proj.category} · ${proj.unitSystem}`,
        icon: <FolderKanban className="h-4 w-4 text-stark-accent" />,
        run: () => router.push(`/projects/${proj.id}`),
      });
    }

    if (activeProjectId) {
      for (const asset of catalogQuery.data?.items ?? []) {
        items.push({
          id: `asset-${asset.id}`,
          group: "3D Elements",
          label: `Insert ${asset.name}`,
          subtitle: `${asset.categoryId} · ${asset.polygonCount.toLocaleString()} tris`,
          icon: <Box className="h-4 w-4 text-stark-accent" />,
          run: () => {
            void instantiateMutation
              .mutateAsync({ assetId: asset.id, lod: "high" })
              .then((res) => {
                setSelectedNodeId(res.insertedNodeId);
                toast.success(`Inserted ${asset.name}`);
              })
              .catch((err) => {
                toast.error(
                  "Insert failed",
                  err instanceof Error ? err.message : undefined
                );
              });
          },
        });
      }
    }

    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (it) =>
        it.label.toLowerCase().includes(q) ||
        (it.subtitle && it.subtitle.toLowerCase().includes(q)) ||
        it.group.toLowerCase().includes(q)
    );
  }, [
    activeProjectId,
    catalogQuery.data?.items,
    instantiateMutation,
    onOpenExportGlb,
    onStartReconstruction,
    projectsQuery.data?.items,
    query,
    rightPanelOpen,
    router,
    setCreateModalOpen,
    setDashboardSection,
    setImportModelModalOpen,
    setLeftPanelOpen,
    setLeftTab,
    setRightTab,
    setSelectedNodeId,
    theme,
    toast,
    toggleFullscreenMode,
    toggleRightPanel,
    toggleTheme,
  ]);

  if (!open) return null;

  const clampedIdx = Math.min(selectedIdx, Math.max(0, commands.length - 1));

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Command Palette"
      onClick={() => setOpen(false)}
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/70 px-4 pt-[12vh] backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl overflow-hidden rounded-starkLg border border-stark-borderStrong bg-stark-panel shadow-2xl"
      >
        <div className="flex items-center gap-2.5 border-b border-stark-border bg-stark-surface px-4 py-3">
          <Search className="h-4 w-4 text-stark-accent" />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIdx(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSelectedIdx((i) => Math.min(commands.length - 1, i + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSelectedIdx((i) => Math.max(0, i - 1));
              } else if (e.key === "Enter" && commands[clampedIdx]) {
                e.preventDefault();
                const target = commands[clampedIdx];
                setOpen(false);
                setQuery("");
                target.run();
              }
            }}
            placeholder="Search projects, 3D elements, tools, or actions..."
            aria-label="Search command palette"
            className="flex-1 bg-transparent font-sans text-sm text-stark-text placeholder:text-stark-dim focus:outline-none"
          />
          <kbd className="rounded border border-stark-border px-1.5 py-0.5 font-mono text-[10px] text-stark-dim">
            ESC
          </kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-2">
          {commands.length === 0 ? (
            <div className="px-4 py-8 text-center font-sans text-xs text-stark-muted">
              No matching commands, projects, or assets for &ldquo;{query}&rdquo;.
            </div>
          ) : (
            <div className="space-y-1">
              {commands.map((cmd, idx) => (
                <button
                  key={cmd.id}
                  type="button"
                  onMouseEnter={() => setSelectedIdx(idx)}
                  onClick={() => {
                    setOpen(false);
                    setQuery("");
                    cmd.run();
                  }}
                  className={`flex w-full items-center justify-between gap-3 rounded-starkSm px-3 py-2 text-left transition-colors ${
                    idx === clampedIdx
                      ? "bg-stark-accentMuted/45 text-stark-text"
                      : "text-stark-muted hover:bg-stark-elevated"
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    {cmd.icon}
                    <div className="min-w-0">
                      <div className="truncate font-sans text-xs font-medium text-stark-text">
                        {cmd.label}
                      </div>
                      {cmd.subtitle && (
                        <div className="truncate font-sans text-[11px] text-stark-dim">
                          {cmd.subtitle}
                        </div>
                      )}
                    </div>
                  </div>
                  <span className="shrink-0 rounded bg-stark-surface px-1.5 py-0.5 font-sans text-[10px] text-stark-dim">
                    {cmd.group}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
