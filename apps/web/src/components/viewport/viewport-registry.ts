import * as THREE from "three";

import type { ClipPlaneState } from "@/stores/workspace-store";
import type { SpatialOctreeIndex } from "./spatial-index";

export interface RegisteredPointCloud {
  nodeId: string;
  representationId: string;
  octree: SpatialOctreeIndex;
  totalPoints: number;
  hiddenMask: Set<number>;
  getWorldMatrix: () => THREE.Matrix4 | null;
}

export function buildThreeClipPlanes(clip: ClipPlaneState): THREE.Plane[] {
  if (!clip.enabled) return [];
  const sign = clip.inverted ? -1 : 1;
  const normal = new THREE.Vector3(
    clip.axis === "x" ? sign : 0,
    clip.axis === "y" ? sign : 0,
    clip.axis === "z" ? sign : 0
  );
  // Three.js Plane keeps points where normal.dot(p) + constant >= 0
  const constant = clip.inverted ? clip.offset : -clip.offset;
  return [new THREE.Plane(normal, constant)];
}
