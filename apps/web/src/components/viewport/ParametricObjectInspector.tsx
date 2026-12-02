"use client";

import { useEffect, useMemo, useState } from "react";
import type { SceneNode } from "@stark/scene-schema";
import type { LengthUnit } from "@stark/shared-types";
import {
  AlertTriangle,
  Check,
  DoorOpen,
  Plus,
  RotateCcw,
  Sliders,
  Trash2,
  X,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import {
  useAddWallOpeningMutation,
  useDeleteWallOpeningMutation,
  useLibraryAssetDetailQuery,
  useUpdateNodeParametersMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface ParamSchemaField {
  key: string;
  label: string;
  fieldType: string;
  defaultValue: unknown;
  minValue?: number | null;
  maxValue?: number | null;
  step?: number | null;
  unit?: string | null;
  options?: string[];
}

interface WallOpeningItem {
  id: string;
  type: "door" | "window";
  xOffset: number;
  sillHeight: number;
  width: number;
  height: number;
  panes?: number;
}

const M_TO_FT = 3.28084;

export function ParametricObjectInspector({
  projectId,
  node,
}: {
  projectId: string;
  node: SceneNode;
  projectUnitSystem?: LengthUnit;
}) {
  const { setSaveStatus } = useWorkspaceStore();
  const detailQuery = useLibraryAssetDetailQuery(
    node.assetDefinitionId ?? null,
    projectId
  );
  const updateParamsMutation = useUpdateNodeParametersMutation(projectId);
  const addOpeningMutation = useAddWallOpeningMutation(projectId);
  const deleteOpeningMutation = useDeleteWallOpeningMutation(projectId);

  const [displayUnit, setDisplayUnit] = useState<"m" | "ft">("m");
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [serverError, setServerError] = useState<string | null>(null);

  // Wall opening inline composer state
  const [openType, setOpenType] = useState<"window" | "door">("window");
  const [openW, setOpenW] = useState("1.10");
  const [openH, setOpenH] = useState("1.10");
  const [openX, setOpenX] = useState("0.00");
  const [openSill, setOpenSill] = useState("0.95");
  const [openPanes, setOpenPanes] = useState("2");

  const savedConfig = useMemo(
    () => (node.parametricConfig ?? {}) as Record<string, unknown>,
    [node.parametricConfig]
  );

  useEffect(() => {
    setDraft({ ...savedConfig });
    setServerError(null);
  }, [node.id, savedConfig]);

  const assetDef = detailQuery.data;
  const schemaFields = useMemo(
    () => (assetDef?.parameterSchema ?? []) as unknown as ParamSchemaField[],
    [assetDef?.parameterSchema]
  );
  const librarySlug =
    (node.metadata?.librarySlug as string | undefined) ?? assetDef?.slug ?? "";
  const isWall =
    librarySlug === "arch.wall" || librarySlug === "arch.interior_wall";

  const validationError = useMemo(() => {
    for (const field of schemaFields) {
      if (field.fieldType === "number" || field.fieldType === "integer") {
        const raw = draft[field.key];
        const num = Number(raw);
        if (!Number.isFinite(num)) {
          return `${field.label} must be a valid number.`;
        }
        if (field.minValue != null && num < field.minValue) {
          return `${field.label} must be at least ${field.minValue}${field.unit ? ` ${field.unit}` : ""}.`;
        }
        if (field.maxValue != null && num > field.maxValue) {
          return `${field.label} must be at most ${field.maxValue}${field.unit ? ` ${field.unit}` : ""}.`;
        }
      }
    }
    if (
      librarySlug === "shape.torus" &&
      Number(draft.minorRadius ?? 0) >= Number(draft.majorRadius ?? 1)
    ) {
      return "Minor radius must be smaller than Major radius.";
    }
    return null;
  }, [draft, schemaFields, librarySlug]);

  const isDirty = useMemo(
    () => JSON.stringify(draft) !== JSON.stringify(savedConfig),
    [draft, savedConfig]
  );

  if (!node.assetDefinitionId && !node.parametricConfig) {
    return null;
  }

  const formatFieldDisplayValue = (field: ParamSchemaField): string | number => {
    const val = draft[field.key] ?? field.defaultValue;
    if (
      field.fieldType === "number" &&
      field.unit === "m" &&
      displayUnit === "ft" &&
      typeof val === "number"
    ) {
      return Number((val * M_TO_FT).toFixed(3));
    }
    return typeof val === "number" || typeof val === "string" ? val : "";
  };

  const handleFieldChange = (field: ParamSchemaField, rawInput: string) => {
    setServerError(null);
    if (field.fieldType === "number") {
      const parsed = Number.parseFloat(rawInput);
      const canonical =
        Number.isFinite(parsed) && field.unit === "m" && displayUnit === "ft"
          ? Number((parsed / M_TO_FT).toFixed(4))
          : parsed;
      setDraft((prev) => ({
        ...prev,
        [field.key]: Number.isFinite(canonical) ? canonical : rawInput,
      }));
    } else if (field.fieldType === "integer") {
      const parsed = Number.parseInt(rawInput, 10);
      setDraft((prev) => ({
        ...prev,
        [field.key]: Number.isFinite(parsed) ? parsed : rawInput,
      }));
    } else {
      setDraft((prev) => ({ ...prev, [field.key]: rawInput }));
    }
  };

  const handleApply = async () => {
    if (validationError) return;
    setServerError(null);
    setSaveStatus("saving");
    try {
      await updateParamsMutation.mutateAsync({
        nodeId: node.id,
        input: {
          parametricConfig: draft,
          transform: {
            translation: node.transform?.translation ?? { x: 0, y: 0, z: 0 },
            rotation: node.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 },
            scale: { x: 1, y: 1, z: 1 },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to regenerate geometry";
      setServerError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const handleCancel = () => {
    setDraft({ ...savedConfig });
    setServerError(null);
  };

  const handleResetDefaults = () => {
    if (!assetDef?.defaultParameters) return;
    setDraft({ ...assetDef.defaultParameters });
    setServerError(null);
  };

  const handleAddOpening = async () => {
    setServerError(null);
    setSaveStatus("saving");
    try {
      await addOpeningMutation.mutateAsync({
        nodeId: node.id,
        input: {
          type: openType,
          xOffset: Number.parseFloat(openX) || 0,
          sillHeight:
            openType === "window" ? Number.parseFloat(openSill) || 0.95 : 0,
          width: Number.parseFloat(openW) || 1.1,
          height: Number.parseFloat(openH) || 1.1,
          panes: Number.parseInt(openPanes, 10) || 2,
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Opening validation failed";
      setServerError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const openings = Array.isArray(savedConfig.openings)
    ? (savedConfig.openings as WallOpeningItem[])
    : [];

  return (
    <div className="space-y-2 border-t border-stark-border pt-3">
      <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-accent">
        <span className="flex items-center gap-1.5">
          <Sliders className="h-3 w-3" />
          <span>Parametric Geometry</span>
        </span>
        <div className="flex items-center gap-1">
          {assetDef && <Badge tone="accent">{assetDef.assetType}</Badge>}
          <button
            type="button"
            onClick={() => setDisplayUnit((u) => (u === "m" ? "ft" : "m"))}
            title="Toggle Metric (m) / Imperial (ft) display"
            className="border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[9px] text-stark-text hover:border-stark-accent"
          >
            {displayUnit === "m" ? "METRIC (m)" : "IMPERIAL (ft)"}
          </button>
        </div>
      </div>

      <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5">
        {schemaFields.length === 0 ? (
          <div className="text-[10px] text-stark-dim">
            {detailQuery.isLoading
              ? "Loading parameter schema..."
              : "Static mesh instance (edit via Transform controls below)."}
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-1.5">
              {schemaFields.map((field) => {
                const unitLabel =
                  field.unit === "m"
                    ? displayUnit
                    : field.unit === "deg"
                      ? "°"
                      : field.unit ?? "";
                return (
                  <label
                    key={field.key}
                    className="space-y-0.5 text-[9px] text-stark-dim"
                  >
                    <span className="flex justify-between">
                      <span className="truncate">{field.label.toUpperCase()}</span>
                      {unitLabel && (
                        <span className="text-stark-muted">{unitLabel}</span>
                      )}
                    </span>
                    {field.fieldType === "enum" && field.options?.length ? (
                      <select
                        aria-label={field.label}
                        value={String(draft[field.key] ?? field.defaultValue ?? "")}
                        onChange={(e) => handleFieldChange(field, e.target.value)}
                        className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                      >
                        {field.options.map((opt) => (
                          <option key={opt} value={opt}>
                            {opt.replace(/_/g, " ")}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="number"
                        aria-label={field.label}
                        step={field.step ?? (field.fieldType === "integer" ? 1 : 0.05)}
                        value={formatFieldDisplayValue(field)}
                        onChange={(e) => handleFieldChange(field, e.target.value)}
                        className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text focus:border-stark-accent focus:outline-none"
                      />
                    )}
                  </label>
                );
              })}
            </div>

            {librarySlug === "arch.stairs" && (
              <div className="border border-stark-border/60 bg-stark-surface px-2 py-1 text-[10px] text-stark-muted">
                Riser Height:{" "}
                <span className="text-stark-text">
                  {(
                    Number(draft.totalHeight ?? 1.8) /
                    Math.max(2, Number(draft.steps ?? 10))
                  ).toFixed(3)}{" "}
                  m
                </span>{" "}
                · Total Run:{" "}
                <span className="text-stark-text">
                  {(
                    Number(draft.treadDepth ?? 0.28) *
                    Math.max(2, Number(draft.steps ?? 10))
                  ).toFixed(2)}{" "}
                  m
                </span>
              </div>
            )}

            {(validationError || serverError) && (
              <div className="flex items-start gap-1.5 border border-stark-fault/60 bg-stark-fault/10 p-1.5 text-[10px] text-stark-fault">
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                <span>{validationError ?? serverError}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <Button
                type="button"
                size="sm"
                variant="primary"
                className="flex-1"
                disabled={
                  Boolean(validationError) ||
                  !isDirty ||
                  updateParamsMutation.isPending
                }
                onClick={() => void handleApply()}
              >
                <Check className="h-3 w-3" />
                <span>
                  {updateParamsMutation.isPending
                    ? "Regenerating..."
                    : "Apply Changes"}
                </span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={!isDirty || updateParamsMutation.isPending}
                onClick={handleCancel}
                title="Cancel unsaved changes"
              >
                <X className="h-3 w-3" />
                <span>Cancel</span>
              </Button>
              <button
                type="button"
                onClick={handleResetDefaults}
                title="Reset parameters to defaults"
                className="border border-stark-border bg-stark-surface p-1.5 text-stark-muted hover:border-stark-accent hover:text-stark-accent"
              >
                <RotateCcw className="h-3 w-3" />
              </button>
            </div>
          </>
        )}

        {/* Real Wall Openings Management */}
        {isWall && (
          <div className="space-y-2 border-t border-stark-border pt-2">
            <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-stark-accent">
              <span className="flex items-center gap-1">
                <DoorOpen className="h-3 w-3" />
                <span>Wall Openings ({openings.length})</span>
              </span>
            </div>

            {openings.length > 0 && (
              <div className="space-y-1">
                {openings.map((op) => (
                  <div
                    key={op.id}
                    className="flex items-center justify-between border border-stark-border bg-stark-surface px-2 py-1 text-[10px]"
                  >
                    <div className="truncate text-stark-text">
                      <span className="uppercase text-stark-accent">
                        {op.type}
                      </span>{" "}
                      {op.width.toFixed(2)}×{op.height.toFixed(2)}m @ x=
                      {op.xOffset.toFixed(2)}m
                    </div>
                    <button
                      type="button"
                      disabled={deleteOpeningMutation.isPending}
                      onClick={() =>
                        void deleteOpeningMutation.mutate({
                          nodeId: node.id,
                          openingId: op.id,
                        })
                      }
                      aria-label={`Remove ${op.type} opening`}
                      className="text-stark-dim hover:text-stark-fault"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-1.5 border border-stark-border/80 bg-stark-surface p-2">
              <div className="text-[9px] uppercase text-stark-dim">
                Carve New Opening
              </div>
              <div className="grid grid-cols-3 gap-1">
                <select
                  aria-label="Opening type"
                  value={openType}
                  onChange={(e) => {
                    const next = e.target.value as "window" | "door";
                    setOpenType(next);
                    if (next === "door") {
                      setOpenW("0.95");
                      setOpenH("2.05");
                      setOpenSill("0.00");
                    } else {
                      setOpenW("1.10");
                      setOpenH("1.10");
                      setOpenSill("0.95");
                    }
                  }}
                  className="border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text"
                >
                  <option value="window">Window</option>
                  <option value="door">Door</option>
                </select>
                <label className="text-[8px] text-stark-dim">
                  <span>W (m)</span>
                  <input
                    type="number"
                    step="0.05"
                    aria-label="Opening width"
                    value={openW}
                    onChange={(e) => setOpenW(e.target.value)}
                    className="w-full border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text"
                  />
                </label>
                <label className="text-[8px] text-stark-dim">
                  <span>H (m)</span>
                  <input
                    type="number"
                    step="0.05"
                    aria-label="Opening height"
                    value={openH}
                    onChange={(e) => setOpenH(e.target.value)}
                    className="w-full border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text"
                  />
                </label>
              </div>
              <div className="grid grid-cols-3 gap-1">
                <label className="text-[8px] text-stark-dim">
                  <span>X Offset (m)</span>
                  <input
                    type="number"
                    step="0.1"
                    aria-label="Opening X offset"
                    value={openX}
                    onChange={(e) => setOpenX(e.target.value)}
                    className="w-full border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text"
                  />
                </label>
                <label className="text-[8px] text-stark-dim">
                  <span>Sill (m)</span>
                  <input
                    type="number"
                    step="0.05"
                    aria-label="Opening sill height"
                    disabled={openType === "door"}
                    value={openSill}
                    onChange={(e) => setOpenSill(e.target.value)}
                    className="w-full border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text disabled:opacity-50"
                  />
                </label>
                <label className="text-[8px] text-stark-dim">
                  <span>Panes</span>
                  <input
                    type="number"
                    min="1"
                    max="4"
                    aria-label="Window panes"
                    disabled={openType === "door"}
                    value={openPanes}
                    onChange={(e) => setOpenPanes(e.target.value)}
                    className="w-full border border-stark-border bg-stark-panel px-1 py-0.5 text-[10px] text-stark-text disabled:opacity-50"
                  />
                </label>
              </div>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="w-full"
                disabled={addOpeningMutation.isPending}
                onClick={() => void handleAddOpening()}
              >
                <Plus className="h-3 w-3" />
                <span>
                  {addOpeningMutation.isPending
                    ? "Carving Opening..."
                    : `Insert ${openType === "window" ? "Window" : "Door"} Opening`}
                </span>
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
