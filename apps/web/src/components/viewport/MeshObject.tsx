"use client";

import { memo, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

import { getRepresentationContentUrl } from "@/lib/api";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { createConfiguredMaterialTexture } from "./material-textures";
import {
  disposeObject3DResources,
  loadGlbModel,
  loadPlyGeometryWithBudget,
  type LoadedPlyResult,
} from "./spatial-data";

interface MeshObjectProps {
  projectId: string;
  representationId: string;
  format: string;
  nodeId: string;
  visible: boolean;
  isSelected: boolean;
  showBoundingBox: boolean;
  clippingPlanes?: THREE.Plane[];
  materialOverrides?: Record<string, unknown> | null;
  onSelect: (nodeId: string, additive?: boolean) => void;
  onPickSurfacePoint?: (point: [number, number, number], nodeId: string) => void;
  onGeometryLoaded?: (nodeId: string) => void;
}

export const MeshObject = memo(function MeshObject({
  projectId,
  representationId,
  format,
  nodeId,
  visible,
  isSelected,
  showBoundingBox,
  clippingPlanes,
  materialOverrides,
  onSelect,
  onPickSurfacePoint,
  onGeometryLoaded,
}: MeshObjectProps) {
  const meshRenderMode = useWorkspaceStore((s) => s.meshRenderMode);
  const meshShowEdges = useWorkspaceStore((s) => s.meshShowEdges);
  const meshSurfaceColor = useWorkspaceStore((s) => s.meshSurfaceColor);
  const pointSize = useWorkspaceStore((s) => s.pointSize);
  const viewingMode = useWorkspaceStore((s) => s.viewingMode);
  const viewportAppearance = useWorkspaceStore((s) => s.viewportAppearance);
  const hasPendingPlacement = useWorkspaceStore((s) => Boolean(s.pendingPlacementAsset));
  const draggedMaterialPreview = useWorkspaceStore((s) => s.draggedMaterialPreview);
  const setNodeMaterialMeta = useWorkspaceStore((s) => s.setNodeMaterialMeta);
  const isDropPreviewHovered = draggedMaterialPreview?.nodeId === nodeId;

  const [plyMesh, setPlyMesh] = useState<LoadedPlyResult | null>(null);
  const [glbGroup, setGlbGroup] = useState<THREE.Group | null>(null);
  const matOverrideSeqRef = useRef(0);
  const ownedTexturesRef = useRef<THREE.Texture[]>([]);
  const onGeometryLoadedRef = useRef(onGeometryLoaded);
  onGeometryLoadedRef.current = onGeometryLoaded;

  const isGlb = format.toLowerCase() === "glb" || format.toLowerCase() === "gltf";

  useEffect(() => {
    const controller = new AbortController();
    const url = getRepresentationContentUrl(projectId, representationId);
    let activePly: LoadedPlyResult | null = null;
    let activeGlb: THREE.Group | null = null;

    if (isGlb) {
      void loadGlbModel(url, controller.signal)
        .then((group) => {
          if (controller.signal.aborted) {
            disposeObject3DResources(group);
            return;
          }
          const slotsSet = new Set<string>();
          let hasUvs = false;
          group.traverse((child) => {
            const m = child as THREE.Mesh;
            if (!m.isMesh) return;
            if (m.geometry?.attributes?.uv) {
              hasUvs = true;
            }
            const mats = Array.isArray(m.material) ? m.material : [m.material];
            mats.forEach((mt, idx) => {
              if (!mt) return;
              const nm = mt.name && mt.name.trim() ? mt.name.trim() : `Surface_${idx + 1}`;
              if (!mt.name) mt.name = nm;
              slotsSet.add(nm);
            });
          });
          setNodeMaterialMeta(nodeId, {
            slots: Array.from(slotsSet),
            hasUvs,
          });
          activeGlb = group;
          setGlbGroup(group);
          onGeometryLoadedRef.current?.(nodeId);
        })
        .catch((err) => {
          if (!controller.signal.aborted) console.error("GLB load error:", err);
        });
    } else {
      void loadPlyGeometryWithBudget(url, controller.signal)
        .then((res) => {
          if (controller.signal.aborted) {
            res.geometry.dispose();
            return;
          }
          setNodeMaterialMeta(nodeId, {
            slots: ["Surface"],
            hasUvs: Boolean(res.geometry?.attributes?.uv),
          });
          activePly = res;
          setPlyMesh(res);
          onGeometryLoadedRef.current?.(nodeId);
        })
        .catch((err) => {
          if (!controller.signal.aborted) console.error("PLY mesh load error:", err);
        });
    }

    return () => {
      controller.abort();
      if (activePly) activePly.geometry.dispose();
      if (activeGlb) disposeObject3DResources(activeGlb);
    };
  }, [projectId, representationId, isGlb, nodeId, setNodeMaterialMeta]);

  const effectiveShowEdges =
    meshShowEdges || viewingMode === "edit" || viewportAppearance === "sketch_3d";
  const effectiveWireframe =
    meshRenderMode === "wireframe" || viewportAppearance === "wireframe";

  const edgesGeo = useMemo(() => {
    if (!plyMesh || !effectiveShowEdges) return null;
    return new THREE.EdgesGeometry(plyMesh.geometry, viewingMode === "edit" ? 12 : 22);
  }, [plyMesh, effectiveShowEdges, viewingMode]);

  // Build crisp architectural edge line group for GLB meshes in 3D Sketch / Edit Topology mode
  const glbEdgesGroup = useMemo(() => {
    if (!glbGroup || !effectiveShowEdges) return null;
    const lineColor =
      viewportAppearance === "sketch_3d"
        ? "#0f172a"
        : isSelected
          ? "#38bdf8"
          : "#22d3ee";
    const lineMat = new THREE.LineBasicMaterial({
      color: lineColor,
      transparent: viewportAppearance !== "sketch_3d",
      opacity:
        viewportAppearance === "sketch_3d"
          ? 0.92
          : viewingMode === "edit"
            ? 0.55
            : 0.42,
      clippingPlanes: clippingPlanes ?? [],
    });
    const edgeParent = new THREE.Group();
    glbGroup.updateMatrixWorld(true);
    glbGroup.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        if (!mesh.geometry) return;
        const eg = new THREE.EdgesGeometry(mesh.geometry, viewingMode === "edit" ? 8 : 16);
        const seg = new THREE.LineSegments(eg, lineMat);
        seg.applyMatrix4(mesh.matrixWorld);
        edgeParent.add(seg);
      }
    });
    return edgeParent;
  }, [glbGroup, effectiveShowEdges, viewportAppearance, viewingMode, isSelected, clippingPlanes]);

  useEffect(() => {
    return () => {
      if (glbEdgesGroup) {
        disposeObject3DResources(glbEdgesGroup);
      }
    };
  }, [glbEdgesGroup]);

  useEffect(() => {
    return () => {
      edgesGeo?.dispose();
    };
  }, [edgesGeo]);

  const bboxHelper = useMemo(() => {
    const box = plyMesh?.geometry.boundingBox
      ? plyMesh.geometry.boundingBox
      : glbGroup
      ? new THREE.Box3().setFromObject(glbGroup)
      : null;
    if (!box || box.isEmpty()) return null;
    return new THREE.Box3Helper(
      box,
      new THREE.Color(isSelected ? "#38bdf8" : "#64748b")
    );
  }, [plyMesh, glbGroup, isSelected]);

  useEffect(() => {
    return () => {
      if (bboxHelper) {
        bboxHelper.geometry.dispose();
        (bboxHelper.material as THREE.Material).dispose();
      }
    };
  }, [bboxHelper]);

  // Apply PBR shadows, Phase 5 material overrides/textures, selection highlighting, appearance presets & clipping planes
  useEffect(() => {
    if (!glbGroup) return;
    const reqSeq = ++matOverrideSeqRef.current;

    const releaseOwnedTextures = () => {
      for (const tex of ownedTexturesRef.current) {
        tex.dispose();
      }
      ownedTexturesRef.current = [];
    };
    releaseOwnedTextures();

    const slotOverridesMap =
      materialOverrides &&
      typeof materialOverrides.slotOverrides === "object" &&
      materialOverrides.slotOverrides !== null
        ? (materialOverrides.slotOverrides as Record<string, Record<string, unknown>>)
        : null;

    const resolveOverrideForSlot = (
      slotName: string
    ): Record<string, unknown> | null => {
      if (!materialOverrides) return null;
      if (slotOverridesMap && slotOverridesMap[slotName]) {
        return slotOverridesMap[slotName];
      }
      const hasTopLevel =
        materialOverrides.materialId !== undefined ||
        materialOverrides.baseColorHex !== undefined ||
        materialOverrides.baseColorRgb !== undefined ||
        materialOverrides.roughness !== undefined ||
        materialOverrides.metallic !== undefined ||
        materialOverrides.opacity !== undefined ||
        materialOverrides.emissiveHex !== undefined ||
        materialOverrides.emissiveIntensity !== undefined ||
        materialOverrides.normalScale !== undefined ||
        materialOverrides.aoIntensity !== undefined ||
        materialOverrides.doubleSided !== undefined ||
        materialOverrides.customTextures !== undefined ||
        materialOverrides.uvScale !== undefined ||
        materialOverrides.uvRotationDeg !== undefined ||
        materialOverrides.uvOffset !== undefined ||
        materialOverrides.uvRepeat !== undefined ||
        materialOverrides.wrapMode !== undefined;
      return hasTopLevel ? materialOverrides : null;
    };

    const textureAssignments: Array<{
      mat: THREE.MeshStandardMaterial;
      materialId: string | null;
      customTextures: Record<string, string>;
      ov: Record<string, unknown>;
    }> = [];

    glbGroup.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.castShadow = viewportAppearance !== "low_graphics";
        mesh.receiveShadow = true;
        const mat = mesh.material as THREE.MeshStandardMaterial;
        if (!mat) return;

        if (!mesh.userData.__origMatProps) {
          mesh.userData.__origMatProps = {
            color: mat.color ? mat.color.clone() : new THREE.Color("#cbd5e1"),
            emissive: mat.emissive ? mat.emissive.clone() : new THREE.Color("#000000"),
            emissiveIntensity: mat.emissiveIntensity ?? 1.0,
            roughness: mat.roughness ?? 0.65,
            metalness: mat.metalness ?? 0.1,
            envMapIntensity: mat.envMapIntensity ?? 1.0,
            transparent: Boolean(mat.transparent),
            opacity: mat.opacity ?? 1.0,
            vertexColors: Boolean(mat.vertexColors),
            flatShading: Boolean(mat.flatShading),
            map: mat.map ?? null,
            normalMap: mat.normalMap ?? null,
            roughnessMap: mat.roughnessMap ?? null,
            aoMap: mat.aoMap ?? null,
          };
        }

        const orig = mesh.userData.__origMatProps as {
          color: THREE.Color;
          emissive: THREE.Color;
          emissiveIntensity: number;
          roughness: number;
          metalness: number;
          envMapIntensity: number;
          transparent: boolean;
          opacity: number;
          vertexColors: boolean;
          flatShading: boolean;
          map: THREE.Texture | null;
          normalMap: THREE.Texture | null;
          roughnessMap: THREE.Texture | null;
          aoMap: THREE.Texture | null;
        };

        // Reset from original GLB snapshot first
        mat.color.copy(orig.color);
        if (mat.emissive) {
          mat.emissive.copy(orig.emissive);
          mat.emissiveIntensity = orig.emissiveIntensity;
        }
        mat.roughness = orig.roughness;
        mat.metalness = orig.metalness;
        mat.envMapIntensity = viewportAppearance === "high_graphics" ? 1.15 : 0.7;
        mat.transparent = orig.transparent;
        mat.opacity = orig.opacity;
        mat.vertexColors = orig.vertexColors;
        mat.flatShading = orig.flatShading;
        mat.map = orig.map;
        mat.normalMap = orig.normalMap;
        mat.roughnessMap = orig.roughnessMap;
        mat.aoMap = orig.aoMap;
        mat.polygonOffset = false;

        // Apply Phase 5 Material / Appearance Override when active
        const ov = resolveOverrideForSlot(mat.name || "Surface");
        if (ov && viewportAppearance !== "sketch_3d" && viewportAppearance !== "wireframe") {
          const hex = typeof ov.baseColorHex === "string" ? ov.baseColorHex : null;
          const rgb = Array.isArray(ov.baseColorRgb) ? ov.baseColorRgb : null;
          const customTexMap =
            ov.customTextures && typeof ov.customTextures === "object"
              ? (ov.customTextures as Record<string, string>)
              : {};
          const hasAnyCustomTex = Object.values(customTexMap).some(
            (v) => typeof v === "string" && v.length > 0
          );
          if ((ov.materialId || hasAnyCustomTex) && ov.useTextures !== false) {
            // Albedo map carries base tint, keep white or slight tint multiplier
            mat.color.set(hex ?? "#ffffff");
            textureAssignments.push({
              mat,
              materialId: ov.materialId ? String(ov.materialId) : null,
              customTextures: customTexMap,
              ov,
            });
          } else if (hex) {
            mat.color.set(hex);
          } else if (rgb && rgb.length >= 3) {
            mat.color.setRGB(Number(rgb[0]), Number(rgb[1]), Number(rgb[2]));
          }
          if (typeof ov.roughness === "number") {
            mat.roughness = Math.max(0.02, Math.min(1.0, ov.roughness));
          }
          if (typeof ov.metallic === "number") {
            mat.metalness = Math.max(0.0, Math.min(1.0, ov.metallic));
          }
          if (typeof ov.opacity === "number") {
            const op = Math.max(0.05, Math.min(1.0, ov.opacity));
            mat.opacity = op;
            mat.transparent = op < 0.99;
          }
          if (typeof ov.normalScale === "number" && mat.normalScale) {
            const ns = Math.max(0, Math.min(4.0, ov.normalScale));
            mat.normalScale.set(ns, ns);
          }
          if (typeof ov.aoIntensity === "number") {
            mat.aoMapIntensity = Math.max(0, Math.min(2.0, ov.aoIntensity));
          }
          if (typeof ov.emissiveHex === "string" && mat.emissive) {
            mat.emissive.set(ov.emissiveHex);
          }
          if (typeof ov.emissiveIntensity === "number") {
            mat.emissiveIntensity = Math.max(0, ov.emissiveIntensity);
          }
          if (Array.isArray(ov.layers)) {
            for (const layer of ov.layers) {
              if (!layer || typeof layer !== "object" || layer.enabled === false) {
                continue;
              }
              const w = Math.max(
                0,
                Math.min(1, Number((layer as { blendWeight?: number }).blendWeight ?? 0.5))
              );
              if (typeof (layer as { colorHex?: string }).colorHex === "string") {
                mat.color.lerp(
                  new THREE.Color(String((layer as { colorHex?: string }).colorHex)),
                  w
                );
              }
              if (typeof (layer as { roughness?: number }).roughness === "number") {
                const targetR = Math.max(
                  0.02,
                  Math.min(1.0, Number((layer as { roughness?: number }).roughness))
                );
                mat.roughness = mat.roughness * (1 - w) + targetR * w;
              }
              if (typeof (layer as { metallic?: number }).metallic === "number") {
                const targetM = Math.max(
                  0.0,
                  Math.min(1.0, Number((layer as { metallic?: number }).metallic))
                );
                mat.metalness = mat.metalness * (1 - w) + targetM * w;
              }
              if (typeof (layer as { opacity?: number }).opacity === "number") {
                const targetO = Math.max(
                  0.05,
                  Math.min(1.0, Number((layer as { opacity?: number }).opacity))
                );
                mat.opacity = mat.opacity * (1 - w) + targetO * w;
                mat.transparent = mat.opacity < 0.99;
              }
            }
          }
          mat.vertexColors = false;
        }

        if (viewportAppearance === "sketch_3d") {
          const isGlass = mat.transparent || mat.opacity < 0.95;
          mat.vertexColors = false;
          mat.map = null;
          mat.normalMap = null;
          mat.roughnessMap = null;
          mat.aoMap = null;
          mat.color.set(isGlass ? "#bae6fd" : "#f8fafc");
          if (mat.emissive) mat.emissive.set("#000000");
          mat.roughness = isGlass ? 0.25 : 0.95;
          mat.metalness = 0.0;
          mat.flatShading = true;
          mat.opacity = isGlass ? 0.55 : 1.0;
          mat.transparent = isGlass;
          mat.polygonOffset = true;
          mat.polygonOffsetFactor = 1;
          mat.polygonOffsetUnits = 1;
        } else if (viewportAppearance === "low_graphics") {
          mat.flatShading = true;
          mat.roughness = 0.92;
          mat.metalness = 0.0;
        } else if (viewportAppearance === "wireframe") {
          mat.vertexColors = false;
          mat.color.set("#38bdf8");
          if (mat.emissive) mat.emissive.set("#082f49");
        }

        if (isDropPreviewHovered && mat.emissive && viewportAppearance !== "sketch_3d") {
          mat.emissive.set("#22d3ee");
          mat.emissiveIntensity = 0.55;
        } else if (isSelected && mat.emissive && viewportAppearance !== "sketch_3d") {
          if (!ov || !ov.emissiveIntensity || Number(ov.emissiveIntensity) === 0) {
            mat.emissive.set("#0ea5e9");
            mat.emissiveIntensity = 0.35;
          }
        }

        const forceSolidSurface =
          viewingMode === "game" ||
          viewingMode === "edit" ||
          viewingMode === "component" ||
          viewportAppearance === "high_graphics" ||
          viewportAppearance === "low_graphics" ||
          viewportAppearance === "sketch_3d" ||
          viewportAppearance === "wireframe";
        mat.wireframe = effectiveWireframe;
        mat.visible = forceSolidSurface || meshRenderMode !== "vertices";
        mat.side = ov?.doubleSided === false ? THREE.FrontSide : THREE.DoubleSide;
        mat.clippingPlanes = clippingPlanes ?? [];
        mat.needsUpdate = true;
      }
    });

    if (
      textureAssignments.length > 0 &&
      viewportAppearance !== "sketch_3d" &&
      viewportAppearance !== "wireframe"
    ) {
      void (async () => {
        for (const item of textureAssignments) {
          if (matOverrideSeqRef.current !== reqSeq) return;
          const uvCfg = {
            uvScale: Array.isArray(item.ov.uvScale)
              ? (item.ov.uvScale as number[])
              : undefined,
            uvRepeat: Array.isArray(item.ov.uvRepeat)
              ? (item.ov.uvRepeat as number[])
              : undefined,
            uvOffset: Array.isArray(item.ov.uvOffset)
              ? (item.ov.uvOffset as number[])
              : undefined,
            uvRotationDeg:
              typeof item.ov.uvRotationDeg === "number"
                ? item.ov.uvRotationDeg
                : undefined,
            wrapMode:
              typeof item.ov.wrapMode === "string"
                ? item.ov.wrapMode
                : undefined,
          };
          const [albedo, normal, rough, ao] = await Promise.all([
            createConfiguredMaterialTexture(
              item.materialId,
              "albedo",
              uvCfg,
              item.customTextures.albedo ?? null
            ),
            createConfiguredMaterialTexture(
              item.materialId,
              "normal",
              uvCfg,
              item.customTextures.normal ?? null
            ),
            createConfiguredMaterialTexture(
              item.materialId,
              "roughness",
              uvCfg,
              item.customTextures.roughness ?? null
            ),
            createConfiguredMaterialTexture(
              item.materialId,
              "ao",
              uvCfg,
              item.customTextures.ao ?? null
            ),
          ]);
          if (matOverrideSeqRef.current !== reqSeq) {
            albedo?.dispose();
            normal?.dispose();
            rough?.dispose();
            ao?.dispose();
            return;
          }
          if (albedo) {
            item.mat.map = albedo;
            // Neutralize base color multiplier when custom albedo texture provides the full color unless user explicitly tinted
            if (!item.ov.baseColorHex && !item.ov.baseColorRgb) {
              item.mat.color.set("#ffffff");
            }
            ownedTexturesRef.current.push(albedo);
          }
          if (normal) {
            item.mat.normalMap = normal;
            ownedTexturesRef.current.push(normal);
          }
          if (rough) {
            item.mat.roughnessMap = rough;
            ownedTexturesRef.current.push(rough);
          }
          if (ao) {
            item.mat.aoMap = ao;
            ownedTexturesRef.current.push(ao);
          }
          item.mat.needsUpdate = true;
        }
      })();
    }

    return () => {
      releaseOwnedTextures();
    };
  }, [
    glbGroup,
    meshRenderMode,
    effectiveWireframe,
    viewportAppearance,
    viewingMode,
    isSelected,
    isDropPreviewHovered,
    clippingPlanes,
    materialOverrides,
  ]);

  if (!visible) return null;

  if (isGlb && glbGroup) {
    return (
      <group name={`glb_mesh_${nodeId}`} userData={{ starkNodeId: nodeId }}>
        <primitive
          object={glbGroup}
          onClick={(e: { stopPropagation: () => void; point?: THREE.Vector3; nativeEvent?: MouseEvent }) => {
            if (hasPendingPlacement) return;
            e.stopPropagation();
            const additive = Boolean(
              e.nativeEvent?.shiftKey || e.nativeEvent?.metaKey || e.nativeEvent?.ctrlKey
            );
            onSelect(nodeId, additive);
            if (e.point && onPickSurfacePoint) {
              onPickSurfacePoint([e.point.x, e.point.y, e.point.z], nodeId);
            }
          }}
        />
        {glbEdgesGroup && <primitive object={glbEdgesGroup} />}
        {showBoundingBox && bboxHelper && <primitive object={bboxHelper} />}
      </group>
    );
  }

  if (!plyMesh) return null;

  const plyOv = materialOverrides as Record<string, unknown> | null | undefined;
  const plyColor =
    viewportAppearance === "sketch_3d"
      ? "#f8fafc"
      : viewportAppearance === "wireframe"
        ? "#38bdf8"
        : typeof plyOv?.baseColorHex === "string"
          ? plyOv.baseColorHex
          : meshSurfaceColor;
  const plyRoughness =
    typeof plyOv?.roughness === "number"
      ? plyOv.roughness
      : viewportAppearance === "low_graphics"
        ? 0.92
        : 0.65;
  const plyMetalness =
    typeof plyOv?.metallic === "number"
      ? plyOv.metallic
      : viewportAppearance === "high_graphics"
        ? 0.14
        : 0.0;
  const plyOpacity = typeof plyOv?.opacity === "number" ? plyOv.opacity : 1.0;

  return (
    <group name={`mesh_${nodeId}`} userData={{ starkNodeId: nodeId }}>
      {meshRenderMode !== "vertices" && (
        <mesh
          geometry={plyMesh.geometry}
          castShadow={viewportAppearance !== "low_graphics"}
          receiveShadow
          onClick={(e) => {
            e.stopPropagation();
            onSelect(nodeId);
            if (onPickSurfacePoint) {
              onPickSurfacePoint([e.point.x, e.point.y, e.point.z], nodeId);
            }
          }}
        >
          <meshStandardMaterial
            color={plyColor}
            emissive={isSelected ? "#0ea5e9" : "#000000"}
            emissiveIntensity={isSelected ? 0.3 : 0.0}
            wireframe={effectiveWireframe}
            flatShading={
              viewportAppearance === "sketch_3d" ||
              viewportAppearance === "low_graphics"
            }
            roughness={plyRoughness}
            metalness={plyMetalness}
            transparent={plyOpacity < 0.99}
            opacity={plyOpacity}
            side={THREE.DoubleSide}
            clippingPlanes={clippingPlanes}
          />
        </mesh>
      )}

      {meshRenderMode === "vertices" && (
        <points
          geometry={plyMesh.geometry}
          onClick={(e) => {
            e.stopPropagation();
            onSelect(nodeId);
            if (onPickSurfacePoint) {
              onPickSurfacePoint([e.point.x, e.point.y, e.point.z], nodeId);
            }
          }}
        >
          <pointsMaterial
            size={pointSize * 0.015}
            sizeAttenuation
            color={plyColor}
            clippingPlanes={clippingPlanes}
          />
        </points>
      )}

      {edgesGeo && (
        <lineSegments geometry={edgesGeo}>
          <lineBasicMaterial
            color={viewportAppearance === "sketch_3d" ? "#0f172a" : "#38bdf8"}
            transparent={viewportAppearance !== "sketch_3d"}
            opacity={viewportAppearance === "sketch_3d" ? 0.9 : 0.45}
            clippingPlanes={clippingPlanes}
          />
        </lineSegments>
      )}

      {showBoundingBox && bboxHelper && <primitive object={bboxHelper} />}
    </group>
  );
});
