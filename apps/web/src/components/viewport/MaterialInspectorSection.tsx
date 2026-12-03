"use client";

import { useEffect, useMemo, useState } from "react";
import type { SceneNode } from "@stark/scene-schema";
import {
  AlertTriangle,
  BookmarkPlus,
  Check,
  Eye,
  EyeOff,
  Layers,
  Palette,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import type {
  CustomMaterialLayer,
  MaterialOverrideValues,
} from "@/lib/api";
import {
  useApplyMaterialMutation,
  useProjectPalettesQuery,
  useUpdateProjectPalettesMutation,
  useUploadCustomTextureMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

function hexToRgb255(hex: string): [number, number, number] {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return [203, 213, 225];
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return [
    Number.isFinite(r) ? r : 203,
    Number.isFinite(g) ? g : 213,
    Number.isFinite(b) ? b : 225,
  ];
}

function rgb255ToHex(r: number, g: number, b: number): string {
  const clamp = (v: number) =>
    Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0");
  return `#${clamp(r)}${clamp(g)}${clamp(b)}`;
}

export function MaterialInspectorSection({
  projectId,
  node,
}: {
  projectId: string;
  node: SceneNode;
}) {
  const {
    interactionMode,
    setInteractionMode,
    selectedNodeIds,
    nodeMaterialMeta,
    setLeftPanelOpen,
    setLeftTab,
    setSaveStatus,
  } = useWorkspaceStore();

  const [showUvAdvanced, setShowUvAdvanced] = useState(false);

  const applyMutation = useApplyMaterialMutation(projectId);
  const palettesQuery = useProjectPalettesQuery(projectId);
  const updatePalettesMutation = useUpdateProjectPalettesMutation(projectId);
  const uploadTextureMutation = useUploadCustomTextureMutation();

  const meta = nodeMaterialMeta[node.id];
  const slots = meta?.slots ?? [];
  const hasUvs = meta ? meta.hasUvs : true;

  const [slotName, setSlotName] = useState<string>("all");
  const [baseColorHex, setBaseColorHex] = useState<string>("#cbd5e1");
  const [roughness, setRoughness] = useState<number>(0.55);
  const [metallic, setMetallic] = useState<number>(0.05);
  const [opacity, setOpacity] = useState<number>(1.0);
  const [emissiveHex, setEmissiveHex] = useState<string>("#000000");
  const [emissiveIntensity, setEmissiveIntensity] = useState<number>(0.0);
  const [normalScale, setNormalScale] = useState<number>(1.0);
  const [aoIntensity, setAoIntensity] = useState<number>(1.0);
  const [doubleSided, setDoubleSided] = useState<boolean>(true);
  const [customTextures, setCustomTextures] = useState<Record<string, string>>({});
  const [textureUploadError, setTextureUploadError] = useState<string | null>(null);
  const [uvScaleX, setUvScaleX] = useState<number>(1.0);
  const [uvScaleY, setUvScaleY] = useState<number>(1.0);
  const [uvRotationDeg, setUvRotationDeg] = useState<number>(0);
  const [uvOffsetX, setUvOffsetX] = useState<number>(0);
  const [uvOffsetY, setUvOffsetY] = useState<number>(0);
  const [wrapMode, setWrapMode] = useState<"repeat" | "clamp" | "mirrored">(
    "repeat"
  );
  const [newPaletteName, setNewPaletteName] = useState<string>("");
  const [newCustomMatName, setNewCustomMatName] = useState<string>("");
  const [layers, setLayers] = useState<CustomMaterialLayer[]>([]);
  const [layersOpen, setLayersOpen] = useState<boolean>(false);
  const [savedFlash, setSavedFlash] = useState<boolean>(false);

  const resolvedOverride = useMemo(() => {
    const raw = (node.materialOverrides ??
      null) as MaterialOverrideValues | null;
    if (!raw) return null;
    if (
      slotName !== "all" &&
      raw.slotOverrides &&
      raw.slotOverrides[slotName]
    ) {
      return raw.slotOverrides[slotName];
    }
    return raw;
  }, [node.materialOverrides, slotName]);

  useEffect(() => {
    const ov = resolvedOverride;
    setBaseColorHex(
      typeof ov?.baseColorHex === "string" ? ov.baseColorHex : "#cbd5e1"
    );
    setRoughness(typeof ov?.roughness === "number" ? ov.roughness : 0.55);
    setMetallic(typeof ov?.metallic === "number" ? ov.metallic : 0.05);
    setOpacity(typeof ov?.opacity === "number" ? ov.opacity : 1.0);
    setEmissiveHex(
      typeof ov?.emissiveHex === "string" ? ov.emissiveHex : "#000000"
    );
    setEmissiveIntensity(
      typeof ov?.emissiveIntensity === "number" ? ov.emissiveIntensity : 0.0
    );
    setNormalScale(typeof ov?.normalScale === "number" ? ov.normalScale : 1.0);
    setAoIntensity(typeof ov?.aoIntensity === "number" ? ov.aoIntensity : 1.0);
    setDoubleSided(ov?.doubleSided === false ? false : true);
    setCustomTextures(
      ov?.customTextures && typeof ov.customTextures === "object"
        ? { ...ov.customTextures }
        : {}
    );
    setTextureUploadError(null);
    const sc = Array.isArray(ov?.uvScale) ? ov.uvScale : [1, 1];
    setUvScaleX(Number(sc[0] ?? 1));
    setUvScaleY(Number(sc[1] ?? sc[0] ?? 1));
    setUvRotationDeg(
      typeof ov?.uvRotationDeg === "number" ? ov.uvRotationDeg : 0
    );
    const off = Array.isArray(ov?.uvOffset) ? ov.uvOffset : [0, 0];
    setUvOffsetX(Number(off[0] ?? 0));
    setUvOffsetY(Number(off[1] ?? 0));
    setWrapMode(
      ov?.wrapMode === "clamp" || ov?.wrapMode === "mirrored"
        ? ov.wrapMode
        : "repeat"
    );
    setLayers(Array.isArray(ov?.layers) ? ov.layers : []);
  }, [node.id, slotName, resolvedOverride]);

  const targetNodeIds =
    selectedNodeIds.length > 1 && selectedNodeIds.includes(node.id)
      ? selectedNodeIds
      : [node.id];

  const [rVal, gVal, bVal] = hexToRgb255(baseColorHex);

  const commitOverrides = async (patch?: Partial<MaterialOverrideValues>) => {
    if (node.locked) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: targetNodeIds,
        slotName: targetNodeIds.length > 1 ? "all" : slotName,
        overrides: {
          baseColorHex,
          roughness,
          metallic,
          opacity,
          emissiveHex,
          emissiveIntensity,
          normalScale,
          aoIntensity,
          doubleSided,
          customTextures,
          uvScale: [uvScaleX, uvScaleY],
          uvRotationDeg,
          uvOffset: [uvOffsetX, uvOffsetY],
          wrapMode,
          layers,
          ...patch,
        },
      });
      setSaveStatus("saved");
      setSavedFlash(true);
      setTimeout(() => setSavedFlash(false), 1000);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Material update failed"
      );
    }
  };

  const handleRestoreOriginal = async () => {
    if (node.locked) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: targetNodeIds,
        slotName: targetNodeIds.length > 1 ? "all" : slotName,
        restoreOriginal: true,
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Restore failed"
      );
    }
  };

  const handleSaveCustomColor = async () => {
    const curColors = palettesQuery.data?.customColors ?? [];
    if (curColors.includes(baseColorHex.toLowerCase())) return;
    await updatePalettesMutation.mutateAsync({
      customColors: [baseColorHex.toLowerCase(), ...curColors].slice(0, 16),
    });
  };

  const handleSavePalette = async () => {
    const nm = newPaletteName.trim();
    if (!nm) return;
    const curPalettes = palettesQuery.data?.palettes ?? [];
    const curCustom = palettesQuery.data?.customColors ?? [];
    const nextColors = Array.from(
      new Set([baseColorHex.toLowerCase(), ...curCustom.slice(0, 4)])
    );
    await updatePalettesMutation.mutateAsync({
      palettes: [
        ...curPalettes,
        { id: `pal-${Date.now()}`, name: nm, colors: nextColors },
      ],
    });
    setNewPaletteName("");
  };

  const handleSaveCustomMaterial = async () => {
    const nm = newCustomMatName.trim();
    if (!nm) return;
    const existing = palettesQuery.data?.customMaterials ?? [];
    await updatePalettesMutation.mutateAsync({
      customMaterials: [
        {
          id: `cmat-${Date.now()}`,
          name: nm,
          baseColorHex,
          roughness,
          metallic,
          opacity,
          emissiveHex,
          emissiveIntensity,
          normalScale,
          aoIntensity,
          doubleSided,
          materialId: resolvedOverride?.materialId ?? null,
          useTextures: resolvedOverride?.useTextures ?? true,
          uvScale: [uvScaleX, uvScaleY],
          uvRotationDeg,
          customTextures,
          layers,
        },
        ...existing,
      ].slice(0, 32),
    });
    setNewCustomMatName("");
    setSavedFlash(true);
    setTimeout(() => setSavedFlash(false), 1000);
  };

  const customColors = palettesQuery.data?.customColors ?? [];
  const palettes = palettesQuery.data?.palettes ?? [];

  return (
    <div className="space-y-2.5 border-t border-stark-border pt-3">
      <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
        <span className="flex items-center gap-1.5">
          <Palette className="h-3 w-3 text-stark-accent" />
          <span>Material &amp; PBR Editor</span>
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() =>
              setInteractionMode(
                interactionMode === "advanced" ? "simple" : "advanced"
              )
            }
            className="border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[9px] text-stark-accent hover:border-stark-accent"
          >
            {interactionMode === "advanced" ? "Advanced PBR" : "Basic"}
          </button>
          {resolvedOverride?.materialName ? (
            <Badge tone="neutral">{resolvedOverride.materialName}</Badge>
          ) : (
            <span className="text-[9px] text-stark-muted">Default</span>
          )}
        </div>
      </div>

      <div className="space-y-2.5 border border-stark-border bg-stark-panel p-2.5">
        {/* Live PBR Surface Preview Sphere */}
        <div className="flex items-center gap-2.5 border border-stark-border bg-stark-canvas/80 p-2">
          <div
            aria-label="Live PBR material preview swatch"
            className="h-10 w-10 shrink-0 rounded-full border border-stark-borderStrong shadow-inner"
            style={{
              opacity,
              background: `radial-gradient(circle at 30% 28%, rgba(255,255,255,${Math.max(
                0.15,
                (1 - roughness) * (0.45 + metallic * 0.45)
              ).toFixed(2)}), ${baseColorHex} 58%, #020617 98%)`,
              boxShadow:
                emissiveIntensity > 0
                  ? `0 0 ${Math.min(16, Math.round(emissiveIntensity * 6))}px ${emissiveHex}`
                  : undefined,
            }}
          />
          <div className="min-w-0 flex-1 text-[10px]">
            <div className="truncate font-semibold text-stark-text">
              {resolvedOverride?.materialName || "Custom PBR Surface"}
            </div>
            <div className="text-[9px] text-stark-dim">
              R:{roughness.toFixed(2)} · M:{metallic.toFixed(2)} · Opacity:
              {Math.round(opacity * 100)}%
            </div>
          </div>
        </div>
        {/* UV Coordinate Warning when missing TEXCOORD_0 */}
        {!hasUvs && (
          <div className="flex items-start gap-1.5 border border-stark-warn/60 bg-stark-warn/10 p-1.5 text-[10px] text-stark-warn">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              Mesh has no UV coordinates (`TEXCOORD_0`). Tiled surface textures
              require UVs; PBR color, roughness &amp; metallic still apply.
            </span>
          </div>
        )}

        {/* Quick Actions: Browse Materials & Restore Original */}
        <div className="flex gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="secondary"
            onClick={() => {
              setLeftPanelOpen(true);
              setLeftTab("materials");
            }}
            className="flex-1 text-[10px]"
          >
            <Palette className="h-3 w-3" />
            <span>Browse Library</span>
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={node.locked || applyMutation.isPending}
            onClick={() => void handleRestoreOriginal()}
            title="Restore original geometry material"
            className="text-[10px]"
          >
            <RotateCcw className="h-3 w-3" />
            <span>Restore</span>
          </Button>
        </div>

        {/* Material Slot Target */}
        {slots.length > 1 && targetNodeIds.length === 1 && (
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] uppercase text-stark-dim">
              Material Slot
            </span>
            <select
              value={slotName}
              onChange={(e) => setSlotName(e.target.value)}
              className="flex-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
            >
              <option value="all">All Surfaces ({slots.length})</option>
              {slots.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Base Color Picker + Hex + RGB */}
        <div className="space-y-1.5 border-t border-stark-border pt-2">
          <div className="flex items-center justify-between text-[10px] text-stark-muted">
            <span>Base Color</span>
            <button
              type="button"
              onClick={() => void handleSaveCustomColor()}
              title="Save current color to custom swatches"
              className="flex items-center gap-0.5 text-[9px] text-stark-accent hover:underline"
            >
              <Plus className="h-2.5 w-2.5" />
              <span>Save Color</span>
            </button>
          </div>

          <div className="flex items-center gap-1.5">
            <input
              type="color"
              value={/^#[0-9a-fA-F]{6}$/.test(baseColorHex) ? baseColorHex : "#cbd5e1"}
              disabled={node.locked}
              onChange={(e) => setBaseColorHex(e.target.value)}
              className="h-7 w-9 cursor-pointer border border-stark-border bg-stark-canvas p-0.5"
            />
            <input
              type="text"
              value={baseColorHex}
              disabled={node.locked}
              onChange={(e) => setBaseColorHex(e.target.value)}
              className="w-20 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px] uppercase text-stark-text focus:border-stark-accent focus:outline-none"
            />
            {interactionMode === "advanced" ? (
              <div className="grid flex-1 grid-cols-3 gap-1">
                {[
                  { label: "R", val: rVal, idx: 0 },
                  { label: "G", val: gVal, idx: 1 },
                  { label: "B", val: bVal, idx: 2 },
                ].map((ch) => (
                  <input
                    key={ch.label}
                    type="number"
                    min={0}
                    max={255}
                    disabled={node.locked}
                    value={ch.val}
                    aria-label={`Color ${ch.label}`}
                    onChange={(e) => {
                      const num = Number(e.target.value || 0);
                      const next: [number, number, number] = [rVal, gVal, bVal];
                      next[ch.idx] = num;
                      setBaseColorHex(rgb255ToHex(next[0], next[1], next[2]));
                    }}
                    className="w-full border border-stark-border bg-stark-canvas px-1 py-1 text-center text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                  />
                ))}
              </div>
            ) : (
              <div className="flex flex-1 flex-wrap items-center justify-end gap-1">
                {["#f8fafc", "#cbd5e1", "#334155", "#d97706", "#2563eb", "#16a34a"].map(
                  (presetHex) => (
                    <button
                      key={presetHex}
                      type="button"
                      disabled={node.locked}
                      title={`Quick color ${presetHex}`}
                      onClick={() => {
                        setBaseColorHex(presetHex);
                        void commitOverrides({ baseColorHex: presetHex });
                      }}
                      style={{ backgroundColor: presetHex }}
                      className="h-5 w-5 rounded border border-stark-borderStrong transition-transform hover:scale-110"
                    />
                  )
                )}
              </div>
            )}
          </div>
        </div>

        {/* PBR Sliders + Numeric Inputs */}
        <div className="space-y-1.5 border-t border-stark-border pt-2">
          {[
            {
              label: "Roughness",
              value: roughness,
              setter: setRoughness,
              min: 0.02,
              max: 1.0,
              step: 0.02,
            },
            {
              label: "Metallic",
              value: metallic,
              setter: setMetallic,
              min: 0.0,
              max: 1.0,
              step: 0.02,
            },
            ...(interactionMode === "advanced"
              ? [
                  {
                    label: "Opacity",
                    value: opacity,
                    setter: setOpacity,
                    min: 0.05,
                    max: 1.0,
                    step: 0.02,
                  },
                    {
                      label: "Emissive",
                      value: emissiveIntensity,
                      setter: setEmissiveIntensity,
                      min: 0.0,
                      max: 3.0,
                      step: 0.05,
                    },
                    {
                      label: "Normal",
                      value: normalScale,
                      setter: setNormalScale,
                      min: 0.0,
                      max: 4.0,
                      step: 0.1,
                    },
                    {
                      label: "AO Strength",
                      value: aoIntensity,
                      setter: setAoIntensity,
                      min: 0.0,
                      max: 2.0,
                      step: 0.05,
                    },
                  ]
                : []),
          ].map((ctrl) => (
            <div key={ctrl.label} className="grid grid-cols-[66px_1fr_48px] items-center gap-1.5">
              <span className="text-[10px] text-stark-muted">{ctrl.label}</span>
              <input
                type="range"
                min={ctrl.min}
                max={ctrl.max}
                step={ctrl.step}
                disabled={node.locked}
                value={ctrl.value}
                onChange={(e) => ctrl.setter(Number(e.target.value))}
                className="accent-stark-accent"
              />
              <input
                type="number"
                min={ctrl.min}
                max={ctrl.max}
                step={ctrl.step}
                disabled={node.locked}
                value={Number(ctrl.value.toFixed(2))}
                onChange={(e) => ctrl.setter(Number(e.target.value))}
                className="w-full border border-stark-border bg-stark-canvas px-1 py-0.5 text-right text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
              />
            </div>
          ))}

          {interactionMode === "advanced" && (
            <div className="space-y-1.5 border-t border-stark-border pt-1.5">
              <label className="flex items-center justify-between text-[10px] text-stark-muted">
                <span>Double-Sided Surface</span>
                <input
                  type="checkbox"
                  checked={doubleSided}
                  disabled={node.locked}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setDoubleSided(checked);
                    void commitOverrides({ doubleSided: checked });
                  }}
                  className="accent-stark-accent"
                />
              </label>

              <div className="space-y-1">
                <div className="text-[9px] uppercase tracking-wider text-stark-dim">
                  Custom PBR Texture Maps (PNG / JPG / WebP)
                </div>
                <div className="grid grid-cols-2 gap-1">
                  {(["albedo", "normal", "roughness", "ao"] as const).map(
                    (channel) => {
                      const activeUrl = customTextures[channel];
                      return (
                        <div
                          key={channel}
                          className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[9px]"
                        >
                          <label className="cursor-pointer truncate text-stark-text hover:text-stark-accent">
                            <span className="uppercase">{channel}</span>
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp"
                              className="sr-only"
                              disabled={node.locked || uploadTextureMutation.isPending}
                              onChange={async (e) => {
                                const f = e.target.files?.[0];
                                e.target.value = "";
                                if (!f) return;
                                setTextureUploadError(null);
                                try {
                                  const uploaded =
                                    await uploadTextureMutation.mutateAsync(f);
                                  const nextMap = {
                                    ...customTextures,
                                    [channel]: uploaded.url,
                                  };
                                  setCustomTextures(nextMap);
                                  await commitOverrides({
                                    customTextures: nextMap,
                                    useTextures: true,
                                  });
                                } catch (err) {
                                  setTextureUploadError(
                                    err instanceof Error
                                      ? err.message
                                      : "Invalid texture image file"
                                  );
                                }
                              }}
                            />
                          </label>
                          {activeUrl ? (
                            <button
                              type="button"
                              onClick={() => {
                                const nextMap = { ...customTextures };
                                delete nextMap[channel];
                                setCustomTextures(nextMap);
                                void commitOverrides({ customTextures: nextMap });
                              }}
                              title={`Clear ${channel} texture`}
                              className="text-stark-accent hover:text-rose-400"
                            >
                              ×
                            </button>
                          ) : (
                            <span className="text-[8px] text-stark-dim">Upload</span>
                          )}
                        </div>
                      );
                    }
                  )}
                </div>
                {textureUploadError && (
                  <div className="border border-rose-500/40 bg-rose-950/30 px-2 py-1 text-[9px] text-rose-300">
                    {textureUploadError}
                  </div>
                )}
              </div>
            </div>
          )}

          {interactionMode === "advanced" && emissiveIntensity > 0 && (
            <div className="flex items-center justify-between gap-2 pt-0.5">
              <span className="text-[10px] text-stark-dim">Glow Color</span>
              <input
                type="color"
                value={/^#[0-9a-fA-F]{6}$/.test(emissiveHex) ? emissiveHex : "#000000"}
                disabled={node.locked}
                onChange={(e) => setEmissiveHex(e.target.value)}
                className="h-5 w-12 border border-stark-border bg-stark-canvas"
              />
            </div>
          )}
        </div>

        {/* UV Texture Scale / Rotation / Offset / Wrap */}
        {interactionMode === "simple" && (
          <div className="border-t border-stark-border pt-1.5">
            <button
              type="button"
              onClick={() => setShowUvAdvanced((v) => !v)}
              className="text-[10px] text-stark-dim hover:text-stark-accent"
            >
              {showUvAdvanced ? "Hide texture & UV controls" : "Show texture & UV controls"}
            </button>
          </div>
        )}

        {(interactionMode === "advanced" || showUvAdvanced) && (
        <div className="space-y-1.5 border-t border-stark-border pt-2">
          <div className="text-[10px] uppercase tracking-wider text-stark-dim">
            Texture UV Mapping
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <label className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px]">
              <span className="text-stark-dim">Scale X</span>
              <input
                type="number"
                step={0.25}
                min={0.1}
                max={20}
                disabled={node.locked}
                value={uvScaleX}
                onChange={(e) => setUvScaleX(Number(e.target.value || 1))}
                className="w-12 bg-transparent text-right text-stark-text focus:outline-none"
              />
            </label>
            <label className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px]">
              <span className="text-stark-dim">Scale Y</span>
              <input
                type="number"
                step={0.25}
                min={0.1}
                max={20}
                disabled={node.locked}
                value={uvScaleY}
                onChange={(e) => setUvScaleY(Number(e.target.value || 1))}
                className="w-12 bg-transparent text-right text-stark-text focus:outline-none"
              />
            </label>
            <label className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px]">
              <span className="text-stark-dim">Rot°</span>
              <input
                type="number"
                step={15}
                min={0}
                max={360}
                disabled={node.locked}
                value={uvRotationDeg}
                onChange={(e) => setUvRotationDeg(Number(e.target.value || 0))}
                className="w-12 bg-transparent text-right text-stark-text focus:outline-none"
              />
            </label>
            <select
              value={wrapMode}
              disabled={node.locked}
              onChange={(e) =>
                setWrapMode(
                  e.target.value as "repeat" | "clamp" | "mirrored"
                )
              }
              className="border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
            >
              <option value="repeat">Wrap: Repeat</option>
              <option value="mirrored">Wrap: Mirror</option>
              <option value="clamp">Wrap: Clamp</option>
            </select>
            <label className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px]">
              <span className="text-stark-dim">Off X</span>
              <input
                type="number"
                step={0.1}
                min={-5}
                max={5}
                disabled={node.locked}
                value={uvOffsetX}
                onChange={(e) => setUvOffsetX(Number(e.target.value || 0))}
                className="w-12 bg-transparent text-right text-stark-text focus:outline-none"
              />
            </label>
            <label className="flex items-center justify-between gap-1 border border-stark-border bg-stark-canvas px-1.5 py-1 text-[10px]">
              <span className="text-stark-dim">Off Y</span>
              <input
                type="number"
                step={0.1}
                min={-5}
                max={5}
                disabled={node.locked}
                value={uvOffsetY}
                onChange={(e) => setUvOffsetY(Number(e.target.value || 0))}
                className="w-12 bg-transparent text-right text-stark-text focus:outline-none"
              />
            </label>
          </div>
        </div>
        )}

        {/* Layered Material Workflow */}
        <div className="space-y-1.5 border-t border-stark-border pt-2">
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setLayersOpen((v) => !v)}
              className="flex items-center gap-1.5 text-[10px] font-medium text-stark-muted hover:text-stark-text"
            >
              <Layers className="h-3 w-3 text-stark-accent" />
              <span>Material Layers ({layers.length})</span>
            </button>
            <button
              type="button"
              disabled={node.locked}
              onClick={() => {
                const next: CustomMaterialLayer[] = [
                  ...layers,
                  {
                    id: `layer-${Date.now()}`,
                    name: layers.length === 0 ? "Clearcoat / Tint" : `Layer ${layers.length + 1}`,
                    enabled: true,
                    blendWeight: 0.35,
                    colorHex: "#38bdf8",
                    roughness: 0.15,
                    metallic: 0.1,
                    opacity: null,
                  },
                ];
                setLayers(next);
                setLayersOpen(true);
                void commitOverrides({ layers: next });
              }}
              className="inline-flex items-center gap-0.5 rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[9px] text-stark-accent hover:border-stark-accent disabled:opacity-40"
            >
              <Plus className="h-2.5 w-2.5" />
              <span>Add Layer</span>
            </button>
          </div>
          {layersOpen && layers.length > 0 && (
            <div className="space-y-1.5">
              {layers.map((layer, idx) => (
                <div
                  key={layer.id}
                  className="space-y-1 rounded border border-stark-border bg-stark-canvas/70 p-1.5 text-[10px]"
                >
                  <div className="flex items-center justify-between gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        const next = layers.map((l, i) =>
                          i === idx ? { ...l, enabled: !l.enabled } : l
                        );
                        setLayers(next);
                        void commitOverrides({ layers: next });
                      }}
                      title={layer.enabled ? "Disable layer" : "Enable layer"}
                      className="text-stark-muted hover:text-stark-text"
                    >
                      {layer.enabled ? (
                        <Eye className="h-3 w-3 text-stark-ok" />
                      ) : (
                        <EyeOff className="h-3 w-3" />
                      )}
                    </button>
                    <input
                      type="text"
                      value={layer.name}
                      disabled={node.locked}
                      onChange={(e) =>
                        setLayers(
                          layers.map((l, i) =>
                            i === idx ? { ...l, name: e.target.value } : l
                          )
                        )
                      }
                      className="min-w-0 flex-1 bg-transparent text-[10px] font-medium text-stark-text focus:outline-none"
                    />
                    <input
                      type="color"
                      value={layer.colorHex ?? baseColorHex}
                      disabled={node.locked}
                      onChange={(e) => {
                        const next = layers.map((l, i) =>
                          i === idx ? { ...l, colorHex: e.target.value } : l
                        );
                        setLayers(next);
                      }}
                      className="h-4 w-5 cursor-pointer border border-stark-border bg-transparent"
                    />
                    <button
                      type="button"
                      disabled={node.locked}
                      onClick={() => {
                        const next = layers.filter((_, i) => i !== idx);
                        setLayers(next);
                        void commitOverrides({ layers: next });
                      }}
                      className="text-stark-dim hover:text-stark-fault"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                  <div className="flex items-center gap-2 text-[9px] text-stark-dim">
                    <span>Blend</span>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.05}
                      value={layer.blendWeight}
                      onChange={(e) =>
                        setLayers(
                          layers.map((l, i) =>
                            i === idx
                              ? { ...l, blendWeight: Number(e.target.value) }
                              : l
                          )
                        )
                      }
                      className="stark-range-slider flex-1"
                    />
                    <span>{Math.round(layer.blendWeight * 100)}%</span>
                    <span>R:{Number(layer.roughness ?? roughness).toFixed(2)}</span>
                    <input
                      type="range"
                      min={0.02}
                      max={1}
                      step={0.02}
                      value={layer.roughness ?? roughness}
                      onChange={(e) =>
                        setLayers(
                          layers.map((l, i) =>
                            i === idx
                              ? { ...l, roughness: Number(e.target.value) }
                              : l
                          )
                        )
                      }
                      className="stark-range-slider w-16"
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={node.locked || applyMutation.isPending}
          onClick={() => void commitOverrides()}
          className="w-full"
        >
          {savedFlash ? (
            <>
              <Check className="h-3.5 w-3.5" />
              <span>Applied</span>
            </>
          ) : (
            <>
              <Sparkles className="h-3.5 w-3.5" />
              <span>
                Apply Appearance
                {targetNodeIds.length > 1
                  ? ` (${targetNodeIds.length})`
                  : ""}
              </span>
            </>
          )}
        </Button>

        {/* Project Color Palettes */}
        <div className="space-y-1.5 border-t border-stark-border pt-2">
          <div className="text-[9px] uppercase tracking-wider text-stark-dim">
            Saved Swatches &amp; Palettes
          </div>
          {customColors.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {customColors.map((hex) => (
                <button
                  key={hex}
                  type="button"
                  disabled={node.locked}
                  onClick={() => {
                    setBaseColorHex(hex);
                    void commitOverrides({ baseColorHex: hex });
                  }}
                  title={`Apply ${hex}`}
                  style={{ backgroundColor: hex }}
                  className="h-4 w-4 border border-stark-borderStrong hover:scale-110"
                />
              ))}
            </div>
          )}

          {palettes.map((pal) => (
            <div key={pal.id} className="space-y-0.5">
              <div className="text-[9px] text-stark-muted">{pal.name}</div>
              <div className="flex flex-wrap gap-1">
                {pal.colors.map((hex, i) => (
                  <button
                    key={`${pal.id}-${i}`}
                    type="button"
                    disabled={node.locked}
                    onClick={() => {
                      setBaseColorHex(hex);
                      void commitOverrides({ baseColorHex: hex });
                    }}
                    title={`${pal.name}: ${hex}`}
                    style={{ backgroundColor: hex }}
                    className="h-4 w-4 border border-stark-borderStrong hover:scale-110"
                  />
                ))}
              </div>
            </div>
          ))}

          <div className="flex gap-1 pt-1">
            <input
              type="text"
              value={newPaletteName}
              onChange={(e) => setNewPaletteName(e.target.value)}
              placeholder="New palette name..."
              className="flex-1 border border-stark-border bg-stark-canvas px-1.5 py-0.5 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
            />
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={!newPaletteName.trim() || updatePalettesMutation.isPending}
              onClick={() => void handleSavePalette()}
              className="px-2 py-0.5 text-[9px]"
            >
              Save
            </Button>
          </div>

          <div className="flex gap-1 pt-1">
            <input
              type="text"
              value={newCustomMatName}
              onChange={(e) => setNewCustomMatName(e.target.value)}
              placeholder="Save custom material preset..."
              className="flex-1 border border-stark-border bg-stark-canvas px-1.5 py-0.5 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
            />
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={!newCustomMatName.trim() || updatePalettesMutation.isPending}
              onClick={() => void handleSaveCustomMaterial()}
              className="px-2 py-0.5 text-[9px]"
            >
              <BookmarkPlus className="h-3 w-3" />
              <span>Save PBR</span>
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
