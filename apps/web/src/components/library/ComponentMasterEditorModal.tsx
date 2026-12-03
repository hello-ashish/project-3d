"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Boxes,
  Check,
  Eye,
  EyeOff,
  Layers,
  Loader2,
  Plus,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";

import { useToast } from "@/components/ui";
import {
  getLibraryAssetModelUrl,
  resolveApiUrl,
  type ComponentPartSpec,
  type LibraryAssetVariant,
} from "@/lib/api";
import {
  useMasterComponentDetailQuery,
  useUpdateMasterComponentMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { ModelThumbnail3D } from "./ModelThumbnail3D";

export function ComponentMasterEditorModal() {
  const editingTarget = useWorkspaceStore((s) => s.editingMasterComponent);
  const setEditingMasterComponent = useWorkspaceStore(
    (s) => s.setEditingMasterComponent
  );
  const setSaveStatus = useWorkspaceStore((s) => s.setSaveStatus);
  const toast = useToast();

  const detailQuery = useMasterComponentDetailQuery(
    editingTarget?.projectId ?? "",
    editingTarget?.assetDefinitionId ?? null
  );
  const updateMutation = useUpdateMasterComponentMutation(
    editingTarget?.projectId ?? ""
  );

  const detail = detailQuery.data;

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [defaultParams, setDefaultParams] = useState<Record<string, unknown>>({});
  const [baseColorHex, setBaseColorHex] = useState("#64748b");
  const [roughness, setRoughness] = useState(0.55);
  const [metallic, setMetallic] = useState(0.1);
  const [parts, setParts] = useState<ComponentPartSpec[]>([]);
  const [variants, setVariants] = useState<LibraryAssetVariant[]>([]);
  const [preserveCustomMaterials, setPreserveCustomMaterials] = useState(true);

  const [newVariantName, setNewVariantName] = useState("");
  const [newVariantColor, setNewVariantColor] = useState("#0ea5e9");
  const [newVariantScale, setNewVariantScale] = useState("1.0");

  const [newPartType, setNewPartType] = useState("box");
  const [newPartName, setNewPartName] = useState("Accent Part");
  const [newPartColor, setNewPartColor] = useState("#38bdf8");
  const [newPartOffsetY, setNewPartOffsetY] = useState("0.25");

  const [loadedKey, setLoadedKey] = useState<string>("");

  useEffect(() => {
    if (!detail) return;
    const nextKey = `${detail.id}:${detail.version}:${detail.updatedAt}`;
    if (loadedKey === nextKey) return;
    setLoadedKey(nextKey);
    setName(detail.name);
    setDescription(detail.description ?? "");
    setDefaultParams({ ...(detail.defaultParameters ?? {}) });
    const mat = (detail.defaultMaterial ?? {}) as Record<string, unknown>;
    setBaseColorHex(
      typeof mat.baseColorHex === "string" ? mat.baseColorHex : "#64748b"
    );
    setRoughness(typeof mat.roughness === "number" ? mat.roughness : 0.55);
    setMetallic(typeof mat.metallic === "number" ? mat.metallic : 0.1);
    setParts(Array.isArray(detail.componentParts) ? [...detail.componentParts] : []);
    setVariants(Array.isArray(detail.variants) ? [...detail.variants] : []);
  }, [detail, loadedKey]);

  useEffect(() => {
    if (!editingTarget) {
      setLoadedKey("");
    }
  }, [editingTarget]);

  const numericSchemaFields = useMemo(() => {
    if (!detail?.parameterSchema) return [];
    return detail.parameterSchema.filter((f) => {
      const t = String(f.type ?? "");
      return t === "number" || t === "integer";
    });
  }, [detail]);

  if (!editingTarget) return null;

  const provenance = (detail?.provenance ?? {}) as Record<string, unknown>;

  const handleTogglePartVisible = (partId: string) => {
    setParts((prev) =>
      prev.map((p) =>
        p.id === partId ? { ...p, visible: p.visible === false ? true : false } : p
      )
    );
  };

  const handleUpdatePartColor = (partId: string, hex: string) => {
    setParts((prev) =>
      prev.map((p) =>
        p.id === partId
          ? {
              ...p,
              materialOverrides: {
                ...(p.materialOverrides ?? {}),
                baseColorHex: hex,
              },
            }
          : p
      )
    );
  };

  const handleRemovePart = (partId: string) => {
    setParts((prev) => prev.filter((p) => p.id !== partId));
  };

  const handleAddPrimitivePart = async () => {
    if (!detail) return;
    setSaveStatus("saving");
    try {
      await updateMutation.mutateAsync({
        assetDefId: detail.id,
        input: {
          addPrimitivePart: {
            primitiveType: newPartType,
            name: newPartName.trim() || "Component Part",
            offset: { x: 0, y: Number(newPartOffsetY) || 0, z: 0 },
            scale: { x: 0.28, y: 0.28, z: 0.28 },
            colorHex: newPartColor,
          },
          propagateToScene: true,
          overridePolicy: preserveCustomMaterials
            ? "preserve_instance_materials"
            : "sync_all",
        },
      });
      setSaveStatus("saved");
      toast.success("Added component part", "Master geometry updated across linked instances.");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to add part"
      );
    }
  };

  const handleAddVariant = () => {
    const clean = newVariantName.trim();
    if (!clean) return;
    const id = clean
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "");
    const scaleNum = Number(newVariantScale) || 1.0;
    const nextVariant: LibraryAssetVariant = {
      id: id || `variant_${variants.length + 1}`,
      name: clean,
      overrides: {
        baseColorHex: newVariantColor,
        ...(Math.abs(scaleNum - 1.0) > 0.001 ? { scale: scaleNum } : {}),
      },
    };
    setVariants((prev) => [
      ...prev.filter((v) => v.id !== nextVariant.id),
      nextVariant,
    ]);
    setNewVariantName("");
  };

  const handleSaveMaster = async (propagateToScene: boolean) => {
    if (!detail) return;
    setSaveStatus("saving");
    try {
      await updateMutation.mutateAsync({
        assetDefId: detail.id,
        input: {
          name: name.trim() || detail.name,
          description: description.trim(),
          defaultParameters: defaultParams,
          defaultMaterial: {
            ...(detail.defaultMaterial ?? {}),
            baseColorHex,
            roughness,
            metallic,
          },
          variants,
          componentParts: parts,
          propagateToScene,
          overridePolicy: preserveCustomMaterials
            ? "preserve_instance_materials"
            : "sync_all",
        },
      });
      setSaveStatus("saved");
      toast.success(
        propagateToScene ? "Master & instances updated" : "Master saved",
        preserveCustomMaterials
          ? "Linked instances updated while preserving custom per-instance materials."
          : "All linked instances synced to Master."
      );
      setEditingMasterComponent(null);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Master component update failed"
      );
      toast.error(
        "Update failed",
        err instanceof Error ? err.message : "Could not save Master Component"
      );
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 font-mono backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Master Component Editor"
    >
      <div className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden border border-stark-accent bg-stark-surface shadow-2xl">
        {/* Top Component Edit Mode Banner */}
        <div className="flex items-center justify-between border-b border-stark-border bg-stark-panel px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 border border-stark-accent/60 bg-stark-accentMuted px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-stark-accent">
              <Boxes className="h-3.5 w-3.5" />
              Component Edit Mode
            </span>
            <span className="text-xs font-semibold text-stark-text">
              {detail?.name ?? "Loading Master Component..."}
            </span>
            {detail && (
              <span className="border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[10px] text-stark-muted">
                v{detail.version} · {detail.geometryType}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setEditingMasterComponent(null)}
            className="text-stark-dim hover:text-stark-text"
            aria-label="Close Master Component Editor"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {detailQuery.isLoading || !detail ? (
          <div className="flex h-72 items-center justify-center gap-2 text-xs text-stark-muted">
            <Loader2 className="h-4 w-4 animate-spin text-stark-accent" />
            <span>Loading Master Component definition...</span>
          </div>
        ) : (
          <div className="grid flex-1 gap-4 overflow-y-auto p-4 md:grid-cols-[270px_1fr]">
            {/* Left Column: Live Master 3D Preview + Provenance + Default Material */}
            <div className="space-y-3">
              <div className="aspect-square overflow-hidden border border-stark-border bg-stark-bg">
                <ModelThumbnail3D
                  assetId={detail.id}
                  name={detail.name}
                  version={detail.version}
                  categoryLabel={detail.categoryId}
                  modelUrl={
                    resolveApiUrl(getLibraryAssetModelUrl(detail.id, null, "high")) ??
                    ""
                  }
                  fallbackThumbnailUrl={resolveApiUrl(detail.thumbnailUrl)}
                />
              </div>

              <div className="space-y-1.5 border border-stark-border bg-stark-panel p-2.5 text-[10px]">
                <div className="text-[9px] font-semibold uppercase tracking-wider text-stark-muted">
                  Master Identity &amp; Provenance
                </div>
                <label className="block space-y-0.5">
                  <span className="text-[9px] text-stark-dim">Component Name</span>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  />
                </label>
                <label className="block space-y-0.5">
                  <span className="text-[9px] text-stark-dim">Description</span>
                  <textarea
                    rows={2}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[10px] text-stark-text"
                  />
                </label>
                <div className="grid grid-cols-2 gap-1 pt-1 text-[9px] text-stark-dim">
                  <div>
                    Source:{" "}
                    <span className="text-stark-text">
                      {String(provenance.originalSource ?? detail.sourceType)}
                    </span>
                  </div>
                  <div>
                    Version: <span className="text-stark-text">v{detail.version}</span>
                  </div>
                  {provenance.creatorName ? (
                    <div className="col-span-2 truncate">
                      Creator:{" "}
                      <span className="text-stark-text">
                        {String(provenance.creatorName)}
                      </span>
                    </div>
                  ) : null}
                  {provenance.sourceProjectName ? (
                    <div className="col-span-2 truncate">
                      Origin Project:{" "}
                      <span className="text-stark-text">
                        {String(provenance.sourceProjectName)}
                      </span>
                    </div>
                  ) : null}
                </div>
              </div>

              {/* Master Default Material */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5 text-[10px]">
                <div className="text-[9px] font-semibold uppercase tracking-wider text-stark-muted">
                  Master Default Surface
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    value={baseColorHex}
                    onChange={(e) => setBaseColorHex(e.target.value)}
                    aria-label="Master default base color"
                    className="h-7 w-10 cursor-pointer border border-stark-borderStrong bg-stark-surface p-0.5"
                  />
                  <input
                    type="text"
                    value={baseColorHex}
                    onChange={(e) => setBaseColorHex(e.target.value)}
                    className="flex-1 border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] uppercase text-stark-text"
                  />
                </div>
                <label className="block space-y-0.5">
                  <div className="flex justify-between text-[9px] text-stark-dim">
                    <span>Roughness</span>
                    <span>{roughness.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0.04}
                    max={1}
                    step={0.01}
                    value={roughness}
                    onChange={(e) => setRoughness(Number(e.target.value))}
                    className="w-full accent-stark-accent"
                  />
                </label>
                <label className="block space-y-0.5">
                  <div className="flex justify-between text-[9px] text-stark-dim">
                    <span>Metallic</span>
                    <span>{metallic.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.01}
                    value={metallic}
                    onChange={(e) => setMetallic(Number(e.target.value))}
                    className="w-full accent-stark-accent"
                  />
                </label>
              </div>
            </div>

            {/* Right Column: Parametric Dimensions, Internal Parts Hierarchy, Variants */}
            <div className="space-y-3">
              {/* Master Parametric Properties */}
              {numericSchemaFields.length > 0 && (
                <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-stark-muted">
                      Master Parametric Dimensions ({detail.slug})
                    </span>
                    <span className="text-[9px] text-stark-dim">
                      Updates all linked instances
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                    {numericSchemaFields.map((field) => {
                      const key = String(field.key);
                      const label = String(field.label ?? key);
                      const min =
                        typeof field.min === "number" ? field.min : 0.05;
                      const max =
                        typeof field.max === "number" ? field.max : 100;
                      const step =
                        typeof field.step === "number" ? field.step : 0.05;
                      const val = Number(
                        defaultParams[key] ?? field.default ?? 1
                      );
                      return (
                        <label key={key} className="space-y-0.5 text-[10px]">
                          <span className="block truncate text-[9px] text-stark-dim">
                            {label}
                          </span>
                          <input
                            type="number"
                            min={min}
                            max={max}
                            step={step}
                            value={Number.isFinite(val) ? val : 0}
                            onChange={(e) =>
                              setDefaultParams((prev) => ({
                                ...prev,
                                [key]: Number(e.target.value),
                              }))
                            }
                            className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                          />
                        </label>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Child Parts Hierarchy */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-stark-muted">
                    <Layers className="h-3.5 w-3.5 text-stark-accent" />
                    Internal Parts ({parts.length})
                  </span>
                  <span className="text-[9px] text-stark-dim">
                    Add, hide, tint, or remove sub-parts
                  </span>
                </div>

                {parts.length === 0 ? (
                  <div className="border border-dashed border-stark-border bg-stark-surface px-3 py-2 text-[10px] text-stark-dim">
                    Single-mesh component. Add a primitive sub-part below to compose a multi-part component.
                  </div>
                ) : (
                  <div className="max-h-40 space-y-1 overflow-y-auto pr-1">
                    {parts.map((part) => {
                      const partMat = (part.materialOverrides ?? {}) as Record<
                        string,
                        unknown
                      >;
                      const partColor =
                        typeof partMat.baseColorHex === "string"
                          ? partMat.baseColorHex
                          : baseColorHex;
                      const isVis = part.visible !== false;
                      return (
                        <div
                          key={part.id}
                          className="flex items-center justify-between gap-2 border border-stark-border bg-stark-surface px-2 py-1 text-[10px]"
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <button
                              type="button"
                              onClick={() => handleTogglePartVisible(part.id)}
                              title={isVis ? "Hide part" : "Show part"}
                              className="text-stark-dim hover:text-stark-text"
                            >
                              {isVis ? (
                                <Eye className="h-3.5 w-3.5 text-stark-accent" />
                              ) : (
                                <EyeOff className="h-3.5 w-3.5" />
                              )}
                            </button>
                            <span
                              className={`truncate font-medium ${
                                isVis
                                  ? "text-stark-text"
                                  : "text-stark-dim line-through"
                              }`}
                            >
                              {part.name}
                            </span>
                            {part.librarySlug ? (
                              <span className="border border-stark-border px-1 text-[8px] text-stark-dim">
                                {part.librarySlug}
                              </span>
                            ) : null}
                          </div>
                          <div className="flex items-center gap-1.5">
                            <input
                              type="color"
                              value={partColor}
                              onChange={(e) =>
                                handleUpdatePartColor(part.id, e.target.value)
                              }
                              title="Part tint color"
                              className="h-5 w-6 cursor-pointer border border-stark-border bg-stark-panel p-0"
                            />
                            <button
                              type="button"
                              onClick={() => handleRemovePart(part.id)}
                              title="Remove part"
                              className="p-0.5 text-stark-dim hover:text-rose-400"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Add Primitive Sub-Part */}
                <div className="grid grid-cols-[90px_1fr_70px_54px_auto] items-end gap-1.5 border-t border-stark-border pt-2">
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Shape</span>
                    <select
                      value={newPartType}
                      onChange={(e) => setNewPartType(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    >
                      <option value="box">Box</option>
                      <option value="cylinder">Cylinder</option>
                      <option value="sphere">Sphere</option>
                    </select>
                  </label>
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Part Name</span>
                    <input
                      type="text"
                      value={newPartName}
                      onChange={(e) => setNewPartName(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    />
                  </label>
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Y Offset</span>
                    <input
                      type="number"
                      step={0.05}
                      value={newPartOffsetY}
                      onChange={(e) => setNewPartOffsetY(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    />
                  </label>
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Color</span>
                    <input
                      type="color"
                      value={newPartColor}
                      onChange={(e) => setNewPartColor(e.target.value)}
                      className="h-[26px] w-full cursor-pointer border border-stark-borderStrong bg-stark-surface p-0.5"
                    />
                  </label>
                  <button
                    type="button"
                    disabled={updateMutation.isPending}
                    onClick={() => void handleAddPrimitivePart()}
                    className="inline-flex h-[26px] items-center gap-1 border border-stark-accent bg-stark-accentMuted px-2 text-[10px] font-medium text-stark-accent hover:bg-stark-accent/20 disabled:opacity-50"
                  >
                    <Plus className="h-3 w-3" />
                    Add Part
                  </button>
                </div>
              </div>

              {/* Variants Manager */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-stark-muted">
                    <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
                    Component Variants ({variants.length})
                  </span>
                </div>

                {variants.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {variants.map((v) => (
                      <span
                        key={v.id}
                        className="inline-flex items-center gap-1.5 border border-stark-border bg-stark-surface px-2 py-0.5 text-[10px] text-stark-text"
                      >
                        {typeof v.overrides?.baseColorHex === "string" && (
                          <span
                            className="h-2.5 w-2.5 rounded-full border border-white/20"
                            style={{ backgroundColor: v.overrides.baseColorHex }}
                          />
                        )}
                        <span>{v.name}</span>
                        <button
                          type="button"
                          onClick={() =>
                            setVariants((prev) => prev.filter((x) => x.id !== v.id))
                          }
                          className="text-stark-dim hover:text-rose-400"
                          title={`Remove variant ${v.name}`}
                        >
                          <X className="h-2.5 w-2.5" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-[1fr_70px_54px_auto] items-end gap-1.5 pt-1">
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">
                      New Variant Name
                    </span>
                    <input
                      type="text"
                      value={newVariantName}
                      onChange={(e) => setNewVariantName(e.target.value)}
                      placeholder="e.g. Executive Navy"
                      className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[10px] text-stark-text"
                    />
                  </label>
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Scale</span>
                    <input
                      type="number"
                      min={0.25}
                      max={4}
                      step={0.05}
                      value={newVariantScale}
                      onChange={(e) => setNewVariantScale(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    />
                  </label>
                  <label className="block space-y-0.5">
                    <span className="text-[8px] uppercase text-stark-dim">Finish</span>
                    <input
                      type="color"
                      value={newVariantColor}
                      onChange={(e) => setNewVariantColor(e.target.value)}
                      className="h-[26px] w-full cursor-pointer border border-stark-borderStrong bg-stark-surface p-0.5"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={handleAddVariant}
                    disabled={!newVariantName.trim()}
                    className="inline-flex h-[26px] items-center gap-1 border border-stark-borderStrong bg-stark-surface px-2 text-[10px] text-stark-text hover:border-stark-accent disabled:opacity-40"
                  >
                    <Plus className="h-3 w-3" />
                    Add Variant
                  </button>
                </div>
              </div>

              {/* Override Policy Option */}
              <label className="flex items-center gap-2 border border-stark-border bg-stark-panel px-3 py-2 text-[10px] text-stark-text">
                <input
                  type="checkbox"
                  checked={preserveCustomMaterials}
                  onChange={(e) => setPreserveCustomMaterials(e.target.checked)}
                  className="accent-stark-accent"
                />
                <span>
                  Keep custom per-instance material overrides when updating linked instances
                </span>
              </label>
            </div>
          </div>
        )}

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-stark-border bg-stark-panel px-4 py-2.5 text-[11px]">
          <button
            type="button"
            onClick={() => setEditingMasterComponent(null)}
            className="border border-stark-border px-3 py-1 text-stark-muted hover:text-stark-text"
          >
            Cancel
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={updateMutation.isPending || !detail}
              onClick={() => void handleSaveMaster(false)}
              className="border border-stark-borderStrong bg-stark-surface px-3 py-1 text-stark-text hover:border-stark-accent disabled:opacity-50"
            >
              Save Master Only
            </button>
            <button
              type="button"
              disabled={updateMutation.isPending || !detail}
              onClick={() => void handleSaveMaster(true)}
              className="inline-flex items-center gap-1.5 border border-stark-accent bg-stark-accentMuted px-3.5 py-1 font-medium text-stark-accent hover:bg-stark-accent/20 disabled:opacity-50"
            >
              {updateMutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Updating Instances...
                </>
              ) : (
                <>
                  <Check className="h-3.5 w-3.5" />
                  Save &amp; Update Linked Instances
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
