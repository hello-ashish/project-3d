import type { SceneNode } from "@stark/scene-schema";

export type ToolbarActionId =
  | "undo"
  | "redo"
  | "select"
  | "add"
  | "move"
  | "rotate"
  | "scale"
  | "snap"
  | "grid"
  | "view"
  | "more";

export interface ToolbarVisibilityLayout {
  inlineIds: ToolbarActionId[];
  overflowIds: ToolbarActionId[];
}

export function computeVisibleToolbarActions(
  viewportWidth: number
): ToolbarVisibilityLayout {
  if (viewportWidth >= 1260) {
    return {
      inlineIds: [
        "undo",
        "redo",
        "select",
        "add",
        "move",
        "rotate",
        "scale",
        "snap",
        "grid",
        "view",
        "more",
      ],
      overflowIds: [],
    };
  }
  if (viewportWidth >= 1024) {
    return {
      inlineIds: ["undo", "redo", "select", "add", "move", "rotate", "scale", "more"],
      overflowIds: ["snap", "grid", "view"],
    };
  }
  return {
    inlineIds: ["undo", "redo", "select", "add", "move", "more"],
    overflowIds: ["rotate", "scale", "snap", "grid", "view"],
  };
}

export function snapLinearValue(
  value: number,
  step: number,
  enabled: boolean
): number {
  if (!enabled || step <= 0) return value;
  return Math.round(value / step) * step;
}

export function snapRotationDegrees(
  angleDeg: number,
  incrementDeg: number,
  enabled: boolean
): number {
  if (!enabled || incrementDeg <= 0) return angleDeg;
  return Math.round(angleDeg / incrementDeg) * incrementDeg;
}

export function getNodeDimensions(node: SceneNode): {
  width: number;
  height: number;
  depth: number;
} {
  const cfg = (node.parametricConfig ?? {}) as Record<string, unknown>;
  const scl = node.transform?.scale ?? { x: 1, y: 1, z: 1 };
  const sx = Math.max(0.05, Math.abs(scl.x ?? 1));
  const sy = Math.max(0.05, Math.abs(scl.y ?? 1));
  const sz = Math.max(0.05, Math.abs(scl.z ?? 1));

  if (node.assetDefinitionId && node.parametricConfig) {
    const slug = String(node.metadata?.librarySlug ?? "");
    let w: number | null = null;
    let h: number | null = null;
    let d: number | null = null;

    if (slug === "shape.sphere" && typeof cfg.radius === "number") {
      w = h = d = cfg.radius * 2;
    } else if (slug === "shape.cylinder" && typeof cfg.height === "number") {
      const r = Math.max(Number(cfg.radiusTop ?? 0.4), Number(cfg.radiusBottom ?? 0.4));
      w = d = r * 2;
      h = cfg.height;
    } else if (
      (slug === "shape.cone" || slug === "shape.capsule" || slug === "shape.polygon_extrusion") &&
      typeof cfg.radius === "number" &&
      typeof cfg.height === "number"
    ) {
      w = d = cfg.radius * 2;
      h = cfg.height;
    } else if (slug === "shape.torus" && typeof cfg.majorRadius === "number") {
      const minor = Number(cfg.minorRadius ?? 0.14);
      w = d = (cfg.majorRadius + minor) * 2;
      h = minor * 2;
    } else if (slug === "shape.plane") {
      w = typeof cfg.width === "number" ? cfg.width : 2;
      h = typeof cfg.thickness === "number" ? cfg.thickness : 0.04;
      d = typeof cfg.depth === "number" ? cfg.depth : 2;
    } else if (slug === "arch.wall" || slug === "arch.interior_wall") {
      w = typeof cfg.length === "number" ? cfg.length : 3;
      h = typeof cfg.height === "number" ? cfg.height : 2.8;
      d = typeof cfg.thickness === "number" ? cfg.thickness : 0.25;
    } else if (slug === "arch.floor") {
      w = typeof cfg.length === "number" ? cfg.length : 4.4;
      h = typeof cfg.thickness === "number" ? cfg.thickness : 0.22;
      d = typeof cfg.width === "number" ? cfg.width : 3.4;
    } else if (slug === "arch.roof") {
      const ov = Number(cfg.overhang ?? 0.25);
      w = (typeof cfg.width === "number" ? cfg.width : 4.6) + 2 * ov;
      d = (typeof cfg.length === "number" ? cfg.length : 3.6) + 2 * ov;
      if (String(cfg.roofType || "gable") === "flat") {
        h = (typeof cfg.thickness === "number" ? cfg.thickness : 0.22) * 0.75;
      } else {
        const slopeDeg = Number(cfg.slope ?? 24);
        const span = String(cfg.roofType) === "single_slope" ? w : w * 0.5;
        h = Math.max(0.12, Math.tan((slopeDeg * Math.PI) / 180) * span);
      }
    } else if (slug === "arch.column") {
      w = d = typeof cfg.width === "number" ? cfg.width : 0.36;
      h = typeof cfg.height === "number" ? cfg.height : 2.8;
    } else if (slug === "arch.beam") {
      w = typeof cfg.length === "number" ? cfg.length : 3.6;
      h = typeof cfg.height === "number" ? cfg.height : 0.34;
      d = typeof cfg.width === "number" ? cfg.width : 0.22;
    } else if (slug === "arch.stairs") {
      w = typeof cfg.width === "number" ? cfg.width : 1.2;
      h = typeof cfg.totalHeight === "number" ? cfg.totalHeight : 1.8;
      const steps = Math.max(2, Number(cfg.steps ?? 10));
      const tread = Number(cfg.treadDepth ?? 0.28);
      d = steps * tread;
    } else if (slug === "arch.railing") {
      w = typeof cfg.length === "number" ? cfg.length : 2.4;
      h = typeof cfg.height === "number" ? cfg.height : 0.95;
      d = typeof cfg.railThickness === "number" ? cfg.railThickness : 0.06;
    } else if (slug === "arch.door" || slug === "arch.window") {
      w = typeof cfg.width === "number" ? cfg.width : 1.0;
      h = typeof cfg.height === "number" ? cfg.height : 2.15;
      d = 0.14;
    }

    if (w !== null && h !== null && d !== null) {
      return {
        width: Math.max(0.05, Number((w * sx).toFixed(3))),
        height: Math.max(0.05, Number((h * sy).toFixed(3))),
        depth: Math.max(0.05, Number((d * sz).toFixed(3))),
      };
    }
  }

  if (node.bounds) {
    return {
      width: Math.max(0.05, Math.abs(node.bounds.max.x - node.bounds.min.x)),
      height: Math.max(0.05, Math.abs(node.bounds.max.y - node.bounds.min.y)),
      depth: Math.max(0.05, Math.abs(node.bounds.max.z - node.bounds.min.z)),
    };
  }
  const width =
    typeof cfg.width === "number"
      ? cfg.width
      : typeof cfg.length === "number"
        ? cfg.length
        : 1;
  const height =
    typeof cfg.height === "number"
      ? cfg.height
      : typeof cfg.totalHeight === "number"
        ? cfg.totalHeight
        : 1;
  const depth =
    typeof cfg.depth === "number"
      ? cfg.depth
      : typeof cfg.thickness === "number"
        ? cfg.thickness
        : 1;
  return {
    width: Math.max(0.05, width * sx),
    height: Math.max(0.05, height * sy),
    depth: Math.max(0.05, depth * sz),
  };
}

