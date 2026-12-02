"use client";

import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import type { LengthUnit } from "@stark/shared-types";
import {
  AlertTriangle,
  CheckCircle2,
  FileUp,
  Loader2,
  RefreshCw,
  Upload,
  X,
} from "lucide-react";

import {
  ApiClientError,
  inspect3DModelUpload,
  type Inspect3DModelPayload,
} from "@/lib/api";
import {
  useImport3DModelMutation,
  useMyAssetsQuery,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface Import3DModelModalProps {
  projectId: string;
  defaultUnitSystem?: LengthUnit;
}

const ACCEPTED_EXTENSIONS = ".glb,.gltf,.obj,.stl,.ply";
const CATEGORIES = [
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

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function Import3DModelModal({
  projectId,
  defaultUnitSystem = "meter",
}: Import3DModelModalProps) {
  const open = useWorkspaceStore((s) => s.importModelModalOpen);
  const setOpen = useWorkspaceStore((s) => s.setImportModelModalOpen);
  const setSelectedNodeId = useWorkspaceStore((s) => s.setSelectedNodeId);
  const setLeftTab = useWorkspaceStore((s) => s.setLeftTab);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [draggingOver, setDraggingOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [inspected, setInspected] = useState<Inspect3DModelPayload | null>(null);

  // Import configuration
  const [name, setName] = useState("");
  const [category, setCategory] = useState("custom");
  const [unitSystem, setUnitSystem] = useState<LengthUnit>(defaultUnitSystem);
  const [scale, setScale] = useState("1");
  const [forwardAxis, setForwardAxis] = useState<"+Z" | "-Z" | "+X" | "-X">("+Z");
  const [upAxis, setUpAxis] = useState<"+Y" | "+Z" | "-Y">("+Y");
  const [pivotMode, setPivotMode] = useState<"center" | "bottom_center" | "origin">("bottom_center");
  const [preserveMaterials, setPreserveMaterials] = useState(true);
  const [preserveTextures, setPreserveTextures] = useState(true);
  const [saveToPersonalLibrary, setSaveToPersonalLibrary] = useState(true);
  const [folderId, setFolderId] = useState<string>("");

  // Optional optimization
  const [repairNormals, setRepairNormals] = useState(false);
  const [removeDuplicates, setRemoveDuplicates] = useState(false);
  const [enableSimplify, setEnableSimplify] = useState(false);
  const [simplifyRatio, setSimplifyRatio] = useState("0.75");
  const [compressTextures, setCompressTextures] = useState(false);
  const [generateLods, setGenerateLods] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);

  const myAssetsQuery = useMyAssetsQuery({});
  const importMutation = useImport3DModelMutation(projectId);

  if (!open) return null;

  const resetAll = () => {
    abortControllerRef.current?.abort();
    setSelectedFile(null);
    setUploading(false);
    setUploadProgress(0);
    setInspectError(null);
    setInspected(null);
    setName("");
    setImportError(null);
  };

  const closeModal = () => {
    abortControllerRef.current?.abort();
    setOpen(false);
  };

  const startInspection = async (file: File) => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setSelectedFile(file);
    setUploading(true);
    setUploadProgress(0);
    setInspectError(null);
    setInspected(null);
    setImportError(null);

    const stem = file.name.replace(/\.[^/.]+$/, "").replace(/[_-]+/g, " ").trim();
    setName(stem || "Imported 3D Model");

    try {
      const result = await inspect3DModelUpload(file, {
        signal: controller.signal,
        onProgress: (pct) => setUploadProgress(pct),
      });
      setInspected(result);
      setUploadProgress(100);
      if (!result.hasNormals) {
        setRepairNormals(true);
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "UPLOAD_CANCELLED") {
        setInspectError("Upload cancelled. Select a file or retry.");
      } else {
        setInspectError(
          err instanceof Error ? err.message : "Failed to inspect 3D model."
        );
      }
    } finally {
      setUploading(false);
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      void startInspection(file);
    }
    e.target.value = "";
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDraggingOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      void startInspection(file);
    }
  };

  const handleConfirmImport = async () => {
    if (!inspected) return;
    setImportError(null);
    const parsedScale = Number(scale);
    const parsedSimplify = enableSimplify ? Number(simplifyRatio) : null;
    try {
      const res = await importMutation.mutateAsync({
        stagingKey: inspected.stagingKey,
        filename: inspected.filename,
        format: inspected.format,
        name: name.trim() || inspected.filename,
        category,
        unitSystem,
        scale: Number.isFinite(parsedScale) && parsedScale > 0 ? parsedScale : 1.0,
        forwardAxis,
        upAxis,
        pivotMode,
        preserveMaterials,
        preserveTextures,
        saveToPersonalLibrary,
        folderId: saveToPersonalLibrary && folderId ? folderId : null,
        repairNormals,
        removeDuplicates,
        simplifyRatio:
          parsedSimplify && Number.isFinite(parsedSimplify)
            ? Math.min(1.0, Math.max(0.1, parsedSimplify))
            : null,
        compressTextures,
        generateLods,
      });
      setSelectedNodeId(res.insertedNodeId);
      if (saveToPersonalLibrary) {
        setLeftTab("my_assets");
      }
      resetAll();
      setOpen(false);
    } catch (err) {
      setImportError(err instanceof Error ? err.message : "Failed to import model.");
    }
  };

  const folders = myAssetsQuery.data?.folders ?? [];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 font-mono backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Import 3D Model"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col border border-stark-borderStrong bg-stark-surface shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-stark-border bg-stark-panel px-4 py-3">
          <div className="flex items-center gap-2">
            <FileUp className="h-4 w-4 text-stark-accent" />
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-stark-text">
                Import 3D Model
              </h2>
              <p className="text-[10px] text-stark-dim">
                Supported formats: GLB, glTF, OBJ, STL, PLY (max 50 MB)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={closeModal}
            aria-label="Close Import Modal"
            className="border border-stark-border p-1 text-stark-dim hover:border-stark-borderStrong hover:text-stark-text"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-4 text-xs">
          {/* Drag & Drop / Picker */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDraggingOver(true);
            }}
            onDragLeave={() => setDraggingOver(false)}
            onDrop={handleDrop}
            className={`border border-dashed p-5 text-center transition-colors ${
              draggingOver
                ? "border-stark-accent bg-stark-accentMuted/40"
                : "border-stark-borderStrong bg-stark-panel"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPTED_EXTENSIONS}
              onChange={handleFileChange}
              className="hidden"
              aria-label="Select 3D Model File"
            />
            <Upload className="mx-auto mb-2 h-6 w-6 text-stark-accent" />
            <p className="text-[11px] font-medium text-stark-text">
              Drag &amp; drop a 3D file here, or{" "}
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="text-stark-accent underline hover:text-cyan-300"
              >
                browse computer
              </button>
            </p>
            <p className="mt-1 text-[10px] text-stark-dim">
              Every uploaded file is scanned, measured, and stored alongside its original source file.
            </p>
          </div>

          {/* Progress */}
          {uploading && selectedFile && (
            <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
              <div className="flex items-center justify-between text-[11px]">
                <span className="flex items-center gap-1.5 text-stark-text">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-stark-accent" />
                  Inspecting {selectedFile.name} ({uploadProgress}%)
                </span>
                <button
                  type="button"
                  onClick={() => abortControllerRef.current?.abort()}
                  className="border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-[10px] text-rose-300 hover:bg-rose-500/20"
                >
                  Cancel
                </button>
              </div>
              <div className="h-1.5 w-full bg-stark-bg">
                <div
                  className="h-full bg-stark-accent transition-all"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}

          {/* Error + Retry */}
          {inspectError && (
            <div className="flex items-center justify-between border border-rose-500/40 bg-rose-950/30 p-3 text-[11px] text-rose-300">
              <span>{inspectError}</span>
              {selectedFile && (
                <button
                  type="button"
                  onClick={() => void startInspection(selectedFile)}
                  className="ml-3 flex shrink-0 items-center gap-1 border border-rose-400/50 px-2 py-1 text-[10px] hover:bg-rose-500/20"
                >
                  <RefreshCw className="h-3 w-3" />
                  Retry
                </button>
              )}
            </div>
          )}

          {/* Validation Summary */}
          {inspected && (
            <div className="space-y-3 border border-stark-border bg-stark-panel p-3">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Validated {inspected.format.toUpperCase()} ({inspected.representationKind})
                </span>
                <span className="text-[10px] text-stark-dim">
                  {inspected.filename} &middot; {formatBytes(inspected.fileSizeBytes)}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2 border-t border-stark-border pt-2 text-[10px] sm:grid-cols-6">
                <div>
                  <div className="text-stark-dim">Meshes</div>
                  <div className="font-semibold text-stark-text">{inspected.meshCount}</div>
                </div>
                <div>
                  <div className="text-stark-dim">Vertices</div>
                  <div className="font-semibold text-stark-text">
                    {inspected.vertexCount.toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-stark-dim">Triangles</div>
                  <div className="font-semibold text-stark-text">
                    {inspected.triangleCount.toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-stark-dim">Materials</div>
                  <div className="font-semibold text-stark-text">{inspected.materialCount}</div>
                </div>
                <div>
                  <div className="text-stark-dim">Textures</div>
                  <div className="font-semibold text-stark-text">
                    {inspected.hasTextures ? `Yes (${inspected.textureCount})` : "No"}
                  </div>
                </div>
                <div>
                  <div className="text-stark-dim">Normals</div>
                  <div className="font-semibold text-stark-text">
                    {inspected.hasNormals
                      ? inspected.invalidNormalCount > 0
                        ? `${inspected.invalidNormalCount} fixed`
                        : "Valid"
                      : "Missing"}
                  </div>
                </div>
              </div>

              <div className="text-[10px] text-stark-muted">
                Dimensions:{" "}
                <span className="text-stark-text">
                  {inspected.dimensions.width}m &times; {inspected.dimensions.height}m &times;{" "}
                  {inspected.dimensions.depth}m
                </span>
              </div>

              {inspected.warnings.length > 0 && (
                <div className="space-y-1 border border-amber-500/30 bg-amber-950/20 p-2 text-[10px] text-amber-200">
                  {inspected.warnings.map((w, idx) => (
                    <div key={idx} className="flex items-start gap-1.5">
                      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-400" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Import Configuration */}
              <div className="grid grid-cols-2 gap-2.5 border-t border-stark-border pt-3 text-[11px]">
                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Object Name</span>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  />
                </label>
                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Category</span>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Source Units</span>
                  <select
                    value={unitSystem}
                    onChange={(e) => setUnitSystem(e.target.value as LengthUnit)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  >
                    <option value="meter">Meters (1.0x)</option>
                    <option value="centimeter">Centimeters (0.01x)</option>
                    <option value="millimeter">Millimeters (0.001x)</option>
                    <option value="foot">Feet (0.3048x)</option>
                    <option value="inch">Inches (0.0254x)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Extra Scale</span>
                  <input
                    type="number"
                    step="0.1"
                    min="0.01"
                    max="1000"
                    value={scale}
                    onChange={(e) => setScale(e.target.value)}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  />
                </label>

                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Source Forward Axis</span>
                  <select
                    value={forwardAxis}
                    onChange={(e) => setForwardAxis(e.target.value as "+Z" | "-Z" | "+X" | "-X")}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  >
                    <option value="+Z">+Z Forward (Standard)</option>
                    <option value="-Z">-Z Forward</option>
                    <option value="+X">+X Forward</option>
                    <option value="-X">-X Forward</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Source Up Axis</span>
                  <select
                    value={upAxis}
                    onChange={(e) => setUpAxis(e.target.value as "+Y" | "+Z" | "-Y")}
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  >
                    <option value="+Y">+Y Up (glTF standard)</option>
                    <option value="+Z">+Z Up (CAD / Blender / STL)</option>
                    <option value="-Y">-Y Down</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="block text-[9px] uppercase text-stark-dim">Pivot Placement</span>
                  <select
                    value={pivotMode}
                    onChange={(e) =>
                      setPivotMode(e.target.value as "center" | "bottom_center" | "origin")
                    }
                    className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
                  >
                    <option value="bottom_center">Bottom Center (Ground Snap)</option>
                    <option value="center">Bounding Box Center</option>
                    <option value="origin">Keep Original Origin</option>
                  </select>
                </label>
              </div>

              {/* Preservation + Personal Library */}
              <div className="space-y-2 border-t border-stark-border pt-2.5 text-[10px]">
                <div className="flex flex-wrap gap-4">
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={preserveMaterials}
                      onChange={(e) => setPreserveMaterials(e.target.checked)}
                    />
                    Preserve Materials
                  </label>
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={preserveTextures}
                      onChange={(e) => setPreserveTextures(e.target.checked)}
                    />
                    Preserve Textures
                  </label>
                  <label className="flex items-center gap-1.5 text-stark-accent">
                    <input
                      type="checkbox"
                      checked={saveToPersonalLibrary}
                      onChange={(e) => setSaveToPersonalLibrary(e.target.checked)}
                    />
                    Save to My Assets Library
                  </label>
                </div>

                {saveToPersonalLibrary && (
                  <label className="block space-y-1">
                    <span className="block text-[9px] uppercase text-stark-dim">
                      Target Personal Folder (Optional)
                    </span>
                    <select
                      value={folderId}
                      onChange={(e) => setFolderId(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[10px] text-stark-text"
                    >
                      <option value="">Unfiled (Root)</option>
                      {folders.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.name} ({f.assetCount})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>

              {/* Optional Optimization */}
              <div className="space-y-1.5 border-t border-stark-border pt-2.5 text-[10px]">
                <div className="text-[9px] uppercase tracking-wider text-stark-dim">
                  Optional Mesh Optimization (Original File Retained)
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={repairNormals}
                      onChange={(e) => setRepairNormals(e.target.checked)}
                    />
                    Repair / Recompute Normals
                  </label>
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={removeDuplicates}
                      onChange={(e) => setRemoveDuplicates(e.target.checked)}
                    />
                    Merge Duplicate Vertices
                  </label>
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={compressTextures}
                      onChange={(e) => setCompressTextures(e.target.checked)}
                    />
                    Compress Textures (&gt;1024px)
                  </label>
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={generateLods}
                      onChange={(e) => setGenerateLods(e.target.checked)}
                    />
                    Generate Medium/Low LODs
                  </label>
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <label className="flex items-center gap-1.5 text-stark-text">
                    <input
                      type="checkbox"
                      checked={enableSimplify}
                      onChange={(e) => setEnableSimplify(e.target.checked)}
                    />
                    Decimate / Simplify Mesh Ratio:
                  </label>
                  {enableSimplify && (
                    <input
                      type="number"
                      min="0.1"
                      max="1.0"
                      step="0.05"
                      value={simplifyRatio}
                      onChange={(e) => setSimplifyRatio(e.target.value)}
                      className="w-16 border border-stark-borderStrong bg-stark-surface px-1.5 py-0.5 text-[10px] text-stark-text"
                    />
                  )}
                </div>
              </div>
            </div>
          )}

          {importError && (
            <div className="border border-rose-500/40 bg-rose-950/30 p-2 text-[11px] text-rose-300">
              {importError}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-stark-border bg-stark-panel px-4 py-2.5 text-[11px]">
          <button
            type="button"
            onClick={resetAll}
            className="border border-stark-border px-2.5 py-1 text-stark-muted hover:text-stark-text"
          >
            Reset
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={closeModal}
              className="border border-stark-border px-3 py-1 text-stark-muted hover:text-stark-text"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!inspected || uploading || importMutation.isPending}
              onClick={() => void handleConfirmImport()}
              className="flex items-center gap-1.5 border border-stark-accent bg-stark-accentMuted px-3.5 py-1 font-medium text-stark-accent hover:bg-stark-accent/20 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {importMutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Importing...
                </>
              ) : (
                <>
                  <Upload className="h-3.5 w-3.5" />
                  Import into Scene
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
