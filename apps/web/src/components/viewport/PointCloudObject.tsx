"use client";

import { memo, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

import { getRepresentationContentUrl } from "@/lib/api";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { loadPlyGeometryWithBudget, type LoadedPlyResult } from "./spatial-data";
import { SpatialOctreeIndex } from "./spatial-index";
import type { RegisteredPointCloud } from "./viewport-registry";

interface PointCloudObjectProps {
  projectId: string;
  representationId: string;
  nodeId: string;
  visible: boolean;
  isSelected: boolean;
  showBoundingBox: boolean;
  hiddenPointIndices?: number[];
  clippingPlanes?: THREE.Plane[];
  onSelect: (nodeId: string) => void;
  onStatsLoaded?: (stats: {
    nodeId: string;
    totalVertices: number;
    renderedVertices: number;
    downsampledByBudget: boolean;
    hasConfidenceScalar: boolean;
  }) => void;
  onRegisterCloud?: (entry: RegisteredPointCloud | null, nodeId: string) => void;
}

const HIGHLIGHT_R = 0.98;
const HIGHLIGHT_G = 0.65;
const HIGHLIGHT_B = 0.08;

const EMPTY_POINT_SELECTION: number[] = [];

export const PointCloudObject = memo(function PointCloudObject({
  projectId,
  representationId,
  nodeId,
  visible,
  isSelected,
  showBoundingBox,
  hiddenPointIndices,
  clippingPlanes,
  onSelect,
  onStatsLoaded,
  onRegisterCloud,
}: PointCloudObjectProps) {
  const pointCloudColorMode = useWorkspaceStore((s) => s.pointCloudColorMode);
  const pointCloudUniformColor = useWorkspaceStore((s) => s.pointCloudUniformColor);
  const pointSize = useWorkspaceStore((s) => s.pointSize);
  const pointSizeAttenuation = useWorkspaceStore((s) => s.pointSizeAttenuation);
  const viewportAppearance = useWorkspaceStore((s) => s.viewportAppearance);
  const selectionPointCloudNodeId = useWorkspaceStore(
    (s) => s.selectionPointCloudNodeId
  );
  const selectedPointIndices = useWorkspaceStore((s) =>
    s.selectionPointCloudNodeId === nodeId ? s.selectedPointIndices : EMPTY_POINT_SELECTION
  );

  const [loaded, setLoaded] = useState<LoadedPlyResult | null>(null);
  const pointsRef = useRef<THREE.Points>(null);

  useEffect(() => {
    const controller = new AbortController();
    const url = getRepresentationContentUrl(projectId, representationId);
    let activeResult: LoadedPlyResult | null = null;

    void loadPlyGeometryWithBudget(url, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          res.geometry.dispose();
          return;
        }
        activeResult = res;
        setLoaded(res);
        onStatsLoaded?.({
          nodeId,
          totalVertices: res.totalVertices,
          renderedVertices: res.renderedVertices,
          downsampledByBudget: res.downsampledByBudget,
          hasConfidenceScalar: res.hasConfidenceScalar,
        });
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          console.error("PointCloudObject load error:", err);
        }
      });

    return () => {
      controller.abort();
      if (activeResult) {
        activeResult.geometry.dispose();
      }
    };
  }, [projectId, representationId, nodeId, onStatsLoaded]);

  const hiddenMask = useMemo(() => {
    return new Set<number>(hiddenPointIndices ?? []);
  }, [hiddenPointIndices]);

  const octree = useMemo(() => {
    if (!loaded) return null;
    const posAttr = loaded.geometry.getAttribute("position") as
      | THREE.BufferAttribute
      | undefined;
    if (!posAttr) return null;
    return new SpatialOctreeIndex(posAttr.array as Float32Array);
  }, [loaded]);

  useEffect(() => {
    if (!loaded || !octree || !onRegisterCloud) return;
    onRegisterCloud(
      {
        nodeId,
        representationId,
        octree,
        totalPoints: loaded.renderedVertices,
        hiddenMask,
        getWorldMatrix: () => {
          if (!pointsRef.current) return null;
          pointsRef.current.updateMatrixWorld(true);
          return pointsRef.current.matrixWorld.clone();
        },
      },
      nodeId
    );
    return () => {
      onRegisterCloud(null, nodeId);
    };
  }, [loaded, octree, hiddenMask, nodeId, representationId, onRegisterCloud]);

  // Build visible geometry excluding hiddenPointIndices while retaining orig index map
  const visibleBuffer = useMemo(() => {
    if (!loaded) return null;
    const rawPosAttr = loaded.geometry.getAttribute("position") as
      | THREE.BufferAttribute
      | undefined;
    if (!rawPosAttr) return null;
    const rawPos = rawPosAttr.array as Float32Array;
    const total = loaded.renderedVertices;

    if (hiddenMask.size === 0) {
      const origMap = new Uint32Array(total);
      for (let i = 0; i < total; i += 1) origMap[i] = i;
      return {
        geometry: loaded.geometry,
        ownsGeometry: false,
        visibleToOrig: origMap,
      };
    }

    let kept = 0;
    for (let i = 0; i < total; i += 1) {
      if (!hiddenMask.has(i)) kept += 1;
    }

    const visPos = new Float32Array(kept * 3);
    const visCol = new Float32Array(kept * 3);
    const visibleToOrig = new Uint32Array(kept);
    let w = 0;
    for (let i = 0; i < total; i += 1) {
      if (hiddenMask.has(i)) continue;
      visPos[w * 3] = rawPos[i * 3];
      visPos[w * 3 + 1] = rawPos[i * 3 + 1];
      visPos[w * 3 + 2] = rawPos[i * 3 + 2];
      visibleToOrig[w] = i;
      w += 1;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(visPos, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(visCol, 3));
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    return {
      geometry: geo,
      ownsGeometry: true,
      visibleToOrig,
    };
  }, [loaded, hiddenMask]);

  useEffect(() => {
    return () => {
      if (visibleBuffer?.ownsGeometry) {
        visibleBuffer.geometry.dispose();
      }
    };
  }, [visibleBuffer]);

  const activeSelectedSet = useMemo(() => {
    if (
      selectionPointCloudNodeId !== nodeId ||
      selectedPointIndices.length === 0
    ) {
      return null;
    }
    return new Set(selectedPointIndices);
  }, [selectionPointCloudNodeId, selectedPointIndices, nodeId]);

  // Apply base RGB / Confidence / Uniform colors plus selected point highlights
  useEffect(() => {
    if (!loaded || !visibleBuffer) return;
    const colorAttr = visibleBuffer.geometry.getAttribute("color") as
      | THREE.BufferAttribute
      | undefined;
    if (!colorAttr) return;

    const dst = colorAttr.array as Float32Array;
    const map = visibleBuffer.visibleToOrig;
    const count = map.length;

    if (pointCloudColorMode === "uniform") {
      const uniform = new THREE.Color(pointCloudUniformColor);
      for (let i = 0; i < count; i += 1) {
        const origIdx = map[i];
        if (activeSelectedSet?.has(origIdx)) {
          dst[i * 3] = HIGHLIGHT_R;
          dst[i * 3 + 1] = HIGHLIGHT_G;
          dst[i * 3 + 2] = HIGHLIGHT_B;
        } else {
          dst[i * 3] = uniform.r;
          dst[i * 3 + 1] = uniform.g;
          dst[i * 3 + 2] = uniform.b;
        }
      }
    } else {
      const src =
        pointCloudColorMode === "confidence"
          ? loaded.confidenceColors
          : loaded.rgbColors;
      for (let i = 0; i < count; i += 1) {
        const origIdx = map[i];
        if (activeSelectedSet?.has(origIdx)) {
          dst[i * 3] = HIGHLIGHT_R;
          dst[i * 3 + 1] = HIGHLIGHT_G;
          dst[i * 3 + 2] = HIGHLIGHT_B;
        } else {
          dst[i * 3] = src[origIdx * 3];
          dst[i * 3 + 1] = src[origIdx * 3 + 1];
          dst[i * 3 + 2] = src[origIdx * 3 + 2];
        }
      }
    }
    colorAttr.needsUpdate = true;
  }, [
    loaded,
    visibleBuffer,
    pointCloudColorMode,
    pointCloudUniformColor,
    activeSelectedSet,
  ]);

  const bboxLines = useMemo(() => {
    if (!visibleBuffer || !visibleBuffer.geometry.boundingBox) return null;
    const helper = new THREE.Box3Helper(
      visibleBuffer.geometry.boundingBox,
      new THREE.Color(isSelected ? "#38bdf8" : "#475569")
    );
    return helper;
  }, [visibleBuffer, isSelected]);

  useEffect(() => {
    return () => {
      if (bboxLines) {
        bboxLines.geometry.dispose();
        (bboxLines.material as THREE.Material).dispose();
      }
    };
  }, [bboxLines]);

  if (!loaded || !visibleBuffer || !visible) return null;

  const hasHighlightedSelection = Boolean(activeSelectedSet && activeSelectedSet.size > 0);
  const isSketchFallback = viewportAppearance === "sketch_3d";
  const isWireframeFallback = viewportAppearance === "wireframe";
  const useVertexColors =
    !isSketchFallback &&
    !isWireframeFallback &&
    (pointCloudColorMode !== "uniform" || hasHighlightedSelection);
  const sizeBoost = viewportAppearance === "low_graphics" ? 1.45 : 1.0;
  const effectiveSize = (pointSizeAttenuation ? pointSize * 0.018 : pointSize) * sizeBoost;
  const fallbackColor = isSketchFallback
    ? "#1e293b"
    : isWireframeFallback
      ? "#38bdf8"
      : pointCloudUniformColor;

  return (
    <group name={`pointcloud_${nodeId}`}>
      <points
        ref={pointsRef}
        geometry={visibleBuffer.geometry}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(nodeId);
        }}
      >
        <pointsMaterial
          size={effectiveSize}
          sizeAttenuation={pointSizeAttenuation}
          vertexColors={useVertexColors}
          color={useVertexColors ? "#ffffff" : fallbackColor}
          transparent={false}
          clippingPlanes={clippingPlanes}
        />
      </points>
      {showBoundingBox && bboxLines && <primitive object={bboxLines} />}
    </group>
  );
});
