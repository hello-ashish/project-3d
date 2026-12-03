import type { SceneNode } from "@stark/scene-schema";
import * as THREE from "three";

export interface WallSegment2D {
  nodeId: string;
  name: string;
  ax: number;
  az: number;
  bx: number;
  bz: number;
  cx: number;
  cz: number;
  length: number;
  thickness: number;
  height: number;
  yawRad: number;
  locked: boolean;
}

export function getNodeLibrarySlug(node: SceneNode): string {
  const slug = node.metadata?.librarySlug;
  return typeof slug === "string" ? slug : "";
}

export function isWallNode2D(node: SceneNode): boolean {
  const slug = getNodeLibrarySlug(node);
  const compType =
    typeof node.metadata?.componentType === "string"
      ? node.metadata.componentType
      : "";
  return (
    slug === "arch.wall" ||
    slug === "arch.interior_wall" ||
    compType === "exterior_wall" ||
    compType === "interior_wall"
  );
}

export function isFloorOrRoomNode2D(node: SceneNode): boolean {
  const slug = getNodeLibrarySlug(node);
  const compType =
    typeof node.metadata?.componentType === "string"
      ? node.metadata.componentType
      : "";
  return slug === "arch.floor" || slug === "arch.ceiling" || compType === "floor" || compType === "ceiling";
}

export function getNodeYawRad(node: SceneNode): number {
  const r = node.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
  const q = new THREE.Quaternion(r.x, r.y, r.z, r.w).normalize();
  const forwardX = new THREE.Vector3(1, 0, 0).applyQuaternion(q);
  return Math.atan2(-forwardX.z, forwardX.x);
}

export function getWallEndpoints2D(node: SceneNode): WallSegment2D {
  const cfg = (node.parametricConfig ?? {}) as Record<string, unknown>;
  const sx = Math.abs(node.transform?.scale?.x ?? 1);
  const sy = Math.abs(node.transform?.scale?.y ?? 1);
  const sz = Math.abs(node.transform?.scale?.z ?? 1);
  const rawLength =
    typeof cfg.length === "number"
      ? cfg.length * sx
      : typeof cfg.width === "number"
        ? cfg.width * sx
        : node.bounds
          ? Math.abs(node.bounds.max.x - node.bounds.min.x)
          : 3.2 * sx;
  const rawHeight =
    typeof cfg.height === "number"
      ? cfg.height * sy
      : node.bounds
        ? Math.abs(node.bounds.max.y - node.bounds.min.y)
        : 2.8 * sy;
  const rawThickness =
    typeof cfg.thickness === "number"
      ? cfg.thickness * sz
      : typeof cfg.depth === "number"
        ? cfg.depth * sz
        : 0.2 * sz;
  const length = Math.max(0.2, rawLength);
  const height = Math.max(0.2, rawHeight);
  const thickness = Math.max(0.05, rawThickness);
  const cx = node.transform?.translation?.x ?? 0;
  const cz = node.transform?.translation?.z ?? 0;
  const yawRad = getNodeYawRad(node);
  // In Three.js Y-up right-handed coords, rotating +X by +yawRad around +Y gives (cos(yaw), 0, -sin(yaw))
  const hx = Math.cos(yawRad) * (length * 0.5);
  const hz = -Math.sin(yawRad) * (length * 0.5);
  return {
    nodeId: node.id,
    name: node.name,
    ax: Number((cx - hx).toFixed(4)),
    az: Number((cz - hz).toFixed(4)),
    bx: Number((cx + hx).toFixed(4)),
    bz: Number((cz + hz).toFixed(4)),
    cx,
    cz,
    length,
    thickness,
    height,
    yawRad,
    locked: node.locked,
  };
}

export function computeWallTransformFromEndpoints2D(params: {
  ax: number;
  az: number;
  bx: number;
  bz: number;
  height: number;
  baseY?: number;
}): {
  length: number;
  center: { x: number; y: number; z: number };
  rotation: { x: number; y: number; z: number; w: number };
  yawDeg: number;
} {
  const dx = params.bx - params.ax;
  const dz = params.bz - params.az;
  const length = Math.max(0.25, Number(Math.hypot(dx, dz).toFixed(4)));
  const yawRad = Math.atan2(-dz, dx);
  const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), yawRad);
  const centerY =
    typeof params.baseY === "number"
      ? params.baseY + params.height * 0.5
      : params.height * 0.5;
  return {
    length,
    center: {
      x: Number(((params.ax + params.bx) * 0.5).toFixed(4)),
      y: Number(centerY.toFixed(4)),
      z: Number(((params.az + params.bz) * 0.5).toFixed(4)),
    },
    rotation: {
      x: Number(q.x.toFixed(6)),
      y: Number(q.y.toFixed(6)),
      z: Number(q.z.toFixed(6)),
      w: Number(q.w.toFixed(6)),
    },
    yawDeg: Number(((yawRad * 180) / Math.PI).toFixed(2)),
  };
}