export function isParametricNode(node: SceneNode): boolean {
  return Boolean(
    node.assetDefinitionId &&
      node.parametricConfig &&
      typeof node.parametricConfig === "object"
  );
}

export type ResizePayload =
  | {
      mode: "parametric";
      parametricConfig: Record<string, unknown>;
    }
  | {
      mode: "scale";
      scale: { x: number; y: number; z: number };
      translation?: { x: number; y: number; z: number };
    };

function clampRounded(value: number, minVal: number, maxVal: number): number {
  return Number(Math.max(minVal, Math.min(maxVal, value)).toFixed(3));
}

export function buildNodeResizePayload(
  node: SceneNode,
  nextDims: { width: number; height: number; depth: number },
  nextTranslation?: { x: number; y: number; z: number }
): ResizePayload {
  const safeW = Math.max(0.05, Number(nextDims.width.toFixed(3)));
  const safeH = Math.max(0.05, Number(nextDims.height.toFixed(3)));
  const safeD = Math.max(0.05, Number(nextDims.depth.toFixed(3)));

  const cfg = node.parametricConfig as Record<string, unknown> | null | undefined;
  if (node.assetDefinitionId && cfg) {
    const patch: Record<string, unknown> = {};
    const slug = String(node.metadata?.librarySlug ?? "");
    if (slug === "shape.sphere") {
      patch.radius = clampRounded(Math.max(safeW, safeH, safeD) * 0.5, 0.05, 40);
    } else if (slug === "shape.cylinder") {
      const rad = clampRounded(Math.max(safeW, safeD) * 0.5, 0.05, 40);
      patch.radiusTop = rad;
      patch.radiusBottom = rad;
      patch.height = clampRounded(safeH, 0.05, 80);
    } else if (slug === "shape.cone") {
      patch.radius = clampRounded(Math.max(safeW, safeD) * 0.5, 0.05, 40);
      patch.height = clampRounded(safeH, 0.05, 80);
    } else if (slug === "shape.capsule") {
      patch.radius = clampRounded(Math.max(safeW, safeD) * 0.5, 0.05, 25);
      patch.height = clampRounded(safeH, 0.1, 80);
    } else if (slug === "shape.torus") {
      const outerRad = Math.max(0.15, Math.max(safeW, safeD) * 0.5);
      const minorR = clampRounded(safeH * 0.5, 0.03, outerRad * 0.45);
      const majorR = clampRounded(outerRad - minorR, 0.08, 40);
      patch.majorRadius = majorR;
      patch.minorRadius = minorR;
    } else if (slug === "shape.polygon_extrusion") {
      patch.radius = clampRounded(Math.max(safeW, safeD) * 0.5, 0.05, 25);
      patch.height = clampRounded(safeH, 0.05, 50);
    } else if (slug === "shape.plane") {
      patch.width = clampRounded(safeW, 0.1, 100);
      patch.thickness = clampRounded(safeH, 0.01, 2);
      patch.depth = clampRounded(safeD, 0.1, 100);
    } else if (
      slug === "shape.cube" ||
      slug === "shape.cuboid" ||
      slug === "shape.rect_prism" ||
      slug === "shape.pyramid" ||
      slug === "shape.prism" ||
      slug === "shape.wedge"
    ) {
      patch.width = clampRounded(safeW, 0.05, 80);
      patch.height = clampRounded(safeH, 0.05, 80);
      patch.depth = clampRounded(safeD, 0.05, 80);
    } else if (slug === "arch.wall" || slug === "arch.interior_wall") {
      patch.length = clampRounded(safeW, 0.2, 60);
      patch.height = clampRounded(safeH, 0.3, 15);
      patch.thickness = clampRounded(safeD, 0.05, 3);
    } else if (slug === "arch.floor") {
      patch.length = clampRounded(safeW, 0.2, 80);
      patch.width = clampRounded(safeD, 0.2, 80);
      patch.thickness = clampRounded(safeH, 0.05, 3);
    } else if (slug === "arch.roof") {
      const overhang = Number(cfg.overhang ?? 0.25);
      patch.width = clampRounded(safeW - 2 * overhang, 0.5, 60);
      patch.length = clampRounded(safeD - 2 * overhang, 0.5, 60);
      if (String(cfg.roofType || "gable") === "flat") {
        patch.thickness = clampRounded(safeH / 0.75, 0.08, 2);
      }
    } else if (slug === "arch.door") {
      patch.width = clampRounded(safeW, 0.4, 6);
      patch.height = clampRounded(safeH, 0.8, 5);
    } else if (slug === "arch.window") {
      patch.width = clampRounded(safeW, 0.3, 8);
      patch.height = clampRounded(safeH, 0.3, 6);
    } else if (slug === "arch.column") {
      patch.width = clampRounded(Math.max(safeW, safeD), 0.1, 3);
      patch.height = clampRounded(safeH, 0.4, 20);
    } else if (slug === "arch.beam") {
      patch.length = clampRounded(safeW, 0.3, 40);
      patch.height = clampRounded(safeH, 0.08, 3);
      patch.width = clampRounded(safeD, 0.06, 2);
    } else if (slug === "arch.stairs") {
      patch.width = clampRounded(safeW, 0.4, 6);
      patch.totalHeight = clampRounded(safeH, 0.3, 12);
      const steps = Math.max(2, Number(cfg.steps ?? 10));
      patch.treadDepth = clampRounded(safeD / steps, 0.12, 0.8);
    } else if (slug === "arch.railing") {
      patch.length = clampRounded(safeW, 0.3, 40);
      patch.height = clampRounded(safeH, 0.3, 2.5);
    } else {
      if ("width" in cfg) patch.width = safeW;
      if ("height" in cfg) patch.height = safeH;
      if ("depth" in cfg) patch.depth = safeD;
      if ("length" in cfg) patch.length = safeW;
      if ("thickness" in cfg) patch.thickness = safeH;
    }

    if (Object.keys(patch).length > 0) {
      return { mode: "parametric", parametricConfig: patch };
    }
  }

  const curDims = getNodeDimensions(node);
  const curScale = node.transform?.scale ?? { x: 1, y: 1, z: 1 };
  return {
    mode: "scale",
    scale: {
      x: Number(((curScale.x * safeW) / curDims.width).toFixed(4)),
      y: Number(((curScale.y * safeH) / curDims.height).toFixed(4)),
      z: Number(((curScale.z * safeD) / curDims.depth).toFixed(4)),
    },
    ...(nextTranslation ? { translation: nextTranslation } : {}),
  };
}

