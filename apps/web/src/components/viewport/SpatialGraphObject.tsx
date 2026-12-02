"use client";

import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";

import { getRepresentationContentUrl } from "@/lib/api";

interface SpatialGraphPayload {
  nodes: Array<{
    id: string;
    kind: string;
    position: [number, number, number];
    label?: string;
  }>;
  edges: Array<{
    source: string;
    target: string;
    relationship: string;
    distance: number;
    confidence: number;
  }>;
}

const REL_COLORS: Record<string, [number, number, number]> = {
  point_adjacency: [0.39, 0.45, 0.55],
  surface_neighborhood: [0.22, 0.74, 0.97],
  structural_connection: [0.96, 0.65, 0.08],
  object_attachment: [0.06, 0.73, 0.51],
  object_containment: [0.66, 0.33, 0.97],
  spatial_adjacency: [0.55, 0.72, 0.98],
};

export function SpatialGraphObject({
  projectId,
  representationId,
  nodeId,
  visible,
  isSelected,
  showBoundingBox,
  clippingPlanes,
  onSelect,
}: {
  projectId: string;
  representationId: string;
  nodeId: string;
  visible: boolean;
  isSelected: boolean;
  showBoundingBox: boolean;
  clippingPlanes?: THREE.Plane[];
  onSelect: (nodeId: string) => void;
}) {
  const [graph, setGraph] = useState<SpatialGraphPayload | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const url = getRepresentationContentUrl(projectId, representationId);
    void fetch(url, { credentials: "include", signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to fetch spatial graph (${res.status})`);
        return res.json() as Promise<SpatialGraphPayload>;
      })
      .then((data) => {
        if (!controller.signal.aborted) setGraph(data);
      })
      .catch((err) => {
        if (!controller.signal.aborted) console.error("SpatialGraphObject load:", err);
      });
    return () => controller.abort();
  }, [projectId, representationId]);

  const { lineGeo, nodesGeo, bboxHelper } = useMemo(() => {
    if (!graph) return { lineGeo: null, nodesGeo: null, bboxHelper: null };
    const nodePos = new Map<string, [number, number, number]>();
    const ptsArr: number[] = [];
    for (const n of graph.nodes) {
      nodePos.set(n.id, n.position);
      ptsArr.push(n.position[0], n.position[1], n.position[2]);
    }

    const linePositions: number[] = [];
    const lineColors: number[] = [];
    for (const e of graph.edges) {
      const a = nodePos.get(e.source);
      const b = nodePos.get(e.target);
      if (!a || !b) continue;
      const col = REL_COLORS[e.relationship] ?? [0.22, 0.74, 0.97];
      linePositions.push(a[0], a[1], a[2], b[0], b[1], b[2]);
      lineColors.push(col[0], col[1], col[2], col[0], col[1], col[2]);
    }

    const lg = new THREE.BufferGeometry();
    lg.setAttribute(
      "position",
      new THREE.BufferAttribute(new Float32Array(linePositions), 3)
    );
    lg.setAttribute(
      "color",
      new THREE.BufferAttribute(new Float32Array(lineColors), 3)
    );
    lg.computeBoundingBox();

    const ng = new THREE.BufferGeometry();
    ng.setAttribute(
      "position",
      new THREE.BufferAttribute(new Float32Array(ptsArr), 3)
    );
    ng.computeBoundingBox();

    const helper = lg.boundingBox
      ? new THREE.Box3Helper(
          lg.boundingBox,
          new THREE.Color(isSelected ? "#38bdf8" : "#475569")
        )
      : null;

    return { lineGeo: lg, nodesGeo: ng, bboxHelper: helper };
  }, [graph, isSelected]);

  useEffect(() => {
    return () => {
      lineGeo?.dispose();
      nodesGeo?.dispose();
      if (bboxHelper) {
        bboxHelper.geometry.dispose();
        (bboxHelper.material as THREE.Material).dispose();
      }
    };
  }, [lineGeo, nodesGeo, bboxHelper]);

  if (!visible || !lineGeo || !nodesGeo) return null;

  return (
    <group name={`spatial_graph_${nodeId}`}>
      <lineSegments
        geometry={lineGeo}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(nodeId);
        }}
      >
        <lineBasicMaterial
          vertexColors
          transparent
          opacity={isSelected ? 0.95 : 0.7}
          clippingPlanes={clippingPlanes}
        />
      </lineSegments>
      <points
        geometry={nodesGeo}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(nodeId);
        }}
      >
        <pointsMaterial
          size={isSelected ? 0.08 : 0.055}
          sizeAttenuation
          color={isSelected ? "#f59e0b" : "#38bdf8"}
          clippingPlanes={clippingPlanes}
        />
      </points>
      {showBoundingBox && bboxHelper && <primitive object={bboxHelper} />}
    </group>
  );
}