export function snapPoint2D(params: {
  x: number;
  z: number;
  wallSegments: WallSegment2D[];
  excludeWallId?: string | null;
  gridStep: number;
  snapEnabled: boolean;
  cornerSnapThreshold?: number;
  anchorPoint?: { x: number; z: number } | null;
}): { x: number; z: number; snappedCorner: boolean } {
  const threshold = params.cornerSnapThreshold ?? 0.35;
  let bestDist = threshold;
  let snappedX = params.x;
  let snappedZ = params.z;
  let snappedCorner = false;

  if (params.snapEnabled) {
    for (const seg of params.wallSegments) {
      if (params.excludeWallId && seg.nodeId === params.excludeWallId) continue;
      for (const pt of [
        { x: seg.ax, z: seg.az },
        { x: seg.bx, z: seg.bz },
      ]) {
        const d = Math.hypot(params.x - pt.x, params.z - pt.z);
        if (d < bestDist) {
          bestDist = d;
          snappedX = pt.x;
          snappedZ = pt.z;
          snappedCorner = true;
        }
      }
    }
  }

  if (!snappedCorner && params.anchorPoint && params.snapEnabled) {
    // Axis ortho snap when close to horizontal or vertical relative to wall start
    const dx = Math.abs(params.x - params.anchorPoint.x);
    const dz = Math.abs(params.z - params.anchorPoint.z);
    if (dx < 0.16 && dz > 0.25) {
      snappedX = params.anchorPoint.x;
    } else if (dz < 0.16 && dx > 0.25) {
      snappedZ = params.anchorPoint.z;
    }
  }

  if (!snappedCorner && params.snapEnabled && params.gridStep > 0) {
    snappedX = Math.round(snappedX / params.gridStep) * params.gridStep;
    snappedZ = Math.round(snappedZ / params.gridStep) * params.gridStep;
  }

  return {
    x: Number(snappedX.toFixed(4)),
    z: Number(snappedZ.toFixed(4)),
    snappedCorner,
  };
}

export function projectPointOntoWall2D(
  px: number,
  pz: number,
  seg: WallSegment2D,
  openingWidth = 1.0
): { distance: number; xOffset: number; worldX: number; worldZ: number } {
  const ux = Math.cos(seg.yawRad);
  const uz = -Math.sin(seg.yawRad);
  const relX = px - seg.cx;
  const relZ = pz - seg.cz;
  const rawAlong = relX * ux + relZ * uz;
  const halfFree = Math.max(0.05, seg.length * 0.5 - openingWidth * 0.5 - 0.08);
  const clampedAlong = Math.max(-halfFree, Math.min(halfFree, rawAlong));
  const perp = Math.abs(relX * -uz + relZ * ux);
  const outOfRange = Math.abs(rawAlong) > seg.length * 0.5 + 0.25 ? Math.abs(rawAlong) - seg.length * 0.5 : 0;
  return {
    distance: perp + outOfRange,
    xOffset: Number(clampedAlong.toFixed(3)),
    worldX: Number((seg.cx + ux * clampedAlong).toFixed(4)),
    worldZ: Number((seg.cz + uz * clampedAlong).toFixed(4)),
  };
}

export interface Point2D {
  x: number;
  z: number;
}

export interface ConnectedWallEndpointRef {
  nodeId: string;
  endpoint: "a" | "b";
  otherEnd: Point2D;
  segment: WallSegment2D;
}

/**
 * Constrain a drawn endpoint from an anchor to horizontal, vertical, or 45-degree angles
 * unless angle snapping is disabled (e.g. when holding Alt).
 */