export interface CornerResizeComputation {
  nextDims: { width: number; height: number; depth: number };
  nextCenter: { x: number; y: number; z: number };
  scaleMultiplier: { x: number; y: number; z: number };
}

export function computeNodePivotProfile(node: SceneNode): {
  dims: { width: number; height: number; depth: number };
  centerOffsetLocal: { x: number; y: number; z: number };
  pivotRatioFromMin: { x: number; y: number; z: number };
} {
  const dims = getNodeDimensions(node);
  if (!node.bounds) {
    return {
      dims,
      centerOffsetLocal: { x: 0, y: 0, z: 0 },
      pivotRatioFromMin: { x: 0.5, y: 0.5, z: 0.5 },
    };
  }
  const t = node.transform?.translation ?? { x: 0, y: 0, z: 0 };
  const qRaw = node.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
  const worldCenterOffsetX = (node.bounds.min.x + node.bounds.max.x) * 0.5 - t.x;
  const worldCenterOffsetY = (node.bounds.min.y + node.bounds.max.y) * 0.5 - t.y;
  const worldCenterOffsetZ = (node.bounds.min.z + node.bounds.max.z) * 0.5 - t.z;

  // Approximate unrotated center offset by applying inverse quaternion
  const qLen = Math.hypot(qRaw.x, qRaw.y, qRaw.z, qRaw.w) || 1;
  const qx = -qRaw.x / qLen;
  const qy = -qRaw.y / qLen;
  const qz = -qRaw.z / qLen;
  const qw = qRaw.w / qLen;
  // v' = q * v * q^-1
  const ix = qw * worldCenterOffsetX + qy * worldCenterOffsetZ - qz * worldCenterOffsetY;
  const iy = qw * worldCenterOffsetY + qz * worldCenterOffsetX - qx * worldCenterOffsetZ;
  const iz = qw * worldCenterOffsetZ + qx * worldCenterOffsetY - qy * worldCenterOffsetX;
  const iw = -qx * worldCenterOffsetX - qy * worldCenterOffsetY - qz * worldCenterOffsetZ;
  const lx = ix * qw + iw * -qx + iy * -qz - iz * -qy;
  const ly = iy * qw + iw * -qy + iz * -qx - ix * -qz;
  const lz = iz * qw + iw * -qz + ix * -qy - iy * -qx;

  const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
  const rx = clamp01(0.5 - lx / Math.max(0.05, dims.width));
  const ry = clamp01(0.5 - ly / Math.max(0.05, dims.height));
  const rz = clamp01(0.5 - lz / Math.max(0.05, dims.depth));

  return {
    dims,
    centerOffsetLocal: { x: lx, y: ly, z: lz },
    pivotRatioFromMin: { x: rx, y: ry, z: rz },
  };
}

