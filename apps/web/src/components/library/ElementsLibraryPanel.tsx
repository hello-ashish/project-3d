"use client";

import { useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Eye,
  Heart,
  Plus,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import {
  getLibraryAssetModelUrl,
  getLibraryAssetThumbnailUrl,
  type LibraryAssetItem,
} from "@/lib/api";
import {
  useInstantiateLibraryAssetMutation,
  useLibraryAssetsQuery,
  useLibraryCategoriesQuery,
  useToggleLibraryFavoriteMutation,
} from "@/lib/queries";
import { ModelThumbnail3D } from "./ModelThumbnail3D";
import { MyAssetsPanel } from "./MyAssetsPanel";
import { useWorkspaceStore } from "@/stores/workspace-store";

type QuickFilter = "all" | "favorites" | "recent" | "popular" | "new";
type SortOption = "popular" | "name_asc" | "name_desc" | "newest";
type ElementsSubTab = "catalog" | "my_assets";

export function ElementsLibraryPanel({
  projectId,
}: {
  projectId: string;
}) {
  const [elementsSubTab, setElementsSubTab] = useState<ElementsSubTab>("catalog");
  const {
    pendingPlacementAsset,
    modelLodLevel,
    setModelLodLevel,
    setPendingPlacementAsset,
    setPreviewLibraryAssetId,
    setImportModelModalOpen,
    setSelectedNodeId,
    setCenterTab,
    setSaveStatus,
  } = useWorkspaceStore();

  const [searchText, setSearchText] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [selectedSubcategory, setSelectedSubcategory] = useState<string>("all");
  const [assetTypeFilter, setAssetTypeFilter] = useState<string>("all");
  const [quickFilter, setQuickFilter] = useState<QuickFilter>("all");
  const [sortOption, setSortOption] = useState<SortOption>("popular");
  const [page, setPage] = useState(1);

  const categoriesQuery = useLibraryCategoriesQuery();
  const categories = categoriesQuery.data?.categories ?? [];

  const activeCategoryObj = categories.find((c) => c.id === selectedCategory);
  const subcategories = activeCategoryObj?.subcategories ?? [];

  const effectiveSort: SortOption =
    quickFilter === "new" && sortOption === "popular" ? "newest" : sortOption;

  const assetsQuery = useLibraryAssetsQuery({
    q: searchText.trim() || undefined,
    category: selectedCategory,
    subcategory: selectedSubcategory,
    assetType: assetTypeFilter,
    filter: quickFilter,
    projectId,
    sort: effectiveSort,
    page,
    pageSize: 12,
  });

  const toggleFavMutation = useToggleLibraryFavoriteMutation();
  const instantiateMutation = useInstantiateLibraryAssetMutation(projectId);

  const items = assetsQuery.data?.items ?? [];
  const interactionMode = useWorkspaceStore((s) => s.interactionMode);
  const setLeftTab = useWorkspaceStore((s) => s.setLeftTab);
  const [showTechFilters, setShowTechFilters] = useState(false);

  const total = assetsQuery.data?.total ?? 0;
  const totalPages = assetsQuery.data?.totalPages ?? 1;

  const handleCategoryChange = (catId: string) => {
    setSelectedCategory(catId);
    setSelectedSubcategory("all");
    setPage(1);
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
  });

  const handleQuickAdd = async (item: LibraryAssetItem) => {
    setSaveStatus("saving");
    try {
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
        err instanceof Error ? err.message : "Failed to add 3D element"
      );
    }
  };

  const handleQuickAddById = async (assetId: string) => {
    setSaveStatus("saving");
    try {
      const res = await instantiateMutation.mutateAsync({
        assetId,
        lod: modelLodLevel,
      });
      setCenterTab("viewport");
      setSelectedNodeId(res.insertedNodeId);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to add 3D element"
      );
    }
  };

  return (
    <div className="flex h-full flex-col gap-2.5 font-sans text-xs">
      {/* Quick Actions Bar: Catalog vs My Assets vs Import */}
      <div className="flex items-center gap-1 border-b border-stark-border pb-2">
        <button
          type="button"
          onClick={() => setElementsSubTab("catalog")}
          className={`flex-1 rounded-starkSm border px-2 py-1 text-[11px] font-medium transition-colors ${elementsSubTab === "catalog"
            ? "border-stark-accent bg-stark-accentMuted/40 text-stark-accent"
            : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
            }`}
        >
          Browse Catalog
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

      {elementsSubTab === "my_assets" ? (
        <MyAssetsPanel
          projectId={projectId}
          onInsertImmediate={(assetId) => void handleQuickAddById(assetId)}
          onStartDragPlacement={(item) =>
            setPendingPlacementAsset(toPlacementPayload(item))
          }
        />
      ) : (
        <>
          {/* Search Bar */}
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stark-dim" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => {
                setSearchText(e.target.value);
                setPage(1);
              }}
              placeholder="Search 3D elements (chair, wall, car...)"
              aria-label="Search 3D elements"
              className="w-full rounded-starkSm border border-stark-borderStrong bg-stark-panel py-1.5 pl-8 pr-7 text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
            />
            {searchText && (
              <button
                type="button"
                onClick={() => {
                  setSearchText("");
                  setPage(1);
                }}
                aria-label="Clear library search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-stark-dim hover:text-stark-text"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>

          {/* Quick Filter Tabs (All / Favorites / Recent / Popular / New) */}
          <div className="flex flex-wrap gap-1">
            {(
              [
                { id: "all", label: "All" },
                { id: "favorites", label: "Favorites" },
                { id: "recent", label: "Recent" },
                { id: "popular", label: "Popular" },
                { id: "new", label: "New" },
              ] as Array<{ id: QuickFilter; label: string }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setQuickFilter(tab.id);
                  setPage(1);
                }}
                className={`border px-1.5 py-0.5 text-[10px] uppercase tracking-wider transition-colors ${quickFilter === tab.id
                  ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                  : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                  }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Category Navigation (10 Categories) */}
          <div className="space-y-1">
            <div className="text-[9px] uppercase tracking-wider text-stark-dim">
              Categories
            </div>
            <div className="flex flex-wrap gap-1">
              <button
                type="button"
                onClick={() => handleCategoryChange("all")}
                className={`border px-1.5 py-0.5 text-[10px] transition-colors ${selectedCategory === "all"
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
                  className={`border px-1.5 py-0.5 text-[10px] transition-colors ${selectedCategory === cat.id
                    ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                    : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                    }`}
                >
                  {cat.name} ({cat.assetCount})
                </button>
              ))}
            </div>
          </div>

          {/* Subcategory Pills */}
          {subcategories.length > 0 && (
            <div className="flex flex-wrap gap-1 border-t border-stark-border/60 pt-1.5">
              <button
                type="button"
                onClick={() => {
                  setSelectedSubcategory("all");
                  setPage(1);
                }}
                className={`border px-1.5 py-0.5 text-[9px] uppercase ${selectedSubcategory === "all"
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
                    setSelectedSubcategory(sub.id);
                    setPage(1);
                  }}
                  className={`border px-1.5 py-0.5 text-[9px] ${selectedSubcategory === sub.id
                    ? "border-cyan-500/60 bg-cyan-500/10 text-cyan-300"
                    : "border-stark-border bg-stark-panel text-stark-dim hover:text-stark-text"
                    }`}
                >
                  {sub.name}
                </button>
              ))}
            </div>
          )}

          {/* Advanced Filter Toggle (Simple Mode hides dense engineering dropdowns) */}
          {interactionMode === "simple" && (
            <div className="flex items-center justify-between text-[10px]">
              <span className="text-stark-dim">
                Drag onto canvas or click + Add
              </span>
              <button
                type="button"
                onClick={() => setShowTechFilters((v) => !v)}
                className="text-stark-muted underline-offset-2 hover:text-stark-accent hover:underline"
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
                    setAssetTypeFilter(e.target.value);
                    setPage(1);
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
                    setSortOption(e.target.value as SortOption);
                    setPage(1);
                  }}
                  className="border border-stark-border bg-stark-panel px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                >
                  <option value="popular">Sort: Popular</option>
                  <option value="name_asc">Name: A → Z</option>
                  <option value="name_desc">Name: Z → A</option>
                  <option value="newest">Sort: Newest</option>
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
          <div className="flex items-center justify-between text-[10px] text-stark-dim">
            <span>
              {assetsQuery.isLoading ? "Loading..." : `${total} elements`}
            </span>
            {selectedCategory !== "all" || searchText || quickFilter !== "all" || assetTypeFilter !== "all" ? (
              <button
                type="button"
                onClick={() => {
                  setSearchText("");
                  setSelectedCategory("all");
                  setSelectedSubcategory("all");
                  setAssetTypeFilter("all");
                  setQuickFilter("all");
                  setPage(1);
                }}
                className="text-stark-accent hover:underline"
              >
                Reset
              </button>
            ) : (
              <span className="inline-flex items-center gap-1 text-[9px] text-stark-muted">
                <Sparkles className="h-2.5 w-2.5 text-stark-accent" />
                Real 3D GLB
              </span>
            )}
          </div>

          {/* Asset Thumbnail Grid */}
          <div className="grid flex-1 grid-cols-2 content-start gap-2 overflow-y-auto pr-0.5">
            {items.length === 0 && !assetsQuery.isLoading ? (
              <div className="col-span-2 border border-dashed border-stark-border bg-stark-panel/60 p-4 text-center text-[11px] text-stark-dim">
                No matching 3D elements found. Try clearing filters or searching by name (e.g., chair, cube, sofa).
              </div>
            ) : (
              items.map((item) => {
                const isPlacing = pendingPlacementAsset?.assetId === item.id;
                const placementInfo = toPlacementPayload(item);
                return (
                  <div
                    key={item.id}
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
                    className={`group flex cursor-grab flex-col overflow-hidden rounded-starkMd border bg-stark-panel transition-colors active:cursor-grabbing ${isPlacing
                      ? "border-cyan-400 ring-1 ring-cyan-400/50"
                      : "border-stark-border hover:border-stark-accent/70"
                      }`}
                  >
                    {/* Thumbnail */}
                    <div className="relative aspect-square w-full overflow-hidden border-b border-stark-border bg-[#090f1a]">
                      <button
                        type="button"
                        onClick={() => setPreviewLibraryAssetId(item.id)}
                        title={`Preview ${item.name} in 3D`}
                        className="block h-full w-full"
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
                        className={`absolute right-1.5 top-1.5 rounded border p-1 transition-colors ${item.isFavorite
                          ? "border-rose-500/70 bg-rose-950/80 text-rose-400"
                          : "border-stark-border bg-stark-panel/80 text-stark-dim opacity-80 hover:text-stark-text group-hover:opacity-100"
                          }`}
                      >
                        <Heart
                          className={`h-3 w-3 ${item.isFavorite ? "fill-rose-400" : ""}`}
                        />
                      </button>

                      <span className="pointer-events-none absolute bottom-1 left-1 rounded bg-black/75 px-1 py-0.5 text-[8px] uppercase text-stark-accent">
                        {item.assetType}
                      </span>
                    </div>

                    {/* Card Body & Quick Actions */}
                    <div className="flex flex-1 flex-col justify-between p-1.5">
                      <button
                        type="button"
                        onClick={() => setPreviewLibraryAssetId(item.id)}
                        className="text-left"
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
                          disabled={instantiateMutation.isPending}
                          className="flex flex-1 items-center justify-center gap-1 rounded-starkSm border border-stark-accent/60 bg-stark-accentMuted/40 px-1.5 py-1 text-[11px] font-medium text-stark-accent transition-colors hover:bg-stark-accent hover:text-slate-950 disabled:opacity-50"
                        >
                          <Plus className="h-3 w-3" />
                          <span>Add</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setCenterTab("viewport");
                            setPendingPlacementAsset(isPlacing ? null : placementInfo);
                          }}
                          title="Click-to-Place in 3D Viewport (or drag card into viewport)"
                          aria-label={`Place ${item.name} in 3D`}
                          className={`rounded-starkSm border p-1 transition-colors ${isPlacing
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
                          className="rounded-starkSm border border-stark-border bg-stark-surface p-1 text-stark-muted transition-colors hover:border-stark-accent hover:text-stark-accent"
                        >
                          <Eye className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Pagination Footer */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between border-t border-stark-border pt-2 text-[10px] text-stark-muted">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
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
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="flex items-center gap-0.5 border border-stark-border bg-stark-panel px-1.5 py-0.5 disabled:opacity-40 hover:border-stark-accent"
              >
                <span>Next</span>
                <ChevronRight className="h-3 w-3" />
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
