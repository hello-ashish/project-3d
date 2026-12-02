import * as THREE from "three";

export interface CameraPresetPose {
  target: THREE.Vector3;
  position: THREE.Vector3;
  orthoZoom: number | null;
}

const DEFAULT_FALLBACK_BOX = new THREE.Box3(
  new THREE.Vector3(-2, -0.5, -2),
  new THREE.Vector3(2, 2, 2)
);

/** Compute deterministic framing pose for an explicit camera command. */
export function computeCameraPresetPose(params: {
  commandType:
    | "reset"
    | "focus"
    | "front"
    | "back"
    | "left"
    | "right"
    | "top"
    | "bottom";
  box: THREE.Box3 | null;
  cameraMode: "perspective" | "orthographic";
  currentPosition: THREE.Vector3;
  currentTarget: THREE.Vector3;
  fovDeg?: number;
  viewportWidth: number;
  viewportHeight: number;
}): CameraPresetPose {
  const {
    commandType,
    box,
    cameraMode,
    currentPosition,
    currentTarget,
    fovDeg = 50,
    viewportWidth,
    viewportHeight,
  } = params;

  const targetBox =
    box && !box.isEmpty() ? box : DEFAULT_FALLBACK_BOX.clone();
  const center = new THREE.Vector3();
  const boxSize = new THREE.Vector3();
  targetBox.getCenter(center);
  targetBox.getSize(boxSize);

  const radius = Math.max(0.35, boxSize.length() * 0.5);
  const halfFov = THREE.MathUtils.degToRad(Math.max(20, fovDeg) * 0.5);
  const fitDist = Math.max(
    1.85,
    (radius / Math.max(0.15, Math.sin(halfFov))) * 1.18
  );

  const dir = new THREE.Vector3();
  switch (commandType) {
    case "front":
      dir.set(0, 0.08, 1);
      break;
    case "back":
      dir.set(0, 0.08, -1);
      break;
    case "left":
      dir.set(-1, 0.08, 0);
      break;
    case "right":
      dir.set(1, 0.08, 0);
      break;
    case "top":
      dir.set(0.001, 1, 0.001);
      break;
    case "bottom":
      dir.set(0.001, -1, 0.001);
      break;
    case "focus": {
      dir.subVectors(currentPosition, currentTarget);
      if (dir.lengthSq() < 1e-4) {
        dir.set(1, 0.72, 1);
      }
      break;
    }
    case "reset":
    default:
      dir.set(1, 0.72, 1);
      break;
  }
  dir.normalize();

  const position = center.clone().addScaledVector(dir, fitDist);
  const orthoZoom =
    cameraMode === "orthographic"
      ? Math.max(
          8,
          Math.min(viewportWidth, viewportHeight) / Math.max(radius * 2.8, 0.8)
        )
      : null;

  return { target: center, position, orthoZoom };
}

export interface CameraAxisPosition {
  x: number;
  y: number;
  z: number;
}

export type CameraSlideAxis = "x" | "y" | "z";

/**
 * Translates camera position and OrbitControls target equally along a single world axis
 * so sliding X, Y, or Z glides the view smoothly without unintended rotation or gimbal flips.
 */
export function translateCameraAlongAxis(
  currentPosition: CameraAxisPosition,
  currentTarget: CameraAxisPosition,
  axis: CameraSlideAxis,
  nextValue: number
): { position: CameraAxisPosition; target: CameraAxisPosition } {
  const safeValue = Number.isFinite(nextValue) ? nextValue : currentPosition[axis];
  const delta = safeValue - currentPosition[axis];
  return {
    position: {
      ...currentPosition,
      [axis]: safeValue,
    },
    target: {
      ...currentTarget,
      [axis]: currentTarget[axis] + delta,
    },
  };
}

/**
 * Returns symmetric [min, max] bounds for a camera axis slider, expanding cleanly
 * whenever the current coordinate moves beyond the default span.
 */
export function computeCameraSliderRange(
  value: number,
  baseExtent = 20
): [number, number] {
  const safeBase = Math.max(5, baseExtent);
  const absVal = Number.isFinite(value) ? Math.abs(value) : 0;
  if (absVal <= safeBase - 2) {
    return [-safeBase, safeBase];
  }
  const expanded = Math.min(500, Math.ceil((absVal + 5) / 10) * 10);
  return [-expanded, expanded];
}

export interface ThumbnailFraming {
  cameraPosition: THREE.Vector3;
  lookAt: THREE.Vector3;
  near: number;
  far: number;
}

/** Compute deterministic 3/4 isometric framing for a centered axis-aligned bounding box. */
export function computeThumbnailCameraFraming(
  size: THREE.Vector3,
  fovDeg = 34
): ThumbnailFraming {
  const maxDim = Math.max(0.05, size.x, size.y, size.z);
  const sphereRadius = Math.max(0.04, size.length() * 0.5);
  const halfFovRad = THREE.MathUtils.degToRad(fovDeg * 0.5);
  const dist = Math.max(
    maxDim * 1.45,
    (sphereRadius / Math.max(0.15, Math.sin(halfFovRad))) * 1.18
  );
  const viewDir = new THREE.Vector3(0.76, 0.58, 0.86).normalize();
  const cameraPosition = viewDir.multiplyScalar(dist);
  return {
    cameraPosition,
    lookAt: new THREE.Vector3(0, 0, 0),
    near: Math.max(0.01, dist * 0.02),
    far: Math.max(50, dist * 8),
  };
}
