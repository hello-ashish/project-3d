"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { Project } from "@stark/shared-types";
import {
  ArrowDownAZ,
  ArrowUpAZ,
  Clock,
  FolderOpen,
  FolderPlus,
  LayoutGrid,
  LayoutTemplate,
  List,
  Plus,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";

import { DashboardShell } from "@/components/layout/DashboardShell";
import { ChangeCategoryModal } from "@/components/projects/ChangeCategoryModal";
import { CreateProjectModal } from "@/components/projects/CreateProjectModal";
import { DeleteProjectModal } from "@/components/projects/DeleteProjectModal";
import {
  ProjectCard,
  ProjectListRow,
} from "@/components/projects/ProjectCard";
import { RenameProjectModal } from "@/components/projects/RenameProjectModal";
import { PROJECT_CATEGORIES } from "@/components/projects/project-meta";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  SearchInput,
  Select,
  Skeleton,
  useToast,
} from "@/components/ui";
import {
  getLibraryAssetModelUrl,
  getLibraryAssetThumbnailUrl,
  getTemplateThumbnailUrl,
  resolveApiUrl,
} from "@/lib/api";
import { ModelThumbnail3D } from "@/components/library/ModelThumbnail3D";
import {
  useCreateProjectFromTemplateMutation,
  useDeletePersonalAssetMutation,
  useDuplicateProjectMutation,
  useLibraryAssetsQuery,
  useMyAssetsQuery,
  useProjectsQuery,
  useTemplatesQuery,
} from "@/lib/queries";
import {
  useWorkspaceStore,
  type ProjectSortField,
} from "@/stores/workspace-store";

export default function ProjectsDashboardPage() {
  return (
    <DashboardShell>
      <ProjectsDashboardContent />
    </DashboardShell>
  );
}