/**
 * Computes Canva-style resize dimensions + pivot offset so the opposite face/edge stays anchored.
 * Works identically for center-origin and bottom/corner-origin GLB models via pivotRatioFromMin.
 */
export function computeCornerResizeResult({
  baseDims,
  baseCenter,
  rotationQuat,
  handleDir,
  deltaLocal,
  aspectLock,
  snapEnabled,
  snapStep,
  pivotRatioFromMin = { x: 0.5, y: 0.5, z: 0.5 },
}: {
  baseDims: { width: number; height: number; depth: number };
  baseCenter: { x: number; y: number; z: number };
  rotationQuat?: { x: number; y: number; z: number; w: number };
  handleDir: readonly [number, number, number];
  deltaLocal: { x: number; y: number; z: number };
  aspectLock: boolean;
  snapEnabled: boolean;
  snapStep: number;
  pivotRatioFromMin?: { x: number; y: number; z: number };
}): CornerResizeComputation {
  const minDim = 0.08;
  let width = baseDims.width;
  let height = baseDims.height;
  let depth = baseDims.depth;

  if (aspectLock) {
    const activeAxes =
      (handleDir[0] !== 0 ? 1 : 0) +
      (handleDir[1] !== 0 ? 1 : 0) +
      (handleDir[2] !== 0 ? 1 : 0);
    const norm = Math.sqrt(Math.max(1, activeAxes));
    const signedDelta =
      (deltaLocal.x * handleDir[0] +
        deltaLocal.y * handleDir[1] +
        deltaLocal.z * handleDir[2]) /
      norm;
    const baseRef = Math.max(minDim, baseDims.width);
    const rawW = Math.max(minDim, baseDims.width + signedDelta);
    const snappedW = Math.max(minDim, snapLinearValue(rawW, snapStep, snapEnabled));
    const ratio = snappedW / baseRef;
    width = Number(snappedW.toFixed(3));
    height = Number(Math.max(minDim, baseDims.height * ratio).toFixed(3));
    depth = Number(Math.max(minDim, baseDims.depth * ratio).toFixed(3));
  } else {
    if (handleDir[0] !== 0) {
      const raw = Math.max(minDim, baseDims.width + deltaLocal.x * handleDir[0]);
      width = Number(Math.max(minDim, snapLinearValue(raw, snapStep, snapEnabled)).toFixed(3));
    }
    if (handleDir[1] !== 0) {
      const raw = Math.max(minDim, baseDims.height + deltaLocal.y * handleDir[1]);
      height = Number(Math.max(minDim, snapLinearValue(raw, snapStep, snapEnabled)).toFixed(3));
    }
    if (handleDir[2] !== 0) {
      const raw = Math.max(minDim, baseDims.depth + deltaLocal.z * handleDir[2]);
      depth = Number(Math.max(minDim, snapLinearValue(raw, snapStep, snapEnabled)).toFixed(3));
    }
  }

  // Opposite-corner anchoring compensating for arbitrary pivot location
  const dw = width - baseDims.width;
  const dh = height - baseDims.height;
  const dd = depth - baseDims.depth;

  const shiftAxis = (dir: number, dLen: number, ratioFromMin: number) => {
    if (dir === 0) return 0;
    return dir > 0 ? ratioFromMin * dLen : -(1 - ratioFromMin) * dLen;
  };

  const shiftX = shiftAxis(handleDir[0], dw, pivotRatioFromMin.x);
  const shiftY = shiftAxis(handleDir[1], dh, pivotRatioFromMin.y);
  const shiftZ = shiftAxis(handleDir[2], dd, pivotRatioFromMin.z);

  let worldShiftX = shiftX;
  let worldShiftY = shiftY;
  let worldShiftZ = shiftZ;
  if (rotationQuat) {
    const qLen =
      Math.hypot(rotationQuat.x, rotationQuat.y, rotationQuat.z, rotationQuat.w) || 1;
    const qx = rotationQuat.x / qLen;
    const qy = rotationQuat.y / qLen;
    const qz = rotationQuat.z / qLen;
    const qw = rotationQuat.w / qLen;
    const ix = qw * shiftX + qy * shiftZ - qz * shiftY;
    const iy = qw * shiftY + qz * shiftX - qx * shiftZ;
    const iz = qw * shiftZ + qx * shiftY - qy * shiftX;
    const iw = -qx * shiftX - qy * shiftY - qz * shiftZ;
    worldShiftX = ix * qw + iw * -qx + iy * -qz - iz * -qy;
    worldShiftY = iy * qw + iw * -qy + iz * -qx - ix * -qz;
    worldShiftZ = iz * qw + iw * -qz + ix * -qy - iy * -qx;
  }

  return {
    nextDims: { width, height, depth },
    nextCenter: {
      x: Number((baseCenter.x + worldShiftX).toFixed(4)),
      y: Number((baseCenter.y + worldShiftY).toFixed(4)),
      z: Number((baseCenter.z + worldShiftZ).toFixed(4)),
    },
    scaleMultiplier: {
      x: width / Math.max(minDim, baseDims.width),
      y: height / Math.max(minDim, baseDims.height),
      z: depth / Math.max(minDim, baseDims.depth),
    },
  };
}

