"use client";

import { useState } from "react";
import {
  Boxes,
  Check,
  Eye,
  Folder,
  FolderPlus,
  Pencil,
  Plus,
  Search,
  Star,
  Trash2,
  Upload,
  X,
} from "lucide-react";

import {
  getLibraryAssetModelUrl,
  resolveApiUrl,
  type LibraryAssetItem,
  type PersonalAssetItem,
} from "@/lib/api";
import {
  useCreatePersonalAssetFolderMutation,
  useDeletePersonalAssetFolderMutation,
  useDeletePersonalAssetMutation,
  useInstantiateLibraryAssetMutation,
  useMyAssetsQuery,
  useRenamePersonalAssetFolderMutation,
  useToggleLibraryFavoriteMutation,
  useUpdatePersonalAssetMutation,
} from "@/lib/queries";
import { ModelThumbnail3D } from "./ModelThumbnail3D";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface MyAssetsPanelProps {
  projectId: string;
  onInsertImmediate?: (assetId: string) => void;
  onStartDragPlacement?: (asset: LibraryAssetItem) => void;
}

const ASSET_CATEGORIES = [
  "all",
  "custom",
  "furniture",
  "architecture",
  "household",
  "machines",
  "vehicles",
  "nature",
  "shapes",
  "construction",
];