function ProjectsDashboardContent() {
  const router = useRouter();
  const toast = useToast();

  const viewMode = useWorkspaceStore((s) => s.viewMode);
  const dashboardSection = useWorkspaceStore((s) => s.dashboardSection);
  const searchQuery = useWorkspaceStore((s) => s.searchQuery);
  const sortBy = useWorkspaceStore((s) => s.sortBy);
  const sortOrder = useWorkspaceStore((s) => s.sortOrder);
  const createModalOpen = useWorkspaceStore((s) => s.createModalOpen);
  const favoriteProjectIds = useWorkspaceStore((s) => s.favoriteProjectIds);

  const setViewMode = useWorkspaceStore((s) => s.setViewMode);
  const setDashboardSection = useWorkspaceStore((s) => s.setDashboardSection);
  const setSearchQuery = useWorkspaceStore((s) => s.setSearchQuery);
  const setSortBy = useWorkspaceStore((s) => s.setSortBy);
  const toggleSortOrder = useWorkspaceStore((s) => s.toggleSortOrder);
  const setCreateModalOpen = useWorkspaceStore((s) => s.setCreateModalOpen);
  const toggleFavoriteProjectId = useWorkspaceStore((s) => s.toggleFavoriteProjectId);
  const hydratePreferences = useWorkspaceStore((s) => s.hydratePreferences);

  useEffect(() => {
    hydratePreferences();
  }, [hydratePreferences]);

  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [renameTarget, setRenameTarget] = useState<Project | null>(null);
  const [categoryTarget, setCategoryTarget] = useState<Project | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);

  const [templateSearch, setTemplateSearch] = useState("");
  const [assetSearch, setAssetSearch] = useState("");
  const [librarySearch, setLibrarySearch] = useState("");

  const projectsQuery = useProjectsQuery({
    search: searchQuery,
    sortBy,
    sortOrder,
    status: "active",
  });
  const duplicateMutation = useDuplicateProjectMutation();

  const templatesQuery = useTemplatesQuery({
    q: templateSearch.trim() || undefined,
  });
  const createFromTplMutation = useCreateProjectFromTemplateMutation();

  const myAssetsQuery = useMyAssetsQuery({ q: assetSearch.trim() || undefined });
  const deletePersonalAsset = useDeletePersonalAssetMutation();

  const libraryQuery = useLibraryAssetsQuery({
    q: librarySearch.trim() || undefined,
    page: 1,
    pageSize: 24,
  });

  const allProjects = useMemo(
    () => projectsQuery.data?.items ?? [],
    [projectsQuery.data?.items]
  );

  const filteredProjects = useMemo(() => {
    if (categoryFilter === "all") return allProjects;
    if (categoryFilter === "favorites") {
      return allProjects.filter((p) => favoriteProjectIds.includes(p.id));
    }
    return allProjects.filter((p) => p.category === categoryFilter);
  }, [allProjects, categoryFilter, favoriteProjectIds]);

  const recentProjects = useMemo(
    () =>
      [...allProjects]
        .sort(
          (a, b) =>
            new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime()
        )
        .slice(0, 6),
    [allProjects]
  );

  const handleDuplicate = async (project: Project) => {
    try {
      const copy = await duplicateMutation.mutateAsync(project.id);
      toast.success("Project duplicated", `Created "${copy.project.name}".`);
    } catch (err) {
      toast.error(
        "Duplicate failed",
        err instanceof Error ? err.message : undefined
      );
    }
  };

  const handleCreateFromTemplate = async (templateId: string, templateName: string) => {
    try {
      const created = await createFromTplMutation.mutateAsync({
        templateId,
        name: `${templateName} Studio`,
        unitSystem: "meter",
      });
      toast.success("Workspace created", `Opened ${templateName}.`);
      router.push(`/projects/${created.project.id}`);
    } catch (err) {
      toast.error(
        "Template creation failed",
        err instanceof Error ? err.message : undefined
      );
    }
  };

  return (
    <>
      <div className="mx-auto flex max-w-7xl flex-col gap-6">
        {/* Top Studio Hero / Welcome Banner */}
        <section className="flex flex-col justify-between gap-4 rounded-starkLg border border-stark-border bg-stark-surface/90 p-5 md:flex-row md:items-center">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <h1 className="font-sans text-xl font-semibold tracking-tight text-stark-text">
                {dashboardSection === "projects"
                  ? "STARK Design Studio"
                  : dashboardSection === "recent"
                    ? "Recent Work"
                    : dashboardSection === "templates"
                      ? "3D Starter Templates"
                      : dashboardSection === "my_assets"
                        ? "My Assets (Personal Library)"
                        : "Built-In 3D Elements Library"}
              </h1>
              <Badge tone="accent">
                {allProjects.length} Workspace{allProjects.length === 1 ? "" : "s"}
              </Badge>
            </div>
            <p className="font-sans text-xs text-stark-muted">
              Build 3D scenes from parametric architecture, real-world models, starter templates, AI design assistance, and photo reconstruction.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="md"
              onClick={() => setDashboardSection("templates")}
            >
              <LayoutTemplate className="h-4 w-4 text-stark-accent" />
              <span>Browse Templates</span>
            </Button>
            <Button
              variant="primary"
              size="md"
              onClick={() => setCreateModalOpen(true)}
            >
              <Plus className="h-4 w-4" />
              <span>Create Project</span>
            </Button>
          </div>
        </section>

        {/* SECTION: TEMPLATES */}
        {dashboardSection === "templates" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SearchInput
                value={templateSearch}
                onChange={setTemplateSearch}
                placeholder="Search room, house, interior, or studio templates..."
                className="w-full sm:w-80"
              />
              <Button variant="ghost" size="sm" onClick={() => setDashboardSection("projects")}>
                Back to Projects
              </Button>
            </div>

            {templatesQuery.isLoading ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {Array.from({ length: 6 }).map((_, idx) => (
                  <Skeleton key={idx} className="h-56 w-full" />
                ))}
              </div>
            ) : (templatesQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                icon={<LayoutTemplate className="h-5 w-5" />}
                title="No matching templates"
                description="Try clearing your template filter or create a blank 3D workspace."
                action={
                  <Button variant="primary" size="sm" onClick={() => setCreateModalOpen(true)}>
                    Create Blank Project
                  </Button>
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {(templatesQuery.data?.items ?? []).map((tpl) => (
                  <Card key={tpl.id} interactive className="flex flex-col overflow-hidden">
                    <div className="relative h-36 border-b border-stark-border bg-stark-surface">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={getTemplateThumbnailUrl(tpl.id)}
                        alt={tpl.name}
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                      <span className="absolute left-2.5 top-2.5 rounded border border-stark-border bg-stark-canvas/85 px-2 py-0.5 font-sans text-[10px] font-medium capitalize text-stark-accent">
                        {tpl.category}
                      </span>
                    </div>
                    <div className="flex flex-1 flex-col gap-2 p-3.5">
                      <div className="font-sans text-sm font-semibold text-stark-text">
                        {tpl.name}
                      </div>
                      <p className="line-clamp-2 flex-1 font-sans text-xs text-stark-muted">
                        {tpl.description}
                      </p>
                      <div className="flex items-center justify-between pt-2">
                        <span className="font-mono text-[11px] text-stark-dim stark-tabular">
                          {tpl.objectCount} objects · {tpl.dimensions?.width ?? "-"}×{tpl.dimensions?.length ?? "-"}m
                        </span>
                        <Button
                          variant="primary"
                          size="xs"
                          loading={createFromTplMutation.isPending}
                          onClick={() => void handleCreateFromTemplate(tpl.id, tpl.name)}
                        >
                          Use Template
                        </Button>
                      </div>
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </section>
        )}

        {/* SECTION: MY ASSETS (PERSONAL LIBRARY) */}
        {dashboardSection === "my_assets" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SearchInput
                value={assetSearch}
                onChange={setAssetSearch}
                placeholder="Search personal imported 3D assets..."
                className="w-full sm:w-80"
              />
              <p className="font-sans text-xs text-stark-muted">
                Open any project workspace to insert your personal assets or import GLB/glTF/OBJ/STL/PLY files.
              </p>
            </div>

            {myAssetsQuery.isLoading ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {Array.from({ length: 4 }).map((_, idx) => (
                  <Skeleton key={idx} className="h-48 w-full" />
                ))}
              </div>
            ) : (myAssetsQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                icon={<FolderOpen className="h-5 w-5" />}
                title="Personal asset library is empty"
                description="Import GLB, glTF, OBJ, STL, or PLY models inside any 3D workspace, or save any scene group to My Assets."
                action={
                  <Button variant="primary" size="sm" onClick={() => setCreateModalOpen(true)}>
                    Open a Workspace to Import
                  </Button>
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {(myAssetsQuery.data?.items ?? []).map((item) => (
                  <Card key={item.id} className="flex flex-col overflow-hidden">
                    <div className="relative aspect-[4/3] w-full shrink-0 border-b border-stark-border bg-stark-surface">
                      <ModelThumbnail3D
                        assetId={item.id}
                        name={item.name}
                        version={item.version}
                        categoryLabel={item.sourceFormat || item.categoryId}
                        modelUrl={
                          resolveApiUrl(item.modelUrl) ??
                          getLibraryAssetModelUrl(item.id, null, "low")
                        }
                        fallbackThumbnailUrl={resolveApiUrl(item.thumbnailUrl)}
                      />
                    </div>
                    <div className="flex flex-1 flex-col gap-1.5 p-3">
                      <div className="truncate font-sans text-xs font-semibold text-stark-text">
                        {item.name}
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-stark-dim">
                        <span className="capitalize">{item.categoryId}</span>
                        <span className="font-mono stark-tabular">
                          {item.polygonCount.toLocaleString()} tris
                        </span>
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <Badge tone="neutral">
                          {(item.sourceFormat || item.assetType).toUpperCase()}
                        </Badge>
                        <button
                          type="button"
                          onClick={() => {
                            deletePersonalAsset.mutate(item.id, {
                              onSuccess: () =>
                                toast.success("Asset removed", `${item.name} deleted.`),
                            });
                          }}
                          className="rounded p-1 text-stark-dim hover:bg-stark-fault/10 hover:text-stark-fault"
                          aria-label={`Delete ${item.name}`}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </section>
        )}

        {/* SECTION: BUILT-IN ASSET LIBRARY OVERVIEW */}
        {dashboardSection === "library" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SearchInput
                value={librarySearch}
                onChange={setLibrarySearch}
                placeholder="Search built-in 3D primitives, walls, furniture, vehicles..."
                className="w-full sm:w-80"
              />
              <span className="font-sans text-xs text-stark-muted">
                {libraryQuery.data?.total ?? 0} reusable 3D catalog elements available inside every workspace
              </span>
            </div>

            {libraryQuery.isLoading ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                {Array.from({ length: 12 }).map((_, idx) => (
                  <Skeleton key={idx} className="h-36 w-full" />
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                {(libraryQuery.data?.items ?? []).map((item) => (
                  <Card key={item.id} interactive className="group flex flex-col overflow-hidden">
                    <div className="relative aspect-[4/3] w-full shrink-0 border-b border-stark-border bg-stark-surface">
                      <ModelThumbnail3D
                        assetId={item.id}
                        name={item.name}
                        version={item.version}
                        categoryLabel={item.categoryId}
                        modelUrl={getLibraryAssetModelUrl(item.id, null, "low")}
                        fallbackThumbnailUrl={getLibraryAssetThumbnailUrl(item.id)}
                      />
                    </div>
                    <div className="space-y-1 p-2.5">
                      <div className="truncate font-sans text-xs font-medium text-stark-text">
                        {item.name}
                      </div>
                      <div className="flex items-center justify-between text-[10px] text-stark-dim">
                        <span className="capitalize">{item.categoryId}</span>
                        <span className="font-mono stark-tabular">
                          {item.polygonCount.toLocaleString()}t
                        </span>
                      </div>
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </section>
        )}

        {/* SECTION: PROJECTS OR RECENT WORK */}
        {(dashboardSection === "projects" || dashboardSection === "recent") && (
          <>
            {/* Quick-Start Templates Row on main Projects view */}
            {dashboardSection === "projects" &&
              (templatesQuery.data?.items ?? []).length > 0 && (
                <section className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Sparkles className="h-4 w-4 text-stark-accent" />
                      <h2 className="font-sans text-xs font-semibold uppercase tracking-wider text-stark-muted">
                        Quick-Start 3D Templates
                      </h2>
                    </div>
                    <button
                      type="button"
                      onClick={() => setDashboardSection("templates")}
                      className="font-sans text-xs text-stark-accent hover:underline"
                    >
                      View all {templatesQuery.data?.total ?? ""} templates
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                    {(templatesQuery.data?.items ?? []).slice(0, 4).map((tpl) => (
                      <button
                        key={tpl.id}
                        type="button"
                        onClick={() => void handleCreateFromTemplate(tpl.id, tpl.name)}
                        className="group flex items-center gap-3 rounded-starkMd border border-stark-border bg-stark-panel p-2 text-left transition-colors hover:border-stark-accent/60 hover:bg-stark-elevated"
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={getTemplateThumbnailUrl(tpl.id)}
                          alt={tpl.name}
                          loading="lazy"
                          className="h-12 w-16 shrink-0 rounded border border-stark-border object-cover"
                        />
                        <div className="min-w-0">
                          <div className="truncate font-sans text-xs font-semibold text-stark-text group-hover:text-stark-accent">
                            {tpl.name}
                          </div>
                          <div className="font-sans text-[11px] capitalize text-stark-dim">
                            {tpl.category} · {tpl.objectCount} items
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </section>
              )}

            {/* Recent Work Horizontal Strip */}
            {dashboardSection === "projects" && recentProjects.length > 0 && (
              <section className="space-y-2.5">
                <div className="flex items-center gap-2">
                  <Clock className="h-3.5 w-3.5 text-stark-muted" />
                  <h2 className="font-sans text-xs font-semibold uppercase tracking-wider text-stark-muted">
                    Recent Work
                  </h2>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {recentProjects.slice(0, 3).map((proj) => (
                    <Link
                      key={proj.id}
                      href={`/projects/${proj.id}`}
                      className="flex items-center justify-between rounded-starkMd border border-stark-border bg-stark-panel/80 px-3.5 py-2.5 transition-colors hover:border-stark-borderStrong hover:bg-stark-elevated"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-sans text-xs font-semibold text-stark-text">
                          {proj.name}
                        </div>
                        <div className="mt-0.5 font-sans text-[11px] capitalize text-stark-dim">
                          {proj.category} · {proj.unitSystem}
                        </div>
                      </div>
                      <Badge tone="accent">Resume</Badge>
                    </Link>
                  ))}
                </div>
              </section>
            )}

            {/* Filter + Sort Bar */}
            <section className="flex flex-col gap-3 rounded-starkMd border border-stark-border bg-stark-panel/75 p-3.5 md:flex-row md:items-center md:justify-between">
              <SearchInput
                value={searchQuery}
                onChange={setSearchQuery}
                aria-label="Search projects"
                placeholder="Search projects by name or description..."
                className="flex-1 md:max-w-md"
              />

              <div className="flex flex-wrap items-center gap-2">
                <Select
                  aria-label="Filter by category"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="w-36"
                >
                  <option value="all">All Categories</option>
                  <option value="favorites">★ Favorites ({favoriteProjectIds.length})</option>
                  {PROJECT_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </Select>

                <Select
                  id="sort-field"
                  aria-label="Sort projects"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as ProjectSortField)}
                  className="w-36"
                >
                  <option value="updated_at">Last Modified</option>
                  <option value="name">Project Name</option>
                  <option value="created_at">Created Date</option>
                </Select>

                <Button
                  size="sm"
                  variant="secondary"
                  onClick={toggleSortOrder}
                  aria-label={`Sort order: ${sortOrder}`}
                >
                  {sortOrder === "asc" ? (
                    <ArrowUpAZ className="h-3.5 w-3.5" />
                  ) : (
                    <ArrowDownAZ className="h-3.5 w-3.5" />
                  )}
                  <span className="uppercase">{sortOrder}</span>
                </Button>

                <div className="flex rounded-starkSm border border-stark-borderStrong bg-stark-surface p-0.5">
                  <button
                    type="button"
                    aria-label="Grid view"
                    onClick={() => setViewMode("grid")}
                    className={`rounded p-1 transition-colors ${viewMode === "grid"
                      ? "bg-stark-elevated text-stark-accent"
                      : "text-stark-muted hover:text-stark-text"
                      }`}
                  >
                    <LayoutGrid className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label="List view"
                    onClick={() => setViewMode("list")}
                    className={`rounded p-1 transition-colors ${viewMode === "list"
                      ? "bg-stark-elevated text-stark-accent"
                      : "text-stark-muted hover:text-stark-text"
                      }`}
                  >
                    <List className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </section>

            {/* Main Projects Grid / List */}
            {projectsQuery.isLoading ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {Array.from({ length: 6 }).map((_, idx) => (
                  <Skeleton key={idx} className="h-56 w-full" />
                ))}
              </div>
            ) : projectsQuery.isError ? (
              <EmptyState
                title="Unable to load projects"
                description={
                  projectsQuery.error instanceof Error
                    ? projectsQuery.error.message
                    : "Please verify the backend API connection."
                }
                action={
                  <Button variant="primary" size="sm" onClick={() => void projectsQuery.refetch()}>
                    Retry
                  </Button>
                }
              />
            ) : (dashboardSection === "recent" ? recentProjects : filteredProjects).length === 0 ? (
              searchQuery || categoryFilter !== "all" ? (
                <EmptyState
                  icon={<Star className="h-5 w-5" />}
                  title="No matching workspaces"
                  description="No projects matched your active search or category filter."
                  action={
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => {
                        setSearchQuery("");
                        setCategoryFilter("all");
                      }}
                    >
                      Clear Filters
                    </Button>
                  }
                />
              ) : (
                <EmptyState
                  icon={<FolderPlus className="h-6 w-6" />}
                  title="Welcome to STARK INTERFACE"
                  description="Start a blank 3D metric workspace or launch from a starter architectural template to design rooms, buildings, furniture, or reconstructed captures."
                  action={
                    <Button variant="primary" size="md" onClick={() => setCreateModalOpen(true)}>
                      <Plus className="h-4 w-4" />
                      <span>Create First Project</span>
                    </Button>
                  }
                  secondaryAction={
                    <Button variant="outline" size="md" onClick={() => setDashboardSection("templates")}>
                      <LayoutTemplate className="h-4 w-4" />
                      <span>Explore Templates</span>
                    </Button>
                  }
                />
              )
            ) : viewMode === "grid" ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {(dashboardSection === "recent" ? recentProjects : filteredProjects).map(
                  (project) => (
                    <ProjectCard
                      key={project.id}
                      project={project}
                      isFavorite={favoriteProjectIds.includes(project.id)}
                      onToggleFavorite={toggleFavoriteProjectId}
                      onRename={setRenameTarget}
                      onDuplicate={(p) => void handleDuplicate(p)}
                      onChangeCategory={setCategoryTarget}
                      onDelete={setDeleteTarget}
                    />
                  )
                )}
              </div>
            ) : (
              <div className="space-y-2">
                {(dashboardSection === "recent" ? recentProjects : filteredProjects).map(
                  (project) => (
                    <ProjectListRow
                      key={project.id}
                      project={project}
                      isFavorite={favoriteProjectIds.includes(project.id)}
                      onToggleFavorite={toggleFavoriteProjectId}
                      onRename={setRenameTarget}
                      onDuplicate={(p) => void handleDuplicate(p)}
                      onChangeCategory={setCategoryTarget}
                      onDelete={setDeleteTarget}
                    />
                  )
                )}
              </div>
            )}
          </>
        )}
      </div>

      <CreateProjectModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
      />
      <RenameProjectModal
        project={renameTarget}
        onClose={() => setRenameTarget(null)}
      />
      <ChangeCategoryModal
        project={categoryTarget}
        onClose={() => setCategoryTarget(null)}
      />
      <DeleteProjectModal
        project={deleteTarget}
        onClose={() => setDeleteTarget(null)}
      />
    </>
  );
}