/**
 * Proportional screen-friendly visual handle scale multiplier from camera distance
 * so handles stay easily grabbable at close-up and overview distances.
 */
export function computeHandleVisualScale(cameraDistance: number): number {
  if (!Number.isFinite(cameraDistance) || cameraDistance <= 0) return 1;
  return Number(Math.max(0.42, Math.min(3.8, cameraDistance / 5.5)).toFixed(3));
}

/**
 * Ensures top/bottom corner handles on thin horizontal slabs (e.g. 0.22m floor slabs)
 * retain vertical separation above the slab thickness and never clip/overlap cleanly.
 */
export function computeSlabHandleVerticalExtent(
  actualHeight: number,
  minVisualThickness = 0.38
): number {
  return Math.max(actualHeight, minVisualThickness);
}

export function computeGroundContactCenterY(
  localBoundsMinY: number | null | undefined,
  defaultHeight: number,
  surfaceY = 0
): number {
  if (typeof localBoundsMinY === "number" && Number.isFinite(localBoundsMinY)) {
    return Number((surfaceY - localBoundsMinY).toFixed(3));
  }
  return Number((surfaceY + Math.max(0.02, defaultHeight * 0.5)).toFixed(3));
}

export interface AlignmentGuideSegment {
  axis: "x" | "z";
  kind?: "center" | "edge" | "equal";
  label?: string;
  from: [number, number, number];
  to: [number, number, number];
}

export interface AlignmentSnapResult {
  x: number;
  z: number;
  snappedTargetX: string | null;
  snappedTargetZ: string | null;
  guides: AlignmentGuideSegment[];
}

function getNodeFootprintXZ(node: SceneNode): {
  cx: number;
  cz: number;
  halfW: number;
  halfD: number;
} {
  const b = node.bounds;
  const nt = node.transform?.translation;
  const dims = getNodeDimensions(node);
  const halfW =
    b?.min && b?.max
      ? Math.max(0.05, (b.max.x - b.min.x) * 0.5)
      : Math.max(0.05, dims.width * 0.5);
  const halfD =
    b?.min && b?.max
      ? Math.max(0.05, (b.max.z - b.min.z) * 0.5)
      : Math.max(0.05, dims.depth * 0.5);
  return {
    cx: nt?.x ?? (b?.min && b?.max ? (b.min.x + b.max.x) * 0.5 : 0),
    cz: nt?.z ?? (b?.min && b?.max ? (b.min.z + b.max.z) * 0.5 : 0),
    halfW,
    halfD,
  };
}

/**
 * Computes Canva/Figma-style XZ snapping & temporary visual guides:
 * 1. Center alignment (candidate center == neighbor center)
 * 2. Edge / face flush alignment (min/max face flush or touching)
 * 3. Equal-spacing distribution guides along X or Z between pairs of neighbors
 */
