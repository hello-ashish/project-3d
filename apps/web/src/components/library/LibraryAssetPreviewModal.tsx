"use client";

import { useEffect, useState } from "react";
import { OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import {
  Box,
  Heart,
  Layers,
  Plus,
  RotateCw,
  X,
} from "lucide-react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

import { Badge, Button } from "@/components/ui";
import {
  disposeObject3DResources,
  loadGlbModel,
} from "@/components/viewport/spatial-data";
import {
  getLibraryAssetModelUrl,
  type LibraryAssetItem,
} from "@/lib/api";
import {
  useInstantiateLibraryAssetMutation,
  useLibraryAssetDetailQuery,
  useToggleLibraryFavoriteMutation,
} from "@/lib/queries";
import {
  useWorkspaceStore,
  type ModelLodLevel,
} from "@/stores/workspace-store";
import { useThemeStore } from "@/stores/theme-store";

function PreviewLightingEnv() {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const rt = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = rt.texture;
    return () => {
      scene.environment = null;
      rt.dispose();
      pmrem.dispose();
    };
  }, [gl, scene]);
  return null;
}

function GlbPreviewMesh({
  modelUrl,
  onError,
  onLoaded,
}: {
  modelUrl: string;
  onError: (msg: string) => void;
  onLoaded: () => void;
}) {
  const { camera } = useThree();
  const [group, setGroup] = useState<THREE.Group | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let loaded: THREE.Group | null = null;
    setGroup(null);

    void loadGlbModel(modelUrl, controller.signal)
      .then((g) => {
        if (controller.signal.aborted) {
          disposeObject3DResources(g);
          return;
        }
        const box = new THREE.Box3().setFromObject(g);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);

        // Normalize into view space center and frame camera cleanly
        g.position.sub(center);
        const radius = Math.max(size.length() * 0.5, 0.45);
        camera.position.set(radius * 1.65, radius * 1.15, radius * 1.85);
        camera.lookAt(0, 0, 0);
        camera.updateProjectionMatrix();

        loaded = g;
        setGroup(g);
        onLoaded();
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          const msg = err instanceof Error ? err.message : "3D model failed to load";
          console.error("3D library preview load error:", err);
          onError(msg);
        }
      });

    return () => {
      controller.abort();
      if (loaded) disposeObject3DResources(loaded);
    };
  }, [modelUrl, camera, onError, onLoaded]);

  if (!group) return null;
  return <primitive object={group} />;
}