export function snapAnglePoint2D(
  anchor: Point2D,
  rawX: number,
  rawZ: number,
  options?: { allowDiagonal?: boolean; disabled?: boolean }
): Point2D {
  if (options?.disabled) {
    return { x: Number(rawX.toFixed(4)), z: Number(rawZ.toFixed(4)) };
  }
  const dx = rawX - anchor.x;
  const dz = rawZ - anchor.z;
  const dist = Math.hypot(dx, dz);
  if (dist < 0.05) {
    return { x: Number(rawX.toFixed(4)), z: Number(rawZ.toFixed(4)) };
  }
  const stepDeg = options?.allowDiagonal === false ? 90 : 45;
  const angleDeg = (Math.atan2(dz, dx) * 180) / Math.PI;
  const snappedDeg = Math.round(angleDeg / stepDeg) * stepDeg;
  if (Math.abs(angleDeg - snappedDeg) <= 10) {
    const rad = (snappedDeg * Math.PI) / 180;
    return {
      x: Number((anchor.x + Math.cos(rad) * dist).toFixed(4)),
      z: Number((anchor.z + Math.sin(rad) * dist).toFixed(4)),
    };
  }
  return { x: Number(rawX.toFixed(4)), z: Number(rawZ.toFixed(4)) };
}

/** Find all wall endpoints sharing a corner coordinate within tolerance. */
export function findConnectedWallEndpoints2D(
  target: Point2D,
  wallSegments: WallSegment2D[],
  options?: { excludeWallId?: string; tolerance?: number }
): ConnectedWallEndpointRef[] {
  const tol = options?.tolerance ?? 0.28;
  const hits: ConnectedWallEndpointRef[] = [];
  for (const seg of wallSegments) {
    if (options?.excludeWallId && seg.nodeId === options.excludeWallId) continue;
    const da = Math.hypot(seg.ax - target.x, seg.az - target.z);
    const db = Math.hypot(seg.bx - target.x, seg.bz - target.z);
    if (da <= tol && da <= db) {
      hits.push({
        nodeId: seg.nodeId,
        endpoint: "a",
        otherEnd: { x: seg.bx, z: seg.bz },
        segment: seg,
      });
    } else if (db <= tol) {
      hits.push({
        nodeId: seg.nodeId,
        endpoint: "b",
        otherEnd: { x: seg.ax, z: seg.az },
        segment: seg,
      });
    }
  }
  return hits;
}

/** Project a split click onto a wall segment and return normalized split ratio [0.15..0.85]. */
export function computeWallSplitT2D(
  px: number,
  pz: number,
  seg: WallSegment2D
): { splitT: number; splitPoint: Point2D } {
  const ux = Math.cos(seg.yawRad);
  const uz = -Math.sin(seg.yawRad);
  const relX = px - seg.ax;
  const relZ = pz - seg.az;
  const along = relX * ux + relZ * uz;
  const rawT = seg.length > 0.01 ? along / seg.length : 0.5;
  const clampedT = Number(Math.max(0.15, Math.min(0.85, rawT)).toFixed(4));
  return {
    splitT: clampedT,
    splitPoint: {
      x: Number((seg.ax + ux * seg.length * clampedT).toFixed(4)),
      z: Number((seg.az + uz * seg.length * clampedT).toFixed(4)),
    },
  };
}

function segmentsCross2D(a1: Point2D, a2: Point2D, b1: Point2D, b2: Point2D): boolean {
  const orient = (p: Point2D, q: Point2D, r: Point2D) =>
    (q.x - p.x) * (r.z - p.z) - (q.z - p.z) * (r.x - p.x);
  const o1 = orient(a1, a2, b1);
  const o2 = orient(a1, a2, b2);
  const o3 = orient(b1, b2, a1);
  const o4 = orient(b1, b2, a2);
  return o1 * o2 < -1e-9 && o3 * o4 < -1e-9;
}