export function MyAssetsPanel({
  projectId,
  onInsertImmediate,
  onStartDragPlacement,
}: MyAssetsPanelProps) {
  const [searchText, setSearchText] = useState("");
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [favoritesOnly, setFavoritesOnly] = useState(false);

  const [newFolderOpen, setNewFolderOpen] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [renamingFolderId, setRenamingFolderId] = useState<string | null>(null);
  const [renameFolderText, setRenameFolderText] = useState("");

  const [editingAssetId, setEditingAssetId] = useState<string | null>(null);
  const [editingAssetName, setEditingAssetName] = useState("");
  const [editingAssetCat, setEditingAssetCat] = useState("custom");
  const [editingAssetFolderId, setEditingAssetFolderId] = useState<string>("");

  const setImportModelModalOpen = useWorkspaceStore((s) => s.setImportModelModalOpen);
  const setPreviewLibraryAssetId = useWorkspaceStore((s) => s.setPreviewLibraryAssetId);
  const setEditingMasterComponent = useWorkspaceStore((s) => s.setEditingMasterComponent);
  const setPendingPlacementAsset = useWorkspaceStore((s) => s.setPendingPlacementAsset);
  const setCenterTab = useWorkspaceStore((s) => s.setCenterTab);
  const setSelectedNodeId = useWorkspaceStore((s) => s.setSelectedNodeId);
  const setSaveStatus = useWorkspaceStore((s) => s.setSaveStatus);
  const modelLodLevel = useWorkspaceStore((s) => s.modelLodLevel);

  const instantiateMutation = useInstantiateLibraryAssetMutation(projectId);

  const handleInsertAsset = async (assetId: string) => {
    if (onInsertImmediate) {
      onInsertImmediate(assetId);
      return;
    }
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
        err instanceof Error ? err.message : "Failed to insert asset"
      );
    }
  };

  const handleBeginDragPlacement = (item: PersonalAssetItem) => {
    const payload = {
      assetId: item.id,
      slug: item.slug,
      name: item.name,
      modelUrl: getLibraryAssetModelUrl(item.id, null, modelLodLevel),
      dimensions: {
        width: Number(item.defaultDimensions?.width ?? 1.0),
        height: Number(item.defaultDimensions?.height ?? 1.0),
        depth: Number(item.defaultDimensions?.depth ?? 1.0),
      },
    };
    setCenterTab("viewport");
    setPendingPlacementAsset(payload);
    onStartDragPlacement?.(item);
    return payload;
  };

  const myAssetsQuery = useMyAssetsQuery({
    folderId: selectedFolderId,
    category: selectedCategory,
    q: searchText,
    favoritesOnly,
  });

  const toggleFav = useToggleLibraryFavoriteMutation();
  const updateAsset = useUpdatePersonalAssetMutation();
  const deleteAsset = useDeletePersonalAssetMutation();
  const createFolder = useCreatePersonalAssetFolderMutation();
  const renameFolder = useRenamePersonalAssetFolderMutation();
  const deleteFolder = useDeletePersonalAssetFolderMutation();

  const folders = myAssetsQuery.data?.folders ?? [];
  const items = myAssetsQuery.data?.items ?? [];

  const handleCreateFolder = async () => {
    const clean = newFolderName.trim();
    if (!clean) return;
    await createFolder.mutateAsync(clean);
    setNewFolderName("");
    setNewFolderOpen(false);
  };

  const handleSaveAssetEdit = async (item: PersonalAssetItem) => {
    const clean = editingAssetName.trim();
    if (!clean) return;
    await updateAsset.mutateAsync({
      assetId: item.id,
      name: clean,
      category: editingAssetCat,
      folderId: editingAssetFolderId || null,
      clearFolder: !editingAssetFolderId,
    });
    setEditingAssetId(null);
  };

  const startEditingAsset = (item: PersonalAssetItem) => {
    setEditingAssetId(item.id);
    setEditingAssetName(item.name);
    setEditingAssetCat(item.categoryId || "custom");
    setEditingAssetFolderId(item.folderId ?? "");
  };

  return (
    <div className="flex h-full flex-col gap-2.5 font-mono text-xs">
      {/* Import CTA */}
      <button
        type="button"
        onClick={() => setImportModelModalOpen(true)}
        className="flex w-full items-center justify-center gap-1.5 border border-stark-accent bg-stark-accentMuted py-1.5 text-[11px] font-medium text-stark-accent hover:bg-stark-accent/20"
      >
        <Upload className="h-3.5 w-3.5" />
        <span>Import 3D Model (GLB / OBJ / STL / PLY)</span>
      </button>

      {/* Search + Favorites */}
      <div className="flex items-center gap-1.5">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stark-dim" />
          <input
            type="text"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Search personal assets..."
            aria-label="Search personal assets"
            className="w-full border border-stark-borderStrong bg-stark-panel py-1 pl-7 pr-6 text-[11px] text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
          />
          {searchText && (
            <button
              type="button"
              onClick={() => setSearchText("")}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 text-stark-dim hover:text-stark-text"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={() => setFavoritesOnly((v) => !v)}
          title="Favorites only"
          className={`border px-2 py-1 text-[10px] ${
            favoritesOnly
              ? "border-amber-400/60 bg-amber-400/15 text-amber-300"
              : "border-stark-border bg-stark-panel text-stark-dim hover:text-stark-text"
          }`}
        >
          <Star className={`h-3.5 w-3.5 ${favoritesOnly ? "fill-amber-300" : ""}`} />
        </button>
      </div>

      {/* Folders Bar */}
      <div className="space-y-1">
        <div className="flex items-center justify-between text-[9px] uppercase tracking-wider text-stark-dim">
          <span>Folders</span>
          <button
            type="button"
            onClick={() => setNewFolderOpen((v) => !v)}
            className="flex items-center gap-0.5 text-stark-accent hover:underline"
          >
            <FolderPlus className="h-3 w-3" />
            New Folder
          </button>
        </div>

        {newFolderOpen && (
          <div className="flex items-center gap-1">
            <input
              type="text"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleCreateFolder();
              }}
              placeholder="Folder name..."
              className="flex-1 border border-stark-borderStrong bg-stark-panel px-2 py-1 text-[10px] text-stark-text"
            />
            <button
              type="button"
              onClick={() => void handleCreateFolder()}
              className="border border-stark-accent bg-stark-accentMuted px-2 py-1 text-[10px] text-stark-accent"
            >
              Add
            </button>
          </div>
        )}

        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => setSelectedFolderId(null)}
            className={`border px-1.5 py-0.5 text-[10px] ${
              selectedFolderId === null
                ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
            }`}
          >
            All Assets
          </button>
          {folders.map((folder) => (
            <div key={folder.id} className="inline-flex items-center">
              {renamingFolderId === folder.id ? (
                <div className="flex items-center gap-1">
                  <input
                    type="text"
                    value={renameFolderText}
                    onChange={(e) => setRenameFolderText(e.target.value)}
                    className="w-24 border border-stark-accent bg-stark-panel px-1.5 py-0.5 text-[10px] text-stark-text"
                  />
                  <button
                    type="button"
                    onClick={async () => {
                      if (renameFolderText.trim()) {
                        await renameFolder.mutateAsync({
                          folderId: folder.id,
                          name: renameFolderText.trim(),
                        });
                      }
                      setRenamingFolderId(null);
                    }}
                    className="border border-emerald-500/50 bg-emerald-500/15 px-1 py-0.5 text-[9px] text-emerald-300"
                  >
                    Save
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setSelectedFolderId(folder.id)}
                  className={`flex items-center gap-1 border px-1.5 py-0.5 text-[10px] ${
                    selectedFolderId === folder.id
                      ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                      : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                  }`}
                >
                  <Folder className="h-2.5 w-2.5" />
                  <span>
                    {folder.name} ({folder.assetCount})
                  </span>
                </button>
              )}
              {selectedFolderId === folder.id && renamingFolderId !== folder.id && (
                <div className="ml-0.5 flex items-center gap-0.5">
                  <button
                    type="button"
                    title="Rename folder"
                    onClick={() => {
                      setRenamingFolderId(folder.id);
                      setRenameFolderText(folder.name);
                    }}
                    className="p-0.5 text-stark-dim hover:text-stark-text"
                  >
                    <Pencil className="h-2.5 w-2.5" />
                  </button>
                  <button
                    type="button"
                    title="Delete folder"
                    onClick={async () => {
                      await deleteFolder.mutateAsync(folder.id);
                      setSelectedFolderId(null);
                    }}
                    className="p-0.5 text-stark-dim hover:text-rose-400"
                  >
                    <Trash2 className="h-2.5 w-2.5" />
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Category Filter */}
      <div className="flex flex-wrap gap-1 border-t border-stark-border/60 pt-1.5">
        {ASSET_CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setSelectedCategory(cat)}
            className={`border px-1.5 py-0.5 text-[9px] uppercase ${
              selectedCategory === cat
                ? "border-cyan-500/60 bg-cyan-500/10 text-cyan-300"
                : "border-stark-border bg-stark-panel text-stark-dim hover:text-stark-text"
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Assets Grid */}
      <div className="min-h-0 flex-1 overflow-y-auto pr-0.5">
        {myAssetsQuery.isLoading ? (
          <div className="py-6 text-center text-[11px] text-stark-dim">
            Loading My Assets...
          </div>
        ) : items.length === 0 ? (
          <div className="border border-dashed border-stark-border bg-stark-panel p-4 text-center text-[11px] text-stark-dim">
            No personal assets yet. Import a 3D file or select any object in your scene and click &quot;Save as Asset&quot;.
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            {items.map((item) => {
              const thumbSrc = resolveApiUrl(item.thumbnailUrl) ?? "";
              const isEditing = editingAssetId === item.id;
              return (
                <div
                  key={item.id}
                  draggable={!isEditing}
                  onDragStart={(e) => {
                    const payload = handleBeginDragPlacement(item);
                    e.dataTransfer.setData("application/x-stark-asset-id", item.id);
                    e.dataTransfer.setData(
                      "application/x-stark-library-asset",
                      JSON.stringify(payload)
                    );
                    e.dataTransfer.effectAllowed = "copy";
                  }}
                  className="group relative flex flex-col border border-stark-border bg-stark-panel transition-colors hover:border-stark-borderStrong"
                >
                  {/* Thumbnail */}
                  <div className="relative aspect-[4/3] min-h-[100px] w-full shrink-0 overflow-hidden border-b border-stark-border bg-stark-bg">
                    <ModelThumbnail3D
                      assetId={item.id}
                      name={item.name}
                      version={item.version}
                      categoryLabel={item.sourceFormat || item.categoryId}
                      modelUrl={
                        resolveApiUrl(item.modelUrl) ??
                        getLibraryAssetModelUrl(item.id, null, "low")
                      }
                      fallbackThumbnailUrl={thumbSrc || null}
                    />
                    <span className="absolute left-1 top-1 border border-stark-border bg-stark-surface/90 px-1 py-0.5 text-[8px] uppercase text-cyan-300">
                      {(item.sourceFormat || item.assetType || "3D").toUpperCase()} · v{item.version}
                    </span>
                    <button
                      type="button"
                      title={item.isFavorite ? "Unfavorite" : "Favorite"}
                      onClick={() =>
                        toggleFav.mutate({
                          assetId: item.id,
                          isFavorite: item.isFavorite,
                        })
                      }
                      className="absolute right-1 top-1 rounded bg-stark-surface/80 p-1 text-stark-dim hover:text-amber-300"
                    >
                      <Star
                        className={`h-3 w-3 ${
                          item.isFavorite ? "fill-amber-400 text-amber-400" : ""
                        }`}
                      />
                    </button>
                  </div>

                  {/* Metadata / Inline Rename */}
                  <div className="flex flex-1 flex-col gap-1 p-1.5">
                    {isEditing ? (
                      <div className="space-y-1">
                        <input
                          type="text"
                          value={editingAssetName}
                          onChange={(e) => setEditingAssetName(e.target.value)}
                          className="w-full border border-stark-accent bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                        />
                        <select
                          value={editingAssetCat}
                          onChange={(e) => setEditingAssetCat(e.target.value)}
                          className="w-full border border-stark-border bg-stark-surface px-1 py-0.5 text-[9px] text-stark-text"
                        >
                          {ASSET_CATEGORIES.filter((c) => c !== "all").map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                        <select
                          value={editingAssetFolderId}
                          onChange={(e) => setEditingAssetFolderId(e.target.value)}
                          className="w-full border border-stark-border bg-stark-surface px-1 py-0.5 text-[9px] text-stark-text"
                        >
                          <option value="">No Folder</option>
                          {folders.map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.name}
                            </option>
                          ))}
                        </select>
                        <div className="flex gap-1">
                          <button
                            type="button"
                            onClick={() => void handleSaveAssetEdit(item)}
                            className="flex-1 border border-emerald-500/50 bg-emerald-500/15 py-0.5 text-[9px] text-emerald-300"
                          >
                            <Check className="mx-auto h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingAssetId(null)}
                            className="flex-1 border border-stark-border bg-stark-surface py-0.5 text-[9px] text-stark-dim"
                          >
                            <X className="mx-auto h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="truncate text-[10px] font-medium text-stark-text">
                          {item.name}
                        </div>
                        <div className="flex items-center justify-between text-[9px] text-stark-dim">
                          <span className="truncate">{item.categoryId}</span>
                          <span>{item.polygonCount.toLocaleString()} tris</span>
                        </div>
                        <div className="mt-auto flex items-center gap-1 pt-1">
                          <button
                            type="button"
                            onClick={() => void handleInsertAsset(item.id)}
                            disabled={instantiateMutation.isPending}
                            className="flex flex-1 items-center justify-center gap-0.5 border border-stark-accent bg-stark-accentMuted py-0.5 text-[9px] text-stark-accent hover:bg-stark-accent/20 disabled:opacity-50"
                          >
                            <Plus className="h-2.5 w-2.5" />
                            Add
                          </button>
                          <button
                            type="button"
                            title="Edit Master Component"
                            onClick={() =>
                              setEditingMasterComponent({
                                assetDefinitionId: item.id,
                                projectId,
                              })
                            }
                            className="border border-stark-border bg-stark-surface p-1 text-stark-accent hover:border-stark-accent"
                          >
                            <Boxes className="h-2.5 w-2.5" />
                          </button>
                          <button
                            type="button"
                            title="Preview 3D asset"
                            onClick={() => setPreviewLibraryAssetId(item.id)}
                            className="border border-stark-border bg-stark-surface p-1 text-stark-muted hover:text-stark-text"
                          >
                            <Eye className="h-2.5 w-2.5" />
                          </button>
                          <button
                            type="button"
                            title="Edit / Rename / Move"
                            onClick={() => startEditingAsset(item)}
                            className="border border-stark-border bg-stark-surface p-1 text-stark-muted hover:text-stark-text"
                          >
                            <Pencil className="h-2.5 w-2.5" />
                          </button>
                          <button
                            type="button"
                            title="Delete asset"
                            onClick={() => deleteAsset.mutate(item.id)}
                            className="border border-stark-border bg-stark-surface p-1 text-stark-dim hover:text-rose-400"
                          >
                            <Trash2 className="h-2.5 w-2.5" />
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