export function LibraryAssetPreviewModal({
  projectId,
}: {
  projectId: string;
}) {
  const theme = useThemeStore((s) => s.theme);
  const previewBg = theme === "light" ? "#e8eef5" : "#070b12";
  const previewGrid: [string, string] =
    theme === "light" ? ["#94a3b8", "#cbd5e1"] : ["#1e293b", "#0f172a"];
  const {
    previewLibraryAssetId,
    setPreviewLibraryAssetId,
    setSelectedNodeId,
    setCenterTab,
    setSaveStatus,
  } = useWorkspaceStore();

  const detailQuery = useLibraryAssetDetailQuery(previewLibraryAssetId, projectId);
  const toggleFavMutation = useToggleLibraryFavoriteMutation();
  const instantiateMutation = useInstantiateLibraryAssetMutation(projectId);

  const [selectedVariantId, setSelectedVariantId] = useState<string | null>(null);
  const [selectedLod, setSelectedLod] = useState<ModelLodLevel>("high");
  const [lightLevel, setLightLevel] = useState<"studio" | "bright" | "soft">("studio");
  const [autoRotate, setAutoRotate] = useState<boolean>(true);
  const [previewError, setPreviewError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedVariantId(null);
    setSelectedLod("high");
    setPreviewError(null);
  }, [previewLibraryAssetId]);

  useEffect(() => {
    if (!previewLibraryAssetId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setPreviewLibraryAssetId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [previewLibraryAssetId, setPreviewLibraryAssetId]);

  if (!previewLibraryAssetId) return null;

  const asset: LibraryAssetItem | undefined = detailQuery.data;
  const dims = asset?.defaultDimensions ?? {};
  const modelUrl = asset
    ? getLibraryAssetModelUrl(asset.id, selectedVariantId, selectedLod)
    : null;

  const handleAddToScene = async () => {
    if (!asset || instantiateMutation.isPending) return;
    setSaveStatus("saving");
    try {
      const res = await instantiateMutation.mutateAsync({
        assetId: asset.id,
        variantId: selectedVariantId,
        lod: selectedLod,
      });
      setCenterTab("viewport");
      setSelectedNodeId(res.insertedNodeId);
      setSaveStatus("saved");
      setPreviewLibraryAssetId(null);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to insert asset"
      );
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="3D Asset Preview"
    >
      <div className="flex w-full max-w-3xl flex-col overflow-hidden border border-stark-borderStrong bg-stark-surface shadow-2xl">
        {/* Header */}
        <header className="flex items-center justify-between border-b border-stark-border bg-stark-panel px-4 py-2.5 font-mono">
          <div className="flex items-center gap-2">
            <Box className="h-4 w-4 text-stark-accent" />
            <span className="text-xs font-semibold uppercase tracking-wider text-stark-text">
              {asset ? asset.name : "Loading Asset Preview..."}
            </span>
            {asset && (
              <Badge tone="accent">{asset.assetType}</Badge>
            )}
          </div>
          <div className="flex items-center gap-2">
            {asset && (
              <button
                type="button"
                title={asset.isFavorite ? "Remove from Favorites" : "Add to Favorites"}
                onClick={() =>
                  void toggleFavMutation.mutate({
                    assetId: asset.id,
                    isFavorite: asset.isFavorite,
                  })
                }
                className={`border px-2 py-1 text-[11px] transition-colors ${
                  asset.isFavorite
                    ? "border-rose-500/60 bg-rose-500/15 text-rose-300"
                    : "border-stark-border bg-stark-surface text-stark-muted hover:text-stark-text"
                }`}
              >
                <Heart
                  className={`inline h-3.5 w-3.5 ${
                    asset.isFavorite ? "fill-rose-400 text-rose-400" : ""
                  }`}
                />
              </button>
            )}
            <button
              type="button"
              onClick={() => setPreviewLibraryAssetId(null)}
              className="border border-stark-border bg-stark-surface p-1 text-stark-muted hover:text-stark-text"
              aria-label="Close preview"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </header>

        {/* Body */}
        {detailQuery.isLoading || !asset ? (
          <div className="flex h-80 items-center justify-center font-mono text-xs text-stark-muted">
            Loading 3D asset metadata and geometry...
          </div>
        ) : (
          <div className="grid gap-0 md:grid-cols-[1.25fr_1fr]">
            {/* Rotatable 3D Canvas Preview */}
            <div className="relative h-80 border-b border-stark-border bg-slate-100 dark:bg-[#070b12] md:border-b-0 md:border-r">
              {modelUrl && (
                <Canvas
                  dpr={[1, 2]}
                  camera={{ fov: 40, near: 0.05, far: 120 }}
                  gl={{ antialias: true, toneMapping: THREE.ACESFilmicToneMapping }}
                >
                  <color attach="background" args={[previewBg]} />
                  <PreviewLightingEnv />
                  <ambientLight intensity={lightLevel === "bright" ? 0.85 : lightLevel === "soft" ? 0.30 : 0.50} />
                  <directionalLight position={[4, 7, 5]} intensity={lightLevel === "bright" ? 1.85 : lightLevel === "soft" ? 0.75 : 1.25} />
                  <directionalLight position={[-4, 3, -4]} intensity={lightLevel === "bright" ? 0.8 : 0.45} />
                  <gridHelper args={[6, 12, previewGrid[0], previewGrid[1]]} position={[0, -((dims.height ?? 1) * 0.5), 0]} />
                  <GlbPreviewMesh
                    modelUrl={modelUrl}
                    onError={(msg) => setPreviewError(msg)}
                    onLoaded={() => setPreviewError(null)}
                  />
                  <OrbitControls
                    enablePan={false}
                    autoRotate={autoRotate}
                    autoRotateSpeed={2.0}
                  />
                </Canvas>
              )}
              {previewError && (
                <div className="absolute inset-0 flex flex-col items-center justify-center bg-stark-surface/95 p-4 text-center font-mono text-xs text-stark-fault">
                  <div>3D preview unavailable</div>
                  <div className="mt-1 text-[10px] text-stark-dim">{previewError}</div>
                </div>
              )}

              <div className="pointer-events-none absolute bottom-2 left-2 rounded border border-stark-border bg-stark-panel/85 px-2 py-0.5 font-mono text-[10px] text-stark-muted">
                Drag to orbit · Scroll to zoom
              </div>
              <div className="absolute top-2 right-2 flex items-center gap-1">
                {(["studio", "bright", "soft"] as const).map((lvl) => (
                  <button
                    key={lvl}
                    type="button"
                    onClick={() => setLightLevel(lvl)}
                    className={`border px-1.5 py-0.5 font-mono text-[9px] uppercase ${
                      lightLevel === lvl
                        ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                        : "border-stark-border bg-stark-panel/85 text-stark-muted"
                    }`}
                  >
                    {lvl}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => setAutoRotate((prev) => !prev)}
                className={`absolute bottom-2 right-2 flex items-center gap-1 border px-2 py-0.5 font-mono text-[10px] ${
                  autoRotate
                    ? "border-stark-accent/60 bg-stark-accentMuted text-stark-accent"
                    : "border-stark-border bg-stark-panel/90 text-stark-muted"
                }`}
              >
                <RotateCw className="h-3 w-3" />
                <span>{autoRotate ? "Spinning" : "Paused"}</span>
              </button>
            </div>

            {/* Metadata, Material Info & Variants */}
            <div className="flex flex-col justify-between p-4 font-mono text-xs">
              <div className="space-y-3">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] uppercase tracking-wider text-stark-accent">
                    <span>{asset.categoryId}</span>
                    {asset.subcategoryId && (
                      <>
                        <span className="text-stark-dim">/</span>
                        <span className="text-stark-muted">
                          {asset.subcategoryId.replace(/_/g, " ")}
                        </span>
                      </>
                    )}
                  </div>
                  <h3 className="mt-1 text-sm font-semibold text-stark-text">
                    {asset.name}
                  </h3>
                  <p className="mt-1 text-[11px] leading-relaxed text-stark-muted">
                    {asset.description}
                  </p>
                </div>

                {/* Tech Specs Grid */}
                <div className="grid grid-cols-2 gap-2 border border-stark-border bg-stark-panel p-2.5 text-[11px]">
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Dimensions (W × H × D)
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {(dims.width ?? 1).toFixed(2)} × {(dims.height ?? 1).toFixed(2)} ×{" "}
                      {(dims.depth ?? 1).toFixed(2)} m
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Geometry / Polygons
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {asset.geometryType} ·{" "}
                      {(
                        asset.lodTriangleCounts?.[selectedLod] ??
                        asset.polygonCount
                      ).toLocaleString()}{" "}
                      tris
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Materials ({asset.materialSlots.length || 1})
                    </div>
                    <div className="mt-0.5 truncate text-stark-text">
                      {asset.materialSlots
                        .map((m) => String(m.name ?? "Default"))
                        .join(", ") || "Standard PBR"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      License / Version
                    </div>
                    <div className="mt-0.5 truncate text-stark-text" title={String(asset.licenseInfo?.attribution ?? asset.licenseId)}>
                      {asset.licenseId} · v{asset.version}
                    </div>
                  </div>
                </div>

                {/* LOD Detail Switcher */}
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-wider text-stark-muted">
                    Detail Level (LOD) · Normals &amp; UVs Verified
                  </div>
                  <div className="grid grid-cols-3 gap-1">
                    {(["high", "medium", "low"] as ModelLodLevel[]).map((lvl) => (
                      <button
                        key={lvl}
                        type="button"
                        onClick={() => setSelectedLod(lvl)}
                        className={`border px-2 py-1 text-[10px] uppercase ${
                          selectedLod === lvl
                            ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                            : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                        }`}
                      >
                        {lvl} (
                        {(
                          asset.lodTriangleCounts?.[lvl] ?? asset.polygonCount
                        ).toLocaleString()}
                        )
                      </button>
                    ))}
                  </div>
                </div>

                {/* Variants Selector */}
                {asset.variants.length > 0 && (
                  <div>
                    <div className="mb-1.5 flex items-center justify-between gap-1 text-[10px] uppercase tracking-wider text-stark-muted">
                      <span className="flex items-center gap-1">
                        <Layers className="h-3 w-3 text-stark-accent" />
                        <span>Available Variants</span>
                      </span>
                      <span className="text-[9px] text-stark-dim">
                        {selectedVariantId ? "Variant active" : "Default finish"}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => setSelectedVariantId(null)}
                        className={`border px-2 py-1 text-[10px] ${
                          selectedVariantId === null
                            ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                            : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                        }`}
                      >
                        Default
                      </button>
                      {asset.variants.map((v) => (
                        <button
                          key={v.id}
                          type="button"
                          onClick={() => setSelectedVariantId(v.id)}
                          className={`border px-2 py-1 text-[10px] ${
                            selectedVariantId === v.id
                              ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                              : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                          }`}
                        >
                          {v.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-4 flex items-center justify-end gap-2 border-t border-stark-border pt-3">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setPreviewLibraryAssetId(null)}
                >
                  Close
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  disabled={instantiateMutation.isPending}
                  onClick={() => void handleAddToScene()}
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>
                    {instantiateMutation.isPending ? "Adding..." : "Add to Scene"}
                  </span>
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