export function computeAlignmentSnapXZ(
  candidateX: number,
  candidateZ: number,
  candidateY: number,
  nodes: SceneNode[],
  excludeNodeId: string | null,
  threshold = 0.16,
  candidateDims?: { width: number; depth: number }
): AlignmentSnapResult {
  let x = candidateX;
  let z = candidateZ;
  const hasCandidateDims = Boolean(candidateDims);
  const halfW = Math.max(0.05, (candidateDims?.width ?? 1.0) * 0.5);
  const halfD = Math.max(0.05, (candidateDims?.depth ?? 1.0) * 0.5);

  let bestDistX = threshold;
  let bestX = x;
  let snappedTargetX: string | null = null;
  let guideX: AlignmentGuideSegment | null = null;

  let bestDistZ = threshold;
  let bestZ = z;
  let snappedTargetZ: string | null = null;
  let guideZ: AlignmentGuideSegment | null = null;

  const peers: Array<{
    name: string;
    cx: number;
    cz: number;
    halfW: number;
    halfD: number;
  }> = [];

  for (const n of nodes) {
    if (
      n.id === excludeNodeId ||
      !n.visible ||
      n.nodeType === "group" ||
      n.nodeType === "camera"
    ) {
      continue;
    }
    const fp = getNodeFootprintXZ(n);
    peers.push({ name: n.name, ...fp });

    // X-axis alignment candidates: center, left-edge, right-edge, flush-touching
    const xCandidates: Array<{
      targetCenterX: number;
      lineX: number;
      kind: "center" | "edge";
      suffix: string;
    }> = [
      { targetCenterX: fp.cx, lineX: fp.cx, kind: "center", suffix: "" },
      ...(hasCandidateDims
        ? [
            {
              targetCenterX: fp.cx - fp.halfW + halfW,
              lineX: fp.cx - fp.halfW,
              kind: "edge" as const,
              suffix: " (left edge)",
            },
            {
              targetCenterX: fp.cx + fp.halfW - halfW,
              lineX: fp.cx + fp.halfW,
              kind: "edge" as const,
              suffix: " (right edge)",
            },
            {
              targetCenterX: fp.cx + fp.halfW + halfW,
              lineX: fp.cx + fp.halfW,
              kind: "edge" as const,
              suffix: " (flush)",
            },
            {
              targetCenterX: fp.cx - fp.halfW - halfW,
              lineX: fp.cx - fp.halfW,
              kind: "edge" as const,
              suffix: " (flush)",
            },
          ]
        : []),
    ];

    for (const c of xCandidates) {
      const dist = Math.abs(candidateX - c.targetCenterX);
      if (dist < bestDistX) {
        bestDistX = dist;
        bestX = c.targetCenterX;
        snappedTargetX = `${n.name}${c.suffix}`;
        guideX = {
          axis: "z",
          kind: c.kind,
          from: [c.lineX, candidateY, Math.min(candidateZ, fp.cz) - Math.max(halfD, fp.halfD) - 0.3],
          to: [c.lineX, candidateY, Math.max(candidateZ, fp.cz) + Math.max(halfD, fp.halfD) + 0.3],
        };
      }
    }

    // Z-axis alignment candidates: center, front/back edges, flush-touching
    const zCandidates: Array<{
      targetCenterZ: number;
      lineZ: number;
      kind: "center" | "edge";
      suffix: string;
    }> = [
      { targetCenterZ: fp.cz, lineZ: fp.cz, kind: "center", suffix: "" },
      ...(hasCandidateDims
        ? [
            {
              targetCenterZ: fp.cz - fp.halfD + halfD,
              lineZ: fp.cz - fp.halfD,
              kind: "edge" as const,
              suffix: " (back edge)",
            },
            {
              targetCenterZ: fp.cz + fp.halfD - halfD,
              lineZ: fp.cz + fp.halfD,
              kind: "edge" as const,
              suffix: " (front edge)",
            },
            {
              targetCenterZ: fp.cz + fp.halfD + halfD,
              lineZ: fp.cz + fp.halfD,
              kind: "edge" as const,
              suffix: " (flush)",
            },
            {
              targetCenterZ: fp.cz - fp.halfD - halfD,
              lineZ: fp.cz - fp.halfD,
              kind: "edge" as const,
              suffix: " (flush)",
            },
          ]
        : []),
    ];

    for (const c of zCandidates) {
      const dist = Math.abs(candidateZ - c.targetCenterZ);
      if (dist < bestDistZ) {
        bestDistZ = dist;
        bestZ = c.targetCenterZ;
        snappedTargetZ = `${n.name}${c.suffix}`;
        guideZ = {
          axis: "x",
          kind: c.kind,
          from: [Math.min(candidateX, fp.cx) - Math.max(halfW, fp.halfW) - 0.3, candidateY, c.lineZ],
          to: [Math.max(candidateX, fp.cx) + Math.max(halfW, fp.halfW) + 0.3, candidateY, c.lineZ],
        };
      }
    }
  }

  x = bestX;
  z = bestZ;
  const guides: AlignmentGuideSegment[] = [];
  if (guideX) guides.push(guideX);
  if (guideZ) guides.push(guideZ);

  // Equal-spacing X & Z check between peers in the same transverse band
  for (const axisKey of ["x", "z"] as const) {
    const isX = axisKey === "x";
    const candHalfPrimary = isX ? halfW : halfD;
    const candHalfTrans = isX ? halfD : halfW;
    const candPrimary = isX ? candidateX : candidateZ;
    const candTrans = isX ? z : x;
    const bandPeers = peers
      .filter((p) => {
        const pTrans = isX ? p.cz : p.cx;
        const pHalfTrans = isX ? p.halfD : p.halfW;
        return Math.abs(pTrans - candTrans) <= Math.max(pHalfTrans, candHalfTrans) + 1.2;
      })
      .sort((a, b) => (isX ? a.cx - b.cx : a.cz - b.cz));

    for (let i = 0; i < bandPeers.length - 1; i++) {
      const prev = bandPeers[i];
      const next = bandPeers[i + 1];
      const prevEdge = (isX ? prev.cx : prev.cz) + (isX ? prev.halfW : prev.halfD);
      const nextEdge = (isX ? next.cx : next.cz) - (isX ? next.halfW : next.halfD);
      const totalFree = nextEdge - prevEdge - candHalfPrimary * 2;
      if (totalFree <= 0.12) continue;
      const equalCenter = prevEdge + totalFree * 0.5 + candHalfPrimary;
      const bestDist = isX ? bestDistX : bestDistZ;
      if (Math.abs(candPrimary - equalCenter) < Math.min(threshold, bestDist)) {
        const gap = Number((totalFree * 0.5).toFixed(2));
        const snapped = Number(equalCenter.toFixed(4));
        if (isX) {
          x = snapped;
          snappedTargetX = `Equal gap (${gap.toFixed(2)}m)`;
          guides.push(
            {
              axis: "x",
              kind: "equal",
              label: `${gap.toFixed(2)}m`,
              from: [prevEdge, candidateY, candTrans],
              to: [snapped - candHalfPrimary, candidateY, candTrans],
            },
            {
              axis: "x",
              kind: "equal",
              label: `${gap.toFixed(2)}m`,
              from: [snapped + candHalfPrimary, candidateY, candTrans],
              to: [nextEdge, candidateY, candTrans],
            }
          );
        } else {
          z = snapped;
          snappedTargetZ = `Equal gap (${gap.toFixed(2)}m)`;
          guides.push(
            {
              axis: "z",
              kind: "equal",
              label: `${gap.toFixed(2)}m`,
              from: [candTrans, candidateY, prevEdge],
              to: [candTrans, candidateY, snapped - candHalfPrimary],
            },
            {
              axis: "z",
              kind: "equal",
              label: `${gap.toFixed(2)}m`,
              from: [candTrans, candidateY, snapped + candHalfPrimary],
              to: [candTrans, candidateY, nextEdge],
            }
          );
        }
        break;
      }
    }
  }

  return { x, z, snappedTargetX, snappedTargetZ, guides };
}

