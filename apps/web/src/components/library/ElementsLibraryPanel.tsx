"use client";

import { useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Eye,
  Heart,
  MoreHorizontal,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import { Popover } from "@/components/ui";
import {
  getLibraryAssetModelUrl,
  getLibraryAssetThumbnailUrl,
  type LibraryAssetItem,
} from "@/lib/api";
import {
  useInstantiateLibraryAssetMutation,
  useLibraryAssetsQuery,
  useLibraryCategoriesQuery,
  useReplaceAllComponentInstancesMutation,
  useReplaceNodeAssetMutation,
  useToggleLibraryFavoriteMutation,
} from "@/lib/queries";
import { inferDefaultPlacementMode } from "@/components/viewport/manipulation-math";
import { ModelThumbnail3D } from "./ModelThumbnail3D";
import {
  useWorkspaceStore,
  type LibraryQuickFilter,
  type LibrarySortOption,
} from "@/stores/workspace-store";

export { inferDefaultPlacementMode };

export function ElementsLibraryPanel({
  projectId,
}: {
  projectId: string;
}) {
  const {
    pendingPlacementAsset,
    replaceTargetNodeId,
    replaceTargetScope,
    replaceSourceAssetDefId,
    selectedNodeId,
    modelLodLevel,
    librarySearchState,
    setModelLodLevel,
    setPendingPlacementAsset,
    setReplaceTargetNodeId,
    setPreviewLibraryAssetId,
    setImportModelModalOpen,
    setSelectedNodeId,
    setCenterTab,
    setLibrarySearchState,
    resetLibrarySearchState,
    setSaveStatus,
  } = useWorkspaceStore();

  const {
    q: searchText,
    category: selectedCategory,
    subcategory: selectedSubcategory,
    assetType: assetTypeFilter,
    license: licenseFilter,
    format: formatFilter,
    quickFilter,
    sort: sortOption,
    page,
  } = librarySearchState;

  const categoriesQuery = useLibraryCategoriesQuery();
  const categories = categoriesQuery.data?.categories ?? [];

  const activeCategoryObj = categories.find((c) => c.id === selectedCategory);
  const subcategories = activeCategoryObj?.subcategories ?? [];

  const effectiveSort: LibrarySortOption =
    quickFilter === "new" && sortOption === "popular" ? "newest" : sortOption;

  const assetsQuery = useLibraryAssetsQuery({
    q: searchText.trim() || undefined,
    category: selectedCategory,
    subcategory: selectedSubcategory,
    assetType: assetTypeFilter,
    license: licenseFilter,
    format: formatFilter,
    filter: quickFilter,
    projectId,
    sort: effectiveSort,
    page,
    pageSize: 12,
  });

  const toggleFavMutation = useToggleLibraryFavoriteMutation();
  const instantiateMutation = useInstantiateLibraryAssetMutation(projectId);
  const replaceAssetMutation = useReplaceNodeAssetMutation(projectId);
  const replaceAllMutation = useReplaceAllComponentInstancesMutation(projectId);

  const items = assetsQuery.data?.items ?? [];
  const interactionMode = useWorkspaceStore((s) => s.interactionMode);
  const setLeftTab = useWorkspaceStore((s) => s.setLeftTab);
  const [showTechFilters, setShowTechFilters] = useState(false);

  const total = assetsQuery.data?.total ?? 0;
  const totalPages = assetsQuery.data?.totalPages ?? 1;

  const handleCategoryChange = (catId: string) => {
    setLibrarySearchState({
      category: catId,
      subcategory: "all",
      page: 1,
    });
  };

  const toPlacementPayload = (item: LibraryAssetItem) => ({
    assetId: item.id,
    slug: item.slug,
    name: item.name,
    modelUrl: getLibraryAssetModelUrl(item.id, null, modelLodLevel),
    dimensions: {
      width: Number(item.defaultDimensions.width ?? 1.0),
      height: Number(item.defaultDimensions.height ?? 1.0),
      depth: Number(item.defaultDimensions.depth ?? 1.0),
    },
    defaultPlacementMode: inferDefaultPlacementMode(item),
    rotationOffsetDeg: 0,
  });

  const handleQuickAdd = async (item: LibraryAssetItem) => {
    if (
      instantiateMutation.isPending ||
      replaceAssetMutation.isPending ||
      replaceAllMutation.isPending
    ) {
      return;
    }
    setSaveStatus("saving");
    try {
      if (replaceTargetNodeId) {
        if (replaceTargetScope === "all" && replaceSourceAssetDefId) {
          await replaceAllMutation.mutateAsync({
            sourceAssetDefinitionId: replaceSourceAssetDefId,
            targetLibraryAssetId: item.id,
            preserveMaterials: true,
          });
        } else {
          await replaceAssetMutation.mutateAsync({
            nodeId: replaceTargetNodeId,
            input: {
              libraryAssetId: item.id,
              preserveName: false,
              preserveMaterials: true,
            },
          });
        }
        setCenterTab("viewport");
        setSaveStatus("saved");
        return;
      }
      const res = await instantiateMutation.mutateAsync({
        assetId: item.id,
        lod: modelLodLevel,
      });
      setCenterTab("viewport");
      setSelectedNodeId(res.insertedNodeId);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to apply 3D element"
      );
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 font-sans text-xs">
      {replaceTargetNodeId && (
        <div className="flex shrink-0 items-center justify-between gap-2 rounded-starkSm border border-stark-accent bg-stark-accentMuted/40 px-2.5 py-1.5 text-[11px]">
          <span className="font-medium text-stark-accent">
            {replaceTargetScope === "all"
              ? "Pick an element to replace ALL compatible instances"
              : "Pick an element to replace the selected object"}
          </span>
          <button
            type="button"
            onClick={() => setReplaceTargetNodeId(null)}
            className="rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-[10px] text-stark-text hover:border-stark-accent"
          >
            Cancel
          </button>
        </div>
      )}
      {/* Quick Actions Bar: Catalog vs My Assets vs Import */}
      <div className="flex shrink-0 items-center gap-1 border-b border-stark-border pb-2">
        <button
          type="button"
          onClick={() => setLeftTab("elements")}
          className="flex-1 rounded-starkSm border border-stark-accent bg-stark-accentMuted/40 px-2 py-1 text-[11px] font-medium text-stark-accent transition-colors"
        >
          Catalog
        </button>
        <button
          type="button"
          onClick={() => setLeftTab("my_assets")}
          className="flex-1 rounded-starkSm border border-stark-border bg-stark-panel px-2 py-1 text-[11px] font-medium text-stark-muted transition-colors hover:border-stark-borderStrong hover:text-stark-text"
        >
          My Assets
        </button>
        <button
          type="button"
          title="Import custom 3D model"
          onClick={() => setImportModelModalOpen(true)}
          className="rounded-starkSm border border-cyan-500/50 bg-cyan-500/10 px-2 py-1 text-[11px] font-medium text-cyan-300 transition-colors hover:bg-cyan-500/20"
        >
          + Import
        </button>
      </div>

      {/* Search Bar */}
      <div className="relative shrink-0">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stark-dim" />
        <input
          type="text"
          value={searchText}
          onChange={(e) => {
            setLibrarySearchState({ q: e.target.value, page: 1 });
          }}
          placeholder="Search 3D elements (sofa, chair, wall, door...)"
          aria-label="Search 3D elements"
          className="w-full rounded-starkSm border border-stark-borderStrong bg-stark-panel py-1.5 pl-8 pr-7 text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
        />
        {searchText && (
          <button
            type="button"
            onClick={() => {
              setLibrarySearchState({ q: "", page: 1 });
            }}
            aria-label="Clear library search"
            className="absolute right-2 top-1/2 -translate-y-1/2 text-stark-dim hover:text-stark-text"
          >
            <X className="h-3 w-3" />
          </button>
        )}
      </div>

      {/* Quick Filter Tabs (All / Favorites / Recent / Popular / New / Uploads) */}
      <div className="flex shrink-0 items-center gap-1 overflow-x-auto pb-0.5">
        {(
          [
            { id: "all", label: "All" },
            { id: "favorites", label: "Favorites" },
            { id: "recent", label: "Recent" },
            { id: "popular", label: "Popular" },
            { id: "new", label: "New" },
            { id: "user_uploads", label: "Uploads" },
          ] as Array<{ id: LibraryQuickFilter; label: string }>
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => {
              setLibrarySearchState({ quickFilter: tab.id, page: 1 });
            }}
            className={`shrink-0 rounded-starkSm border px-2 py-0.5 text-[10px] font-medium transition-colors ${quickFilter === tab.id
              ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
              : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
              }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Category Navigation (Compact horizontally scrollable strip so 3D previews dominate) */}
      <div className="shrink-0 space-y-1">
        <div className="flex items-center gap-1 overflow-x-auto pb-1">
          <button
            type="button"
            onClick={() => handleCategoryChange("all")}
            className={`shrink-0 rounded-starkSm border px-2 py-0.5 text-[10px] transition-colors ${selectedCategory === "all"
              ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
              : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
              }`}
          >
            All ({categoriesQuery.data?.totalAssets ?? 0})
          </button>
          {categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => handleCategoryChange(cat.id)}
              className={`shrink-0 rounded-starkSm border px-2 py-0.5 text-[10px] transition-colors ${selectedCategory === cat.id
                ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                }`}
            >
              {cat.name} ({cat.assetCount})
            </button>
          ))}
        </div>

        {subcategories.length > 0 && (
          <div className="flex items-center gap-1 overflow-x-auto border-t border-stark-border/60 pt-1">
            <button
              type="button"
              onClick={() => {
                setLibrarySearchState({ subcategory: "all", page: 1 });
              }}
              className={`shrink-0 rounded-starkSm border px-1.5 py-0.5 text-[9px] uppercase ${selectedSubcategory === "all"
                ? "border-cyan-500/60 bg-cyan-500/10 text-cyan-300"
                : "border-stark-border bg-stark-panel text-stark-dim hover:text-stark-text"
                }`}
            >
              All {activeCategoryObj?.name}
            </button>
            {subcategories.map((sub) => (
              <button
                key={sub.id}
                type="button"
                onClick={() => {
                  setLibrarySearchState({ subcategory: sub.id, page: 1 });
                }}
                className={`shrink-0 rounded-starkSm border px-1.5 py-0.5 text-[9px] ${selectedSubcategory === sub.id
                  ? "border-cyan-500/60 bg-cyan-500/10 text-cyan-300"
                  : "border-stark-border bg-stark-panel text-stark-dim hover:text-stark-text"
                  }`}
              >
                {sub.name}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Advanced Filter Toggle */}
      {interactionMode === "simple" && (
        <div className="flex shrink-0 items-center justify-between gap-2 text-[10px]">
          <span className="truncate text-stark-dim">
            Drag to scene or click to preview
          </span>
          <button
            type="button"
            onClick={() => setShowTechFilters((v) => !v)}
            className="shrink-0 text-stark-muted underline-offset-2 hover:text-stark-accent hover:underline"
          >
            {showTechFilters ? "Hide filters" : "More filters"}
          </button>
        </div>
      )}

          {(interactionMode === "advanced" || showTechFilters) && (
            <>
              {/* Object Type Filter & Sort */}
              <div className="grid grid-cols-2 gap-1.5">
                <select
                  aria-label="Filter by object type"
                  value={assetTypeFilter}
                  onChange={(e) => {
                    setLibrarySearchState({ assetType: e.target.value, page: 1 });
                  }}
                  className="border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  <option value="all">Type: All</option>
                  <option value="primitive">Primitive</option>
                  <option value="procedural">Procedural</option>
                  <option value="parametric">Parametric</option>
                  <option value="static_mesh">Static Mesh</option>
                  <option value="imported">Imported</option>
                </select>

                <select
                  aria-label="Sort library assets"
                  value={sortOption}
                  onChange={(e) => {
                    setLibrarySearchState({
                      sort: e.target.value as LibrarySortOption,
                      page: 1,
                    });
                  }}
                  className="border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  <option value="popular">Sort: Popular</option>
                  <option value="most_used">Sort: Most Used</option>
                  <option value="recently_used">Sort: Recently Used</option>
                  <option value="favorites">Sort: Favorites</option>
                  <option value="name_asc">Name: A → Z</option>
                  <option value="name_desc">Name: Z → A</option>
                  <option value="newest">Sort: Newest</option>
                </select>
              </div>

              {/* License & Format Filters */}
              <div className="grid grid-cols-2 gap-1.5">
                <select
                  aria-label="Filter by license"
                  value={licenseFilter}
                  onChange={(e) => {
                    setLibrarySearchState({ license: e.target.value, page: 1 });
                  }}
                  className="border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  <option value="all">License: All</option>
                  <option value="free">Free / Commercial</option>
                  <option value="user_owned">My Owned Assets</option>
                </select>

                <select
                  aria-label="Filter by model format"
                  value={formatFilter}
                  onChange={(e) => {
                    setLibrarySearchState({ format: e.target.value, page: 1 });
                  }}
                  className="border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  <option value="all">Format: All</option>
                  <option value="glb">GLB</option>
                  <option value="gltf">glTF</option>
                  <option value="obj">OBJ</option>
                  <option value="stl">STL</option>
                  <option value="ply">PLY</option>
                </select>
              </div>

              {/* Model Detail / LOD Setting */}
              <div className="flex items-center justify-between border border-stark-border bg-stark-panel px-2 py-1 text-[10px]">
                <span className="text-stark-dim">LOD DETAIL:</span>
                <div className="flex gap-1">
                  {(["high", "medium", "low"] as const).map((lvl) => (
                    <button
                      key={lvl}
                      type="button"
                      onClick={() => setModelLodLevel(lvl)}
                      className={`px-1.5 py-0.5 uppercase ${modelLodLevel === lvl
                        ? "bg-stark-accentMuted text-stark-accent font-semibold"
                        : "text-stark-muted hover:text-stark-text"
                        }`}
                    >
                      {lvl}
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* Results Header */}
          <div className="flex shrink-0 items-center justify-between text-[10px] text-stark-dim">
            <span>
              {assetsQuery.isLoading ? "Loading..." : `${total} elements`}
            </span>
            {selectedCategory !== "all" ||
            searchText ||
            quickFilter !== "all" ||
            assetTypeFilter !== "all" ||
            licenseFilter !== "all" ||
            formatFilter !== "all" ? (
              <button
                type="button"
                onClick={resetLibrarySearchState}
                className="text-stark-accent hover:underline"
              >
                Reset
              </button>
            ) : (
              <span className="inline-flex items-center gap-1 text-[9px] text-stark-muted">
                <Sparkles className="h-2.5 w-2.5 text-stark-accent" />
                Real 3D Previews
              </span>
            )}
          </div>

          {/* Asset Thumbnail Grid */}
          <div className="min-h-0 flex-1 overflow-y-auto pr-1">
            {assetsQuery.isError ? (
              <div className="border border-rose-500/40 bg-rose-950/30 p-3 text-center text-[11px] text-rose-200">
                <div>Failed to load 3D Elements Library.</div>
                <button
                  type="button"
                  onClick={() => void assetsQuery.refetch()}
                  className="mt-2 rounded border border-rose-400/50 px-2 py-0.5 text-[10px] text-rose-200 hover:bg-rose-900/40"
                >
                  Retry
                </button>
              </div>
            ) : assetsQuery.isLoading && items.length === 0 ? (
              <div className="grid grid-cols-2 gap-2">
                {Array.from({ length: 6 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="flex flex-col overflow-hidden rounded-starkMd border border-stark-border bg-stark-panel"
                  >
                    <div className="aspect-[4/3] min-h-[100px] w-full animate-pulse bg-stark-elevated" />
                    <div className="space-y-1.5 p-2">
                      <div className="h-3 w-3/4 animate-pulse rounded bg-stark-elevated" />
                      <div className="h-2.5 w-1/2 animate-pulse rounded bg-stark-elevated/70" />
                    </div>
                  </div>
                ))}
              </div>
            ) : items.length === 0 ? (
              <div className="border border-dashed border-stark-border bg-stark-panel/60 p-4 text-center text-[11px] text-stark-dim">
                No matching 3D elements found. Try clearing filters or searching by name (e.g., chair, cube, sofa).
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {items.map((item) => {
                  const isPlacing = pendingPlacementAsset?.assetId === item.id;
                  const placementInfo = toPlacementPayload(item);
                  return (
                    <div
                      key={item.id}
                      data-testid={`library-card-${item.slug}`}
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData(
                          "application/x-stark-library-asset",
                          JSON.stringify(placementInfo)
                        );
                        e.dataTransfer.effectAllowed = "copy";
                        setCenterTab("viewport");
                        setPendingPlacementAsset(placementInfo);
                      }}
                      onDragEnd={(e) => {
                        if (e.dataTransfer.dropEffect === "none") {
                          setPendingPlacementAsset(null);
                        }
                      }}
                      className={`group flex cursor-grab flex-col overflow-hidden rounded-starkMd border bg-stark-panel transition-all active:cursor-grabbing ${isPlacing
                        ? "border-cyan-400 ring-1 ring-cyan-400/50"
                        : "border-stark-border hover:border-stark-accent/80 hover:shadow-md"
                        }`}
                    >
                      {/* Thumbnail */}
                      <div className="relative aspect-[4/3] min-h-[100px] w-full shrink-0 overflow-hidden border-b border-stark-border bg-slate-100 dark:bg-[#090f1a]">
                        <button
                          type="button"
                          onClick={() => setPreviewLibraryAssetId(item.id)}
                          title={`Preview ${item.name} in 3D`}
                          className="block h-full w-full focus:outline-none"
                        >
                          <ModelThumbnail3D
                            assetId={item.id}
                            name={item.name}
                            version={item.version}
                            categoryLabel={item.categoryId}
                            modelUrl={getLibraryAssetModelUrl(item.id, null, "low")}
                            fallbackThumbnailUrl={getLibraryAssetThumbnailUrl(item.id)}
                          />
                        </button>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void toggleFavMutation.mutate({
                              assetId: item.id,
                              isFavorite: item.isFavorite,
                            });
                          }}
                          title={item.isFavorite ? "Unfavorite" : "Favorite"}
                          aria-label={`Favorite ${item.name}`}
                          className={`absolute right-1.5 top-1.5 z-20 rounded border p-1 transition-colors ${item.isFavorite
                            ? "border-rose-500/70 bg-rose-950/80 text-rose-400"
                            : "border-stark-border bg-stark-panel/85 text-stark-dim opacity-80 hover:text-stark-text group-hover:opacity-100"
                            }`}
                        >
                          <Heart
                            className={`h-3 w-3 ${item.isFavorite ? "fill-rose-400" : ""}`}
                          />
                        </button>

                        <span className="pointer-events-none absolute bottom-1.5 left-1.5 z-20 rounded border border-stark-border bg-stark-surface/90 px-1.5 py-0.5 text-[9px] font-medium text-stark-accent opacity-0 transition-opacity group-hover:opacity-100">
                          Preview 3D
                        </span>
                      </div>

                      {/* Card Body & Quick Actions */}
                      <div className="flex flex-1 flex-col justify-between p-1.5">
                        <button
                          type="button"
                          onClick={() => setPreviewLibraryAssetId(item.id)}
                          className="min-w-0 text-left"
                        >
                          <div className="truncate text-[11px] font-medium text-stark-text group-hover:text-stark-accent">
                            {item.name}
                          </div>
                          <div className="truncate font-mono text-[10px] stark-tabular text-stark-dim">
                            {(item.defaultDimensions.width ?? 1).toFixed(1)}×
                            {(item.defaultDimensions.height ?? 1).toFixed(1)}×
                            {(item.defaultDimensions.depth ?? 1).toFixed(1)}m
                          </div>
                        </button>

                        <div className="mt-1.5 flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => void handleQuickAdd(item)}
                            disabled={instantiateMutation.isPending || replaceAssetMutation.isPending}
                            className="flex min-w-0 flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-accent/60 bg-stark-accentMuted/40 px-1.5 py-1 text-[11px] font-medium text-stark-accent transition-colors hover:bg-stark-accent hover:text-white dark:hover:text-slate-950 disabled:opacity-50"
                          >
                            {replaceTargetNodeId ? (
                              <>
                                <RefreshCw className="h-3 w-3 shrink-0" />
                                <span>Replace</span>
                              </>
                            ) : (
                              <>
                                <Plus className="h-3 w-3 shrink-0" />
                                <span>Add</span>
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setCenterTab("viewport");
                              setPendingPlacementAsset(isPlacing ? null : placementInfo);
                            }}
                            title="Click-to-Place in 3D Viewport (or drag card into viewport)"
                            aria-label={`Place ${item.name} in 3D`}
                            className={`shrink-0 rounded-starkSm border p-1 transition-colors ${isPlacing
                              ? "border-cyan-400 bg-cyan-500/20 text-cyan-300"
                              : "border-stark-border bg-stark-surface text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                              }`}
                          >
                            <Crosshair className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setPreviewLibraryAssetId(item.id)}
                            title={`Inspect 3D Preview: ${item.name}`}
                            aria-label={`Preview ${item.name}`}
                            className="shrink-0 rounded-starkSm border border-stark-border bg-stark-surface p-1 text-stark-muted transition-colors hover:border-stark-accent hover:text-stark-accent"
                          >
                            <Eye className="h-3 w-3" />
                          </button>
                          <Popover
                            align="right"
                            trigger={({ toggle }) => (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  toggle();
                                }}
                                title={`More actions for ${item.name}`}
                                aria-label={`More actions for ${item.name}`}
                                className="shrink-0 rounded-starkSm border border-stark-border bg-stark-surface p-1 text-stark-muted transition-colors hover:border-stark-accent hover:text-stark-accent"
                              >
                                <MoreHorizontal className="h-3 w-3" />
                              </button>
                            )}
                          >
                            {(close) => (
                              <div className="w-40 space-y-0.5 p-1 font-sans text-[11px]">
                                <button
                                  type="button"
                                  onClick={() => {
                                    close();
                                    void handleQuickAdd(item);
                                  }}
                                  className="flex w-full items-center gap-1.5 rounded-starkSm px-2 py-1 text-left text-stark-text hover:bg-stark-hover"
                                >
                                  <Plus className="h-3 w-3 text-stark-accent" />
                                  <span>Add to Scene</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    close();
                                    setCenterTab("viewport");
                                    setPendingPlacementAsset(placementInfo);
                                  }}
                                  className="flex w-full items-center gap-1.5 rounded-starkSm px-2 py-1 text-left text-stark-text hover:bg-stark-hover"
                                >
                                  <Crosshair className="h-3 w-3 text-stark-accent" />
                                  <span>Click to Place</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    close();
                                    setPreviewLibraryAssetId(item.id);
                                  }}
                                  className="flex w-full items-center gap-1.5 rounded-starkSm px-2 py-1 text-left text-stark-text hover:bg-stark-hover"
                                >
                                  <Eye className="h-3 w-3" />
                                  <span>3D Preview</span>
                                </button>
                                {selectedNodeId && (
                                  <button
                                    type="button"
                                    onClick={async () => {
                                      close();
                                      setSaveStatus("saving");
                                      try {
                                        await replaceAssetMutation.mutateAsync({
                                          nodeId: selectedNodeId,
                                          input: {
                                            libraryAssetId: item.id,
                                            preserveName: false,
                                            preserveMaterials: true,
                                          },
                                        });
                                        setSaveStatus("saved");
                                      } catch {
                                        setSaveStatus("save_failed", "Replace failed");
                                      }
                                    }}
                                    className="flex w-full items-center gap-1.5 rounded-starkSm px-2 py-1 text-left text-stark-accent hover:bg-stark-hover"
                                  >
                                    <RefreshCw className="h-3 w-3" />
                                    <span>Replace Selected</span>
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => {
                                    close();
                                    void toggleFavMutation.mutate({
                                      assetId: item.id,
                                      isFavorite: item.isFavorite,
                                    });
                                  }}
                                  className="flex w-full items-center gap-1.5 rounded-starkSm px-2 py-1 text-left text-stark-text hover:bg-stark-hover"
                                >
                                  <Heart className={`h-3 w-3 ${item.isFavorite ? "fill-rose-400 text-rose-400" : ""}`} />
                                  <span>{item.isFavorite ? "Remove Favorite" : "Add to Favorites"}</span>
                                </button>
                              </div>
                            )}
                          </Popover>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Pagination Footer */}
          {totalPages > 1 && (
            <div className="flex shrink-0 items-center justify-between border-t border-stark-border pt-2 text-[10px] text-stark-muted">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setLibrarySearchState({ page: Math.max(1, page - 1) })}
                className="flex items-center gap-0.5 border border-stark-border bg-stark-panel px-1.5 py-0.5 disabled:opacity-40 hover:border-stark-accent"
              >
                <ChevronLeft className="h-3 w-3" />
                <span>Prev</span>
              </button>
              <span>
                Page {page} / {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setLibrarySearchState({ page: Math.min(totalPages, page + 1) })}
                className="flex items-center gap-0.5 border border-stark-border bg-stark-panel px-1.5 py-0.5 disabled:opacity-40 hover:border-stark-accent"
              >
                <span>Next</span>
                <ChevronRight className="h-3 w-3" />
              </button>
            </div>
          )}
    </div>
  );
}
