"use client";

import { useEffect, useState } from "react";
import { OrbitControls } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Box, Circle, Sparkles, X } from "lucide-react";
import * as THREE from "three";

import { Badge, Button } from "@/components/ui";
import { createConfiguredMaterialTexture } from "@/components/viewport/material-textures";
import type { MaterialItem } from "@/lib/api";
import { useApplyMaterialMutation, useMaterialDetailQuery } from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

function MaterialPreviewMesh({
  material,
  shape,
}: {
  material: MaterialItem;
  shape: "sphere" | "cube";
}) {
  const [maps, setMaps] = useState<{
    albedo: THREE.Texture | null;
    normal: THREE.Texture | null;
    roughness: THREE.Texture | null;
    ao: THREE.Texture | null;
  }>({ albedo: null, normal: null, roughness: null, ao: null });

  useEffect(() => {
    let cancelled = false;
    const created: THREE.Texture[] = [];
    if (material.pattern === "solid" || material.pattern === "smooth") {
      setMaps({ albedo: null, normal: null, roughness: null, ao: null });
      return;
    }
    void (async () => {
      const uv = { uvScale: material.defaultUvScale };
      const [albedo, normal, roughness, ao] = await Promise.all([
        createConfiguredMaterialTexture(material.id, "albedo", uv),
        createConfiguredMaterialTexture(material.id, "normal", uv),
        createConfiguredMaterialTexture(material.id, "roughness", uv),
        createConfiguredMaterialTexture(material.id, "ao", uv),
      ]);
      for (const t of [albedo, normal, roughness, ao]) {
        if (t) created.push(t);
      }
      if (cancelled) {
        created.forEach((t) => t.dispose());
        return;
      }
      setMaps({ albedo, normal, roughness, ao });
    })();
    return () => {
      cancelled = true;
      created.forEach((t) => t.dispose());
    };
  }, [material.id, material.pattern, material.defaultUvScale]);

  return (
    <mesh castShadow receiveShadow>
      {shape === "sphere" ? (
        <sphereGeometry args={[1.05, 48, 32]} />
      ) : (
        <boxGeometry args={[1.55, 1.55, 1.55]} />
      )}
      <meshStandardMaterial
        color={maps.albedo ? "#ffffff" : material.baseColorHex}
        map={maps.albedo}
        normalMap={maps.normal}
        roughnessMap={maps.roughness}
        aoMap={maps.ao}
        roughness={material.roughness}
        metalness={material.metallic}
        opacity={material.opacity}
        transparent={material.opacity < 0.99}
        emissive={material.emissiveHex}
        emissiveIntensity={material.emissiveIntensity}
      />
    </mesh>
  );
}