/**
 * Finds the newly created duplicate node ID by diffing post-mutation scene nodes
 * against the pre-mutation node list.
 */
export function findDuplicatedNodeId(
  beforeNodes: ReadonlyArray<{ id: string }>,
  afterNodes: ReadonlyArray<{ id: string }>,
  fallbackId: string | null = null
): string | null {
  const existing = new Set(beforeNodes.map((n) => n.id));
  const created = afterNodes.filter((n) => !existing.has(n.id));
  if (created.length > 0) {
    return created[created.length - 1].id;
  }
  return fallbackId;
}

/** Pre-multiplies a rotation quaternion around World +Y by angleDeg degrees. */
export function rotateQuaternionAroundWorldY(
  q: { x: number; y: number; z: number; w: number } | undefined | null,
  angleDeg: number
): { x: number; y: number; z: number; w: number } {
  const cur = q ?? { x: 0, y: 0, z: 0, w: 1 };
  const len = Math.hypot(cur.x, cur.y, cur.z, cur.w) || 1;
  const cx = cur.x / len;
  const cy = cur.y / len;
  const cz = cur.z / len;
  const cw = cur.w / len;

  const halfRad = (angleDeg * Math.PI) / 360;
  const sy = Math.sin(halfRad);
  const cyAxis = Math.cos(halfRad);
  // World +Y quaternion (0, sy, 0, cyAxis) * cur
  const nx = cyAxis * cx + sy * cz;
  const ny = cyAxis * cy + sy * cw;
  const nz = cyAxis * cz - sy * cx;
  const nw = cyAxis * cw - sy * cy;

  const outLen = Math.hypot(nx, ny, nz, nw) || 1;
  return {
    x: Number((nx / outLen).toFixed(6)),
    y: Number((ny / outLen).toFixed(6)),
    z: Number((nz / outLen).toFixed(6)),
    w: Number((nw / outLen).toFixed(6)),
  };
}

/**
 * Computes corrected local translation Y so an object rests flush on surfaceY (0),
 * preferring live Three.js world Box3 min.y over potentially stale backend bounds.
 */