/** Validate a 2D polygon room boundary for minimum size, area, and non-self-intersection. */
export function checkPolygonValid2D(points: Point2D[]): {
  valid: boolean;
  areaSqm: number;
  perimeterM: number;
  error?: string;
} {
  if (points.length < 3) {
    return { valid: false, areaSqm: 0, perimeterM: 0, error: "Need at least 3 vertices." };
  }
  let doubleArea = 0;
  let perimeter = 0;
  for (let i = 0; i < points.length; i++) {
    const cur = points[i];
    const nxt = points[(i + 1) % points.length];
    const edgeLen = Math.hypot(nxt.x - cur.x, nxt.z - cur.z);
    if (edgeLen < 0.2) {
      return { valid: false, areaSqm: 0, perimeterM: 0, error: "Edges must be at least 0.2m." };
    }
    perimeter += edgeLen;
    doubleArea += cur.x * nxt.z - nxt.x * cur.z;
  }
  const areaSqm = Math.abs(doubleArea) * 0.5;
  if (areaSqm < 0.25) {
    return { valid: false, areaSqm: Number(areaSqm.toFixed(2)), perimeterM: Number(perimeter.toFixed(2)), error: "Polygon area must be at least 0.25 m²." };
  }
  for (let i = 0; i < points.length; i++) {
    const a1 = points[i];
    const a2 = points[(i + 1) % points.length];
    for (let j = i + 2; j < points.length; j++) {
      if (i === 0 && j === points.length - 1) continue;
      const b1 = points[j];
      const b2 = points[(j + 1) % points.length];
      if (segmentsCross2D(a1, a2, b1, b2)) {
        return {
          valid: false,
          areaSqm: Number(areaSqm.toFixed(2)),
          perimeterM: Number(perimeter.toFixed(2)),
          error: "Polygon edges cannot cross each other.",
        };
      }
    }
  }
  return {
    valid: true,
    areaSqm: Number(areaSqm.toFixed(2)),
    perimeterM: Number(perimeter.toFixed(2)),
  };
}

/** Detect an enclosed polygon room loop formed by existing connected wall segments. */
export function detectClosedRoomLoop2D(
  wallSegments: WallSegment2D[],
  tolerance = 0.25
): { points: Point2D[]; areaSqm: number; perimeterM: number } | null {
  if (wallSegments.length < 3) return null;

  const nodes: Point2D[] = [];
  const keyFor = (pt: Point2D): number => {
    for (let i = 0; i < nodes.length; i++) {
      if (Math.hypot(nodes[i].x - pt.x, nodes[i].z - pt.z) <= tolerance) return i;
    }
    nodes.push({ x: Number(pt.x.toFixed(3)), z: Number(pt.z.toFixed(3)) });
    return nodes.length - 1;
  };

  const adj = new Map<number, Set<number>>();
  const addEdge = (u: number, v: number) => {
    if (u === v) return;
    if (!adj.has(u)) adj.set(u, new Set());
    if (!adj.has(v)) adj.set(v, new Set());
    adj.get(u)!.add(v);
    adj.get(v)!.add(u);
  };

  for (const seg of wallSegments) {
    addEdge(keyFor({ x: seg.ax, z: seg.az }), keyFor({ x: seg.bx, z: seg.bz }));
  }

  let bestLoop: { points: Point2D[]; areaSqm: number; perimeterM: number } | null = null;
  const maxDepth = 16;

  const dfs = (start: number, cur: number, path: number[], visited: Set<number>) => {
    const nbrs = Array.from(adj.get(cur) ?? []);
    for (const nxt of nbrs) {
      if (nxt === start && path.length >= 3) {
        const poly = path.map((idx) => nodes[idx]);
        const check = checkPolygonValid2D(poly);
        if (check.valid && (!bestLoop || check.areaSqm > bestLoop.areaSqm)) {
          bestLoop = { points: poly, areaSqm: check.areaSqm, perimeterM: check.perimeterM };
        }
        continue;
      }
      if (!visited.has(nxt) && path.length < maxDepth) {
        visited.add(nxt);
        path.push(nxt);
        dfs(start, nxt, path, visited);
        path.pop();
        visited.delete(nxt);
      }
    }
  };

  for (let i = 0; i < nodes.length; i++) {
    dfs(i, i, [i], new Set([i]));
  }
  return bestLoop;
}

export function formatFloorplanLength(meters: number, unitSystem: "metric" | "imperial"): string {
  if (unitSystem === "imperial") {
    const totalInches = meters * 39.3701;
    const feet = Math.floor(totalInches / 12);
    const inches = Math.round(totalInches % 12);
    if (inches === 12) return `${feet + 1}' 0"`;
    return `${feet}' ${inches}"`;
  }
  return `${meters.toFixed(2)}m`;
}

export function formatFloorplanArea(sqm: number, unitSystem: "metric" | "imperial"): string {
  if (unitSystem === "imperial") {
    return `${(sqm * 10.7639).toFixed(1)} ft²`;
  }
  return `${sqm.toFixed(1)} m²`;
}