export function MaterialPreviewModal({ projectId }: { projectId: string }) {
  const {
    previewMaterialId,
    setPreviewMaterialId,
    selectedNodeId,
    selectedNodeIds,
    setSaveStatus,
  } = useWorkspaceStore();

  const [sampleShape, setSampleShape] = useState<"sphere" | "cube">("sphere");
  const detailQuery = useMaterialDetailQuery(previewMaterialId);
  const applyMutation = useApplyMaterialMutation(projectId);

  if (!previewMaterialId) return null;

  const mat = detailQuery.data;
  const activeNodeIds =
    selectedNodeIds.length > 0
      ? selectedNodeIds
      : selectedNodeId
        ? [selectedNodeId]
        : [];

  const handleApply = async () => {
    if (!mat || activeNodeIds.length === 0) return;
    setSaveStatus("saving");
    try {
      await applyMutation.mutateAsync({
        nodeIds: activeNodeIds,
        materialId: mat.id,
        slotName: "all",
      });
      setSaveStatus("saved");
      setPreviewMaterialId(null);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to apply material"
      );
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex w-full max-w-2xl flex-col border border-stark-borderStrong bg-stark-surface shadow-2xl">
        <header className="flex items-center justify-between border-b border-stark-border px-4 py-3 font-mono text-xs uppercase tracking-wider text-stark-text">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-stark-accent" />
            <span>PBR Material Preview</span>
            {mat && <Badge tone="neutral">{mat.category}</Badge>}
          </div>
          <button
            type="button"
            onClick={() => setPreviewMaterialId(null)}
            aria-label="Close material preview"
            className="border border-stark-border p-1 text-stark-muted hover:border-stark-accent hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="grid grid-cols-1 md:grid-cols-2">
          {/* Interactive 3D Sphere / Cube Preview */}
          <div className="relative h-72 border-b border-stark-border bg-stark-canvas md:border-b-0 md:border-r">
            {mat ? (
              <Canvas
                camera={{ position: [2.2, 1.4, 2.4], fov: 40 }}
                gl={{
                  antialias: true,
                  toneMapping: THREE.ACESFilmicToneMapping,
                }}
              >
                <color attach="background" args={["#090b0f"]} />
                <hemisphereLight args={["#e0f2fe", "#1e293b", 0.9]} />
                <directionalLight position={[4, 6, 4]} intensity={1.8} />
                <directionalLight position={[-4, -2, -3]} intensity={0.6} />
                <MaterialPreviewMesh material={mat} shape={sampleShape} />
                <OrbitControls enablePan={false} />
              </Canvas>
            ) : (
              <div className="flex h-full items-center justify-center font-mono text-xs text-stark-dim">
                Loading PBR maps...
              </div>
            )}

            <div className="absolute bottom-2 left-2 flex gap-1">
              <button
                type="button"
                onClick={() => setSampleShape("sphere")}
                className={`flex items-center gap-1 border px-2 py-1 font-mono text-[10px] uppercase ${
                  sampleShape === "sphere"
                    ? "border-stark-accent bg-stark-accent/20 text-stark-accent"
                    : "border-stark-border bg-stark-panel/90 text-stark-muted"
                }`}
              >
                <Circle className="h-3 w-3" />
                <span>Sphere</span>
              </button>
              <button
                type="button"
                onClick={() => setSampleShape("cube")}
                className={`flex items-center gap-1 border px-2 py-1 font-mono text-[10px] uppercase ${
                  sampleShape === "cube"
                    ? "border-stark-accent bg-stark-accent/20 text-stark-accent"
                    : "border-stark-border bg-stark-panel/90 text-stark-muted"
                }`}
              >
                <Box className="h-3 w-3" />
                <span>Sample Cube</span>
              </button>
            </div>
          </div>

          {/* Material Specs & Apply Controls */}
          <div className="flex flex-col justify-between p-4 font-mono text-xs">
            {mat ? (
              <div className="space-y-3">
                <div>
                  <div className="text-sm font-semibold text-stark-text">
                    {mat.name}
                  </div>
                  <div className="mt-0.5 text-[10px] text-stark-dim">
                    ID: {mat.id}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 border border-stark-border bg-stark-panel p-2.5 text-[11px]">
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Base Color
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-stark-text">
                      <span
                        style={{ backgroundColor: mat.baseColorHex }}
                        className="inline-block h-3 w-3 border border-stark-borderStrong"
                      />
                      <span>{mat.baseColorHex}</span>
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Pattern
                    </div>
                    <div className="mt-0.5 uppercase text-stark-text">
                      {mat.pattern}
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Roughness
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {mat.roughness.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Metallic
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {mat.metallic.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Opacity
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {mat.opacity.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      UV Scale
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {mat.defaultUvScale[0]}×{mat.defaultUvScale[1]}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1">
                  {mat.tags.map((t) => (
                    <span
                      key={t}
                      className="border border-stark-border bg-stark-canvas px-1.5 py-0.5 text-[9px] text-stark-muted"
                    >
                      #{t}
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <div className="text-stark-dim">Loading details...</div>
            )}

            <div className="mt-4 flex items-center justify-end gap-2 border-t border-stark-border pt-3">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setPreviewMaterialId(null)}
              >
                Close
              </Button>
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={
                  !mat ||
                  activeNodeIds.length === 0 ||
                  applyMutation.isPending
                }
                onClick={() => void handleApply()}
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>
                  {activeNodeIds.length > 0
                    ? `Apply to ${activeNodeIds.length} Selected`
                    : "Select an Object First"}
                </span>
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