export function computeDropToFloorTranslationY(params: {
  currentTranslationY: number;
  liveWorldMinY?: number | null;
  nodeBoundsMinY?: number | null;
  fallbackHeight: number;
  surfaceY?: number;
}): number {
  const {
    currentTranslationY,
    liveWorldMinY,
    nodeBoundsMinY,
    fallbackHeight,
    surfaceY = 0,
  } = params;
  if (typeof liveWorldMinY === "number" && Number.isFinite(liveWorldMinY)) {
    return Number((currentTranslationY + (surfaceY - liveWorldMinY)).toFixed(3));
  }
  if (typeof nodeBoundsMinY === "number" && Number.isFinite(nodeBoundsMinY)) {
    return Number((currentTranslationY + (surfaceY - nodeBoundsMinY)).toFixed(3));
  }
  return Number((surfaceY + Math.max(0.02, fallbackHeight * 0.5)).toFixed(3));
}

export interface ResizeHandlePlacement {
  visualPosition: [number, number, number];
  colliderSize: [number, number, number];
  colliderLocalOffset: [number, number, number];
}

/**
 * Separates visible resize handle placement (strictly locked to the true
 * geometry bounding box corners/faces) from its invisible raycast collider so
 * thin slabs (e.g. 0.22m high) keep flush corner cubes while remaining easy
 * to pick without top/bottom hit overlap.
 */
export function computeResizeHandlePlacement(
  dims: { width: number; height: number; depth: number },
  dir: readonly [number, number, number],
  hitExtent = 0.24
): ResizeHandlePlacement {
  const halfW = Math.max(0.025, dims.width * 0.5);
  const halfH = Math.max(0.025, dims.height * 0.5);
  const halfD = Math.max(0.025, dims.depth * 0.5);

  const visualPosition: [number, number, number] = [
    dir[0] * halfW,
    dir[1] * halfH,
    dir[2] * halfD,
  ];

  // For thin objects along Y, cap collider vertical thickness and offset the
  // invisible collider outward slightly so top & bottom corners stay distinct.
  const verticalSpan = Math.max(0.06, dims.height);
  const colliderH =
    dir[1] !== 0
      ? Math.min(hitExtent, Math.max(0.075, verticalSpan * 0.8))
      : hitExtent;
  const minClearanceOffset =
    dir[1] !== 0 && verticalSpan < hitExtent
      ? dir[1] * Math.max(0, colliderH * 0.5 - halfH * 0.85)
      : 0;

  return {
    visualPosition,
    colliderSize: [hitExtent, colliderH, hitExtent],
    colliderLocalOffset: [0, Number(minClearanceOffset.toFixed(4)), 0],
  };
}

export function inferDefaultPlacementMode(item: {
  slug: string;
  categoryId?: string;
  subcategoryId?: string | null;
  tags?: string[];
}): "ground" | "surface" | "wall" {
  const s = `${item.slug} ${item.subcategoryId ?? ""} ${(item.tags ?? []).join(" ")}`.toLowerCase();
  if (
    item.slug === "arch.door" ||
    item.slug === "arch.window" ||
    s.includes("wall_lamp") ||
    s.includes("wall-mounted") ||
    s.includes("sconce") ||
    s.includes("picture") ||
    s.includes("painting") ||
    s.includes("wall_art") ||
    s.includes("wall_mirror")
  ) {
    return "wall";
  }
  if (
    item.categoryId === "household" &&
    !s.includes("fridge") &&
    !s.includes("stove") &&
    !s.includes("oven") &&
    !s.includes("washer") &&
    !s.includes("sink")
  ) {
    return "surface";
  }
  return "ground";
}

export function detectPlacementOverlap(
  pos: { x: number; y: number; z: number },
  dims: { width: number; height: number; depth: number },
  nodes: SceneNode[]
): boolean {
  const minX = pos.x - dims.width * 0.5;
  const maxX = pos.x + dims.width * 0.5;
  const minY = pos.y - dims.height * 0.5;
  const maxY = pos.y + dims.height * 0.5;
  const minZ = pos.z - dims.depth * 0.5;
  const maxZ = pos.z + dims.depth * 0.5;

  const eps = 0.05;
  for (const n of nodes) {
    if (
      !n.visible ||
      n.nodeType === "group" ||
      n.nodeType === "camera" ||
      n.nodeType === "annotation"
    ) {
      continue;
    }
    const slug = String(n.metadata?.librarySlug ?? "");
    if (slug === "arch.floor" || slug === "arch.ceiling") continue;
    const b = n.bounds;
    const nt = n.transform?.translation ?? { x: 0, y: 0, z: 0 };
    const nd = getNodeDimensions(n);
    const nMin = b?.min ?? {
      x: nt.x - nd.width * 0.5,
      y: nt.y - nd.height * 0.5,
      z: nt.z - nd.depth * 0.5,
    };
    const nMax = b?.max ?? {
      x: nt.x + nd.width * 0.5,
      y: nt.y + nd.height * 0.5,
      z: nt.z + nd.depth * 0.5,
    };

    const overlapX = Math.min(maxX, nMax.x) - Math.max(minX, nMin.x);
    const overlapY = Math.min(maxY, nMax.y) - Math.max(minY, nMin.y);
    const overlapZ = Math.min(maxZ, nMax.z) - Math.max(minZ, nMin.z);
    if (overlapX > eps && overlapY > eps && overlapZ > eps) {
      return true;
    }
  }
  return false;
}
