"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Html, Line } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import type { LengthUnit, ScaleStatus } from "@stark/shared-types";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { formatUnitShort } from "@/components/projects/project-meta";
import { useWorkspaceStore, type TransformSpace } from "@/stores/workspace-store";
import {
  computeAlignmentSnapXZ,
  computeCornerResizeResult,
  computeHandleVisualScale,
  computeResizeHandlePlacement,
  snapLinearValue,
  snapRotationDegrees,
  type AlignmentGuideSegment,
} from "./manipulation-math";

export interface ScreenAnchorInfo {
  x: number;
  y: number;
  visible: boolean;
}

export interface LiveTransformDiagnostics {
  nodeId: string;
  nodeName: string;
  activeTool: string;
  transformSpace: TransformSpace;
  dragMode: string;
  parentId: string | null;
  worldDims: { w: number; h: number; d: number };
  worldCenter: { x: number; y: number; z: number };
  localScale: { x: number; y: number; z: number };
  parametricMode: boolean;
}

interface UnscaledLocalBounds {
  min: THREE.Vector3;
  max: THREE.Vector3;
  size: THREE.Vector3;
  center: THREE.Vector3;
  pivotRatioFromMin: { x: number; y: number; z: number };
}

type DragKind =
  | {
      kind: "ground_body";
      targetNode: SceneNode;
      targetObject: THREE.Object3D;
      startWorldPos: THREE.Vector3;
      startWorldQuat: THREE.Quaternion;
      startLocalScale: THREE.Vector3;
      dragPlane: THREE.Plane;
      startHit: THREE.Vector3;
    }
  | {
      kind: "axis_move";
      targetNode: SceneNode;
      targetObject: THREE.Object3D;
      axis: "x" | "y" | "z";
      axisWorld: THREE.Vector3;
      startWorldPos: THREE.Vector3;
      startWorldQuat: THREE.Quaternion;
      startLocalScale: THREE.Vector3;
      dragPlane: THREE.Plane;
      startHit: THREE.Vector3;
    }
  | {
      kind: "rotate_ring";
      targetNode: SceneNode;
      targetObject: THREE.Object3D;
      axis: "x" | "y" | "z";
      axisWorld: THREE.Vector3;
      pivotWorld: THREE.Vector3;
      dragPlane: THREE.Plane;
      startRadial: THREE.Vector3;
      useScreenFallback: boolean;
      startClientX: number;
      startWorldPos: THREE.Vector3;
      startWorldQuat: THREE.Quaternion;
      startLocalScale: THREE.Vector3;
      currentDeg: number;
    }
  | {
      kind: "resize_handle";
      targetNode: SceneNode;
      targetObject: THREE.Object3D;
      handleId: string;
      dir: [number, number, number];
      dragPlane: THREE.Plane;
      startHit: THREE.Vector3;
      baseDims: { width: number; height: number; depth: number };
      baseCenterWorld: THREE.Vector3;
      centerOffsetLocalAtStart: THREE.Vector3;
      pivotRatioFromMin: { x: number; y: number; z: number };
      startWorldPos: THREE.Vector3;
      startWorldQuat: THREE.Quaternion;
      startLocalScale: THREE.Vector3;
      nextDims: { width: number; height: number; depth: number };
      lastWorldPos: THREE.Vector3;
    };

interface HandleSpec {
  id: string;
  dir: [number, number, number];
  kind: "corner" | "face";
}

const RESIZE_HANDLES: HandleSpec[] = [
  { id: "+x+y+z", dir: [1, 1, 1], kind: "corner" },
  { id: "-x+y+z", dir: [-1, 1, 1], kind: "corner" },
  { id: "+x+y-z", dir: [1, 1, -1], kind: "corner" },
  { id: "-x+y-z", dir: [-1, 1, -1], kind: "corner" },
  { id: "+x-y+z", dir: [1, -1, 1], kind: "corner" },
  { id: "-x-y+z", dir: [-1, -1, 1], kind: "corner" },
  { id: "+x-y-z", dir: [1, -1, -1], kind: "corner" },
  { id: "-x-y-z", dir: [-1, -1, -1], kind: "corner" },
  { id: "+x", dir: [1, 0, 0], kind: "face" },
  { id: "-x", dir: [-1, 0, 0], kind: "face" },
  { id: "+y", dir: [0, 1, 0], kind: "face" },
  { id: "-y", dir: [0, -1, 0], kind: "face" },
  { id: "+z", dir: [0, 0, 1], kind: "face" },
  { id: "-z", dir: [0, 0, -1], kind: "face" },
];

function getClientRay(
  clientX: number,
  clientY: number,
  domElement: HTMLElement,
  camera: THREE.Camera
): THREE.Raycaster {
  const rect = domElement.getBoundingClientRect();
  const ndcX = rect.width > 0 ? ((clientX - rect.left) / rect.width) * 2 - 1 : 0;
  const ndcY = rect.height > 0 ? -(((clientY - rect.top) / rect.height) * 2 - 1) : 0;
  const rc = new THREE.Raycaster();
  rc.setFromCamera(new THREE.Vector2(ndcX, ndcY), camera);
  return rc;
}

function buildCameraFacingAxisPlane(
  origin: THREE.Vector3,
  axisDir: THREE.Vector3,
  camera: THREE.Camera
): THREE.Plane {
  const camDir = new THREE.Vector3();
  camera.getWorldDirection(camDir);
  const side = new THREE.Vector3().crossVectors(axisDir, camDir);
  if (side.lengthSq() < 1e-5) {
    side.crossVectors(axisDir, Math.abs(axisDir.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0));
  }
  side.normalize();
  const normal = new THREE.Vector3().crossVectors(side, axisDir).normalize();
  return new THREE.Plane().setFromNormalAndCoplanarPoint(normal, origin);
}

/**
 * Computes exact unscaled local bounds directly from live Three.js child geometries,
 * unaffected by stale backend `node.bounds` or world AABB bloat under rotation.
 */
function measureUnscaledLocalBounds(
  selectedObject: THREE.Object3D | null,
  fallbackNode: SceneNode | null
): UnscaledLocalBounds {
  const box = new THREE.Box3();
  const corner = new THREE.Vector3();

  if (selectedObject) {
    selectedObject.updateMatrixWorld(true);
    const invRootWorld = new THREE.Matrix4().copy(selectedObject.matrixWorld).invert();
    const relMat = new THREE.Matrix4();

    selectedObject.traverse((child) => {
      if (child.userData?.isEditorHelper) return;
      const geo = (child as THREE.Mesh | THREE.Points | THREE.LineSegments).geometry;
      if (!geo) return;
      if (!geo.boundingBox) geo.computeBoundingBox();
      const gb = geo.boundingBox;
      if (!gb || gb.isEmpty()) return;

      relMat.multiplyMatrices(invRootWorld, child.matrixWorld);
      for (const ix of [gb.min.x, gb.max.x]) {
        for (const iy of [gb.min.y, gb.max.y]) {
          for (const iz of [gb.min.z, gb.max.z]) {
            corner.set(ix, iy, iz).applyMatrix4(relMat);
            box.expandByPoint(corner);
          }
        }
      }
    });
  }

  if (box.isEmpty()) {
    // Clean initial fallback before async GLB finishes loading
    const cfg = (fallbackNode?.parametricConfig ?? {}) as Record<string, unknown>;
    const scl = fallbackNode?.transform?.scale ?? { x: 1, y: 1, z: 1 };
    let w = 1;
    let h = 1;
    let d = 1;
    if (fallbackNode?.bounds) {
      w = Math.max(0.05, Math.abs(fallbackNode.bounds.max.x - fallbackNode.bounds.min.x) / Math.max(0.05, Math.abs(scl.x)));
      h = Math.max(0.05, Math.abs(fallbackNode.bounds.max.y - fallbackNode.bounds.min.y) / Math.max(0.05, Math.abs(scl.y)));
      d = Math.max(0.05, Math.abs(fallbackNode.bounds.max.z - fallbackNode.bounds.min.z) / Math.max(0.05, Math.abs(scl.z)));
    } else if (typeof cfg.length === "number" || typeof cfg.width === "number") {
      w = Number(cfg.length ?? cfg.width ?? 1);
      h = Number(cfg.thickness ?? cfg.height ?? 1);
      d = Number(cfg.width ?? cfg.depth ?? cfg.thickness ?? 1);
    }
    box.min.set(-w * 0.5, -h * 0.5, -d * 0.5);
    box.max.set(w * 0.5, h * 0.5, d * 0.5);
  }

  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);
  size.set(Math.max(0.05, size.x), Math.max(0.05, size.y), Math.max(0.05, size.z));

  const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
  return {
    min: box.min.clone(),
    max: box.max.clone(),
    size,
    center,
    pivotRatioFromMin: {
      x: clamp01((0 - box.min.x) / size.x),
      y: clamp01((0 - box.min.y) / size.y),
      z: clamp01((0 - box.min.z) / size.z),
    },
  };
}

/** Write desired World position & quaternion back into selectedObject's parent-local transform. */
function writeWorldTransformToObject(
  obj: THREE.Object3D,
  worldPos: THREE.Vector3,
  worldQuat: THREE.Quaternion,
  localScale?: THREE.Vector3
): {
  translation: { x: number; y: number; z: number };
  rotation: { x: number; y: number; z: number; w: number };
  scale: { x: number; y: number; z: number };
} {
  if (obj.parent) {
    obj.parent.updateMatrixWorld(true);
    const localPos = obj.parent.worldToLocal(worldPos.clone());
    const parentWorldQuat = new THREE.Quaternion();
    obj.parent.getWorldQuaternion(parentWorldQuat);
    const localQuat = parentWorldQuat.invert().multiply(worldQuat).normalize();
    obj.position.copy(localPos);
    obj.quaternion.copy(localQuat);
  } else {
    obj.position.copy(worldPos);
    obj.quaternion.copy(worldQuat);
  }
  if (localScale) {
    obj.scale.copy(localScale);
  }
  obj.updateMatrixWorld(true);

  return {
    translation: {
      x: Number(obj.position.x.toFixed(4)),
      y: Number(obj.position.y.toFixed(4)),
      z: Number(obj.position.z.toFixed(4)),
    },
    rotation: {
      x: Number(obj.quaternion.x.toFixed(6)),
      y: Number(obj.quaternion.y.toFixed(6)),
      z: Number(obj.quaternion.z.toFixed(6)),
      w: Number(obj.quaternion.w.toFixed(6)),
    },
    scale: {
      x: Number(obj.scale.x.toFixed(5)),
      y: Number(obj.scale.y.toFixed(5)),
      z: Number(obj.scale.z.toFixed(5)),
    },
  };
}

export function DirectTransformHandles({
  nodes,
  selectedNode,
  selectedObject,
  nodeGroupMapRef,
  geometryRevision,
  unitSystem,
  scaleStatus,
  onSelectNode,
  onCommitTransform,
  onCommitResize,
  onScreenAnchorUpdate,
  onLiveDiagnosticsUpdate,
}: {
  nodes: SceneNode[];
  selectedNode: SceneNode | null;
  selectedObject: THREE.Object3D | null;
  nodeGroupMapRef: React.MutableRefObject<Map<string, THREE.Group>>;
  geometryRevision: number;
  unitSystem: LengthUnit;
  scaleStatus: ScaleStatus;
  onSelectNode: (nodeId: string | null, additive?: boolean) => void;
  onCommitTransform: (
    nodeId: string,
    translation: { x: number; y: number; z: number },
    rotation: { x: number; y: number; z: number; w: number },
    scale: { x: number; y: number; z: number }
  ) => void;
  onCommitResize: (
    node: SceneNode,
    nextDims: { width: number; height: number; depth: number },
    nextTranslation?: { x: number; y: number; z: number }
  ) => void;
  onScreenAnchorUpdate?: (anchor: ScreenAnchorInfo | null) => void;
  onLiveDiagnosticsUpdate?: (diag: LiveTransformDiagnostics | null) => void;
}) {
  const {
    activeTool,
    interactionMode,
    transformSpace,
    pendingPlacementAsset,
    snapEnabled,
    translationSnap,
    rotationSnapDeg,
    resizeAspectLock,
    dimensionLock,
    showDimensionsOverlay,
    showInteractionDiagnostics,
    setIsDraggingGizmo,
    triggerCameraCommand,
  } = useWorkspaceStore();

  const { camera, controls, gl, size } = useThree();
  const obbFrameRef = useRef<THREE.Group | null>(null);
  const axisGizmoRef = useRef<THREE.Group | null>(null);
  const gizmoRootRef = useRef<THREE.Group | null>(null);
  const knobRefs = useRef<Record<string, THREE.Object3D | null>>({});

  const [hoveredHandle, setHoveredHandle] = useState<string | null>(null);
  const [liveBadge, setLiveBadge] = useState<{
    text: string;
    pos: [number, number, number];
  } | null>(null);
  const [livePreviewDims, setLivePreviewDims] = useState<{
    width: number;
    height: number;
    depth: number;
  } | null>(null);
  const [snapGuides, setSnapGuides] = useState<AlignmentGuideSegment[]>([]);

  const dragRef = useRef<DragKind | null>(null);
  const activePointerIdRef = useRef<number | null>(null);
  const lastDiagEmitRef = useRef<number>(0);

  const setOrbitControlsEnabled = useCallback(
    (enabled: boolean) => {
      const orbit = controls as unknown as OrbitControlsImpl | null;
      if (orbit && "enabled" in orbit) {
        orbit.enabled = enabled;
      }
      setIsDraggingGizmo(!enabled);
    },
    [controls, setIsDraggingGizmo]
  );

  // Compute unscaled local bounds whenever selectedObject finishes loading or node geometry changes
  const unscaledLocal = useMemo(() => {
    void geometryRevision;
    void selectedNode?.representationId;
    void selectedNode?.parametricConfig;
    return measureUnscaledLocalBounds(selectedObject, selectedNode);
  }, [selectedObject, selectedNode, geometryRevision]);

  const currentWorldScale = useMemo(() => {
    if (selectedObject) {
      selectedObject.updateMatrixWorld(true);
      const tmpPos = new THREE.Vector3();
      const tmpQuat = new THREE.Quaternion();
      const tmpScale = new THREE.Vector3(1, 1, 1);
      selectedObject.matrixWorld.decompose(tmpPos, tmpQuat, tmpScale);
      return {
        x: Math.max(0.02, Math.abs(tmpScale.x)),
        y: Math.max(0.02, Math.abs(tmpScale.y)),
        z: Math.max(0.02, Math.abs(tmpScale.z)),
      };
    }
    const s = selectedNode?.transform?.scale ?? { x: 1, y: 1, z: 1 };
    return {
      x: Math.max(0.02, Math.abs(s.x)),
      y: Math.max(0.02, Math.abs(s.y)),
      z: Math.max(0.02, Math.abs(s.z)),
    };
  }, [selectedObject, selectedNode?.transform?.scale]);

  const restWorldDims = useMemo(
    () => ({
      width: Number((unscaledLocal.size.x * currentWorldScale.x).toFixed(4)),
      height: Number((unscaledLocal.size.y * currentWorldScale.y).toFixed(4)),
      depth: Number((unscaledLocal.size.z * currentWorldScale.z).toFixed(4)),
    }),
    [unscaledLocal.size, currentWorldScale]
  );

  const effectiveDims = livePreviewDims ?? restWorldDims;
  const halfW = Math.max(0.025, effectiveDims.width * 0.5);
  const halfH = Math.max(0.025, effectiveDims.height * 0.5);
  const halfD = Math.max(0.025, effectiveDims.depth * 0.5);

  const boxGeometryWire = useMemo(() => {
    const geom = new THREE.BoxGeometry(halfW * 2, halfH * 2, halfD * 2);
    const edges = new THREE.EdgesGeometry(geom);
    geom.dispose();
    return edges;
  }, [halfW, halfH, halfD]);

  useEffect(() => {
    return () => {
      boxGeometryWire.dispose();
    };
  }, [boxGeometryWire]);

  const getObjectWorldPose = useCallback(
    (obj: THREE.Object3D | null) => {
      const worldPos = new THREE.Vector3();
      const worldQuat = new THREE.Quaternion();
      const worldScale = new THREE.Vector3(1, 1, 1);
      if (obj) {
        obj.updateMatrixWorld(true);
        obj.matrixWorld.decompose(worldPos, worldQuat, worldScale);
      } else if (selectedNode?.transform) {
        const t = selectedNode.transform.translation;
        const r = selectedNode.transform.rotation;
        const s = selectedNode.transform.scale;
        worldPos.set(t.x, t.y, t.z);
        worldQuat.set(r.x, r.y, r.z, r.w).normalize();
        worldScale.set(s.x, s.y, s.z);
      }
      const offsetScaled = unscaledLocal.center
        .clone()
        .multiply(worldScale)
        .applyQuaternion(worldQuat);
      const worldCenter = worldPos.clone().add(offsetScaled);
      return { worldPos, worldQuat, worldScale, worldCenter };
    },
    [selectedNode, unscaledLocal.center]
  );

  const liveInteractionPropsRef = useRef({
    activeTool,
    dimensionLock,
    getObjectWorldPose,
    halfW,
    halfH,
    halfD,
    nodeGroupMapRef,
    nodes,
    onCommitResize,
    onCommitTransform,
    onSelectNode,
    pendingPlacementAsset,
    resizeAspectLock,
    restWorldDims,
    rotationSnapDeg,
    selectedNode,
    selectedObject,
    setOrbitControlsEnabled,
    snapEnabled,
    transformSpace,
    translationSnap,
    triggerCameraCommand,
    unitSystem,
    unscaledLocal,
  });
  liveInteractionPropsRef.current = {
    activeTool,
    dimensionLock,
    getObjectWorldPose,
    halfW,
    halfH,
    halfD,
    nodeGroupMapRef,
    nodes,
    onCommitResize,
    onCommitTransform,
    onSelectNode,
    pendingPlacementAsset,
    resizeAspectLock,
    restWorldDims,
    rotationSnapDeg,
    selectedNode,
    selectedObject,
    setOrbitControlsEnabled,
    snapEnabled,
    transformSpace,
    translationSnap,
    triggerCameraCommand,
    unitSystem,
    unscaledLocal,
  };

  // Direct pointer-capture manipulation handler (gizmo handles OR object floor drag)
  useEffect(() => {
    const dom = gl.domElement;
    if (!dom) return;

    const handlePointerDownCapture = (e: PointerEvent) => {
      if (e.button !== 0) return;
      const ctx = liveInteractionPropsRef.current;
      if (ctx.pendingPlacementAsset) return;
      if (
        ctx.activeTool !== "select" &&
        ctx.activeTool !== "move" &&
        ctx.activeTool !== "rotate" &&
        ctx.activeTool !== "scale" &&
        ctx.activeTool !== "push_pull"
      ) {
        return;
      }

      const raycaster = getClientRay(e.clientX, e.clientY, dom, camera);

      // 1. Check active gizmo handles FIRST so overlapping geometry never blocks handles
      if (
        ctx.selectedNode &&
        ctx.selectedObject &&
        !ctx.selectedNode.locked &&
        gizmoRootRef.current
      ) {
        gizmoRootRef.current.updateMatrixWorld(true);
        const gizmoHits = raycaster.intersectObjects(
          gizmoRootRef.current.children,
          true
        );
        const actionHit = gizmoHits.find((h) => Boolean(h.object.userData?.handleAction));

        if (actionHit) {
          e.stopPropagation();
          e.preventDefault();

          const action = actionHit.object.userData.handleAction as
            | { type: "axis"; axis: "x" | "y" | "z" }
            | { type: "rotate"; axis: "x" | "y" | "z" }
            | { type: "resize"; handleId: string; dir: [number, number, number] };

          const pose = ctx.getObjectWorldPose(ctx.selectedObject);

          if (action.type === "axis") {
            const axisLocalVec =
              action.axis === "x"
                ? new THREE.Vector3(1, 0, 0)
                : action.axis === "y"
                  ? new THREE.Vector3(0, 1, 0)
                  : new THREE.Vector3(0, 0, 1);
            const axisWorld =
              ctx.transformSpace === "local"
                ? axisLocalVec.clone().applyQuaternion(pose.worldQuat).normalize()
                : axisLocalVec;
            const dragPlane = buildCameraFacingAxisPlane(
              pose.worldCenter,
              axisWorld,
              camera
            );
            const startHit = new THREE.Vector3();
            if (!raycaster.ray.intersectPlane(dragPlane, startHit)) {
              startHit.copy(pose.worldCenter);
            }
            dragRef.current = {
              kind: "axis_move",
              targetNode: ctx.selectedNode,
              targetObject: ctx.selectedObject,
              axis: action.axis,
              axisWorld,
              startWorldPos: pose.worldPos.clone(),
              startWorldQuat: pose.worldQuat.clone(),
              startLocalScale: ctx.selectedObject.scale.clone(),
              dragPlane,
              startHit,
            };
          } else if (action.type === "rotate") {
            const axisLocalVec =
              action.axis === "x"
                ? new THREE.Vector3(1, 0, 0)
                : action.axis === "y"
                  ? new THREE.Vector3(0, 1, 0)
                  : new THREE.Vector3(0, 0, 1);
            const axisWorld =
              ctx.transformSpace === "local"
                ? axisLocalVec.clone().applyQuaternion(pose.worldQuat).normalize()
                : axisLocalVec;
            const pivotWorld = pose.worldCenter.clone();
            const dragPlane = new THREE.Plane().setFromNormalAndCoplanarPoint(
              axisWorld,
              pivotWorld
            );
            const hitPt = new THREE.Vector3();
            const parallelCheck = Math.abs(raycaster.ray.direction.dot(axisWorld));
            const useScreenFallback =
              parallelCheck < 0.1 || !raycaster.ray.intersectPlane(dragPlane, hitPt);
            const startRadial = hitPt.sub(pivotWorld);
            if (startRadial.lengthSq() < 1e-4) {
              startRadial.set(1, 0, 0);
            } else {
              startRadial.normalize();
            }
            dragRef.current = {
              kind: "rotate_ring",
              targetNode: ctx.selectedNode,
              targetObject: ctx.selectedObject,
              axis: action.axis,
              axisWorld,
              pivotWorld,
              dragPlane,
              startRadial,
              useScreenFallback,
              startClientX: e.clientX,
              startWorldPos: pose.worldPos.clone(),
              startWorldQuat: pose.worldQuat.clone(),
              startLocalScale: ctx.selectedObject.scale.clone(),
              currentDeg: 0,
            };
          } else if (action.type === "resize" && !ctx.dimensionLock) {
            const localDirVec = new THREE.Vector3(
              action.dir[0],
              action.dir[1],
              action.dir[2]
            ).normalize();
            const worldHandleDir = localDirVec
              .clone()
              .applyQuaternion(pose.worldQuat)
              .normalize();
            // Anchor drag strictly to the true geometry boundary corner/face point,
            // never an expanded pointer collider center.
            const startHandlePos = new THREE.Vector3(
              action.dir[0] * ctx.halfW,
              action.dir[1] * ctx.halfH,
              action.dir[2] * ctx.halfD
            )
              .applyQuaternion(pose.worldQuat)
              .add(pose.worldCenter);
            const dragPlane = buildCameraFacingAxisPlane(
              startHandlePos,
              worldHandleDir,
              camera
            );
            const startHit = new THREE.Vector3();
            if (!raycaster.ray.intersectPlane(dragPlane, startHit)) {
              startHit.copy(startHandlePos);
            }
            const centerOffsetLocalAtStart = ctx.unscaledLocal.center
              .clone()
              .multiply(pose.worldScale);

            dragRef.current = {
              kind: "resize_handle",
              targetNode: ctx.selectedNode,
              targetObject: ctx.selectedObject,
              handleId: action.handleId,
              dir: action.dir,
              dragPlane,
              startHit,
              baseDims: { ...ctx.restWorldDims },
              baseCenterWorld: pose.worldCenter.clone(),
              centerOffsetLocalAtStart,
              pivotRatioFromMin: ctx.unscaledLocal.pivotRatioFromMin,
              startWorldPos: pose.worldPos.clone(),
              startWorldQuat: pose.worldQuat.clone(),
              startLocalScale: ctx.selectedObject.scale.clone(),
              nextDims: { ...ctx.restWorldDims },
              lastWorldPos: pose.worldPos.clone(),
            };
          }

          if (dragRef.current) {
            activePointerIdRef.current = e.pointerId;
            ctx.setOrbitControlsEnabled(false);
            try {
              dom.setPointerCapture(e.pointerId);
            } catch {
              // synthetic pointer events in tests may lack pointerId
            }
          }
          return;
        }
      }

      // 2. Check scene node meshes for direct Select-or-Drag in Select/Move mode
      const selectableGroups: THREE.Object3D[] = [];
      for (const n of ctx.nodes) {
        if (!n.visible || (n.nodeType !== "mesh" && n.nodeType !== "group")) continue;
        const grp = ctx.nodeGroupMapRef.current.get(n.id);
        if (grp) selectableGroups.push(grp);
      }

      const hits = raycaster.intersectObjects(selectableGroups, true);
      const hitMesh = hits.find((h) => !h.object.userData?.isEditorHelper);
      if (hitMesh) {
        let cur: THREE.Object3D | null = hitMesh.object;
        let hitNodeId: string | null = null;
        while (cur) {
          if (typeof cur.userData?.starkNodeId === "string") {
            hitNodeId = cur.userData.starkNodeId;
            break;
          }
          cur = cur.parent;
        }
        if (hitNodeId) {
          const hitNode = ctx.nodes.find((n) => n.id === hitNodeId) ?? null;
          if (hitNode) {
            const additive = e.shiftKey || e.metaKey || e.ctrlKey;
            if (ctx.selectedNode?.id !== hitNode.id || additive) {
              ctx.onSelectNode(hitNode.id, additive);
            }

            if (
              !additive &&
              !hitNode.locked &&
              (ctx.activeTool === "select" || ctx.activeTool === "move")
            ) {
              const targetGrp = ctx.nodeGroupMapRef.current.get(hitNode.id) ?? null;
              if (targetGrp) {
                e.stopPropagation();
                targetGrp.updateMatrixWorld(true);
                const startWorldPos = new THREE.Vector3();
                const startWorldQuat = new THREE.Quaternion();
                const tmpScale = new THREE.Vector3();
                targetGrp.matrixWorld.decompose(startWorldPos, startWorldQuat, tmpScale);

                const hitPt = hitMesh.point.clone();
                const dragPlane = new THREE.Plane(
                  new THREE.Vector3(0, 1, 0),
                  -hitPt.y
                );
                const planeHit = new THREE.Vector3();
                if (!raycaster.ray.intersectPlane(dragPlane, planeHit)) {
                  planeHit.copy(hitPt);
                }

                dragRef.current = {
                  kind: "ground_body",
                  targetNode: hitNode,
                  targetObject: targetGrp,
                  startWorldPos,
                  startWorldQuat,
                  startLocalScale: targetGrp.scale.clone(),
                  dragPlane,
                  startHit: planeHit,
                };
                activePointerIdRef.current = e.pointerId;
                ctx.setOrbitControlsEnabled(false);
                try {
                  dom.setPointerCapture(e.pointerId);
                } catch {
                  // ignore synthetic pointer events
                }
              }
            }
          }
        }
      }
    };

    const releaseCapture = () => {
      if (activePointerIdRef.current !== null) {
        try {
          if (dom.hasPointerCapture?.(activePointerIdRef.current)) {
            dom.releasePointerCapture(activePointerIdRef.current);
          }
        } catch {
          // ignore
        }
        activePointerIdRef.current = null;
      }
    };

    const cancelActiveDrag = () => {
      const drag = dragRef.current;
      if (!drag) return;
      dragRef.current = null;
      releaseCapture();
      writeWorldTransformToObject(
        drag.targetObject,
        drag.startWorldPos,
        drag.startWorldQuat,
        drag.startLocalScale
      );
      liveInteractionPropsRef.current.setOrbitControlsEnabled(true);
      setLiveBadge(null);
      setSnapGuides([]);
      setLivePreviewDims(null);
    };

    const handlePointerMove = (e: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      const ctx = liveInteractionPropsRef.current;

      const raycaster = getClientRay(e.clientX, e.clientY, dom, camera);
      const hitPt = new THREE.Vector3();

      if (drag.kind === "ground_body") {
        if (!raycaster.ray.intersectPlane(drag.dragPlane, hitPt)) return;
        const deltaXZ = hitPt.clone().sub(drag.startHit);
        let nx = drag.startWorldPos.x + deltaXZ.x;
        let nz = drag.startWorldPos.z + deltaXZ.z;
        const ny = drag.startWorldPos.y;

        const snapActive = ctx.snapEnabled && !e.altKey;
        if (e.altKey) {
          setSnapGuides([]);
        } else {
          const snapRes = computeAlignmentSnapXZ(
            nx,
            nz,
            ny,
            ctx.nodes,
            drag.targetNode.id,
            0.16,
            { width: ctx.halfW * 2, depth: ctx.halfD * 2 }
          );
          if (snapActive && !snapRes.snappedTargetX) {
            nx = snapLinearValue(nx, ctx.translationSnap, true);
          } else {
            nx = snapRes.x;
          }
          if (snapActive && !snapRes.snappedTargetZ) {
            nz = snapLinearValue(nz, ctx.translationSnap, true);
          } else {
            nz = snapRes.z;
          }
          setSnapGuides(snapRes.guides);
        }

        const nextWorldPos = new THREE.Vector3(nx, ny, nz);
        writeWorldTransformToObject(drag.targetObject, nextWorldPos, drag.startWorldQuat);
        const unitShort = formatUnitShort(ctx.unitSystem);
        setLiveBadge({
          pos: [nx, ny + ctx.halfH + 0.35, nz],
          text: `X ${nx.toFixed(2)}${unitShort}  Z ${nz.toFixed(2)}${unitShort}${
            e.altKey ? "  (No Snap)" : ""
          }`,
        });
      } else if (drag.kind === "axis_move") {
        if (!raycaster.ray.intersectPlane(drag.dragPlane, hitPt)) return;
        const deltaVec = hitPt.sub(drag.startHit);
        let signedDist = deltaVec.dot(drag.axisWorld);
        if (ctx.snapEnabled && !e.altKey) {
          signedDist = snapLinearValue(signedDist, ctx.translationSnap, true);
        }
        const nextWorldPos = drag.startWorldPos
          .clone()
          .addScaledVector(drag.axisWorld, signedDist);
        writeWorldTransformToObject(drag.targetObject, nextWorldPos, drag.startWorldQuat);

        const unitShort = formatUnitShort(ctx.unitSystem);
        setLiveBadge({
          pos: [nextWorldPos.x, nextWorldPos.y + ctx.halfH + 0.35, nextWorldPos.z],
          text: `${drag.axis.toUpperCase()} ${signedDist >= 0 ? "+" : ""}${signedDist.toFixed(2)}${unitShort}`,
        });
      } else if (drag.kind === "rotate_ring") {
        let deltaRad = 0;
        if (
          !drag.useScreenFallback &&
          raycaster.ray.intersectPlane(drag.dragPlane, hitPt)
        ) {
          const curRadial = hitPt.sub(drag.pivotWorld);
          if (curRadial.lengthSq() > 1e-4) {
            curRadial.normalize();
            const cross = new THREE.Vector3().crossVectors(drag.startRadial, curRadial);
            const sinA = cross.dot(drag.axisWorld);
            const cosA = drag.startRadial.dot(curRadial);
            deltaRad = Math.atan2(sinA, cosA);
          }
        } else {
          deltaRad = ((e.clientX - drag.startClientX) / 160) * Math.PI;
        }

        const rawDeg = THREE.MathUtils.radToDeg(deltaRad);
        const finalDeg =
          ctx.snapEnabled && !e.altKey
            ? snapRotationDegrees(rawDeg, ctx.rotationSnapDeg, true)
            : rawDeg;
        drag.currentDeg = finalDeg;

        const qDelta = new THREE.Quaternion().setFromAxisAngle(
          drag.axisWorld,
          THREE.MathUtils.degToRad(finalDeg)
        );
        const nextWorldQuat = qDelta.clone().multiply(drag.startWorldQuat).normalize();
        const rotatedWorldPos = drag.pivotWorld
          .clone()
          .add(drag.startWorldPos.clone().sub(drag.pivotWorld).applyQuaternion(qDelta));
        writeWorldTransformToObject(drag.targetObject, rotatedWorldPos, nextWorldQuat);

        setLiveBadge({
          pos: [
            drag.pivotWorld.x,
            drag.pivotWorld.y + ctx.halfH + 0.55,
            drag.pivotWorld.z,
          ],
          text: `${drag.axis.toUpperCase()} ${finalDeg.toFixed(0)}°`,
        });
      } else if (drag.kind === "resize_handle") {
        if (!raycaster.ray.intersectPlane(drag.dragPlane, hitPt)) return;
        const deltaWorld = hitPt.sub(drag.startHit);
        const invQuat = drag.startWorldQuat.clone().invert();
        const deltaLocal = deltaWorld.clone().applyQuaternion(invQuat);

        const res = computeCornerResizeResult({
          baseDims: drag.baseDims,
          baseCenter: {
            x: drag.baseCenterWorld.x,
            y: drag.baseCenterWorld.y,
            z: drag.baseCenterWorld.z,
          },
          rotationQuat: {
            x: drag.startWorldQuat.x,
            y: drag.startWorldQuat.y,
            z: drag.startWorldQuat.z,
            w: drag.startWorldQuat.w,
          },
          handleDir: drag.dir,
          deltaLocal: { x: deltaLocal.x, y: deltaLocal.y, z: deltaLocal.z },
          aspectLock: ctx.resizeAspectLock || e.shiftKey,
          snapEnabled: ctx.snapEnabled && !e.altKey,
          snapStep: ctx.translationSnap,
          // drag.baseCenterWorld is always the geometric bounding-box center (0.5 across extents);
          // nextWorldPos = nextWorldCenter - scaledCenterOffsetWorld preserves arbitrary node pivots.
          pivotRatioFromMin: { x: 0.5, y: 0.5, z: 0.5 },
        });

        drag.nextDims = res.nextDims;
        setLivePreviewDims(res.nextDims);

        const previewLocalScale = new THREE.Vector3(
          Math.max(0.02, drag.startLocalScale.x * res.scaleMultiplier.x),
          Math.max(0.02, drag.startLocalScale.y * res.scaleMultiplier.y),
          Math.max(0.02, drag.startLocalScale.z * res.scaleMultiplier.z)
        );
        const scaledCenterOffsetWorld = drag.centerOffsetLocalAtStart
          .clone()
          .multiply(
            new THREE.Vector3(
              res.scaleMultiplier.x,
              res.scaleMultiplier.y,
              res.scaleMultiplier.z
            )
          )
          .applyQuaternion(drag.startWorldQuat);

        const nextWorldCenter = new THREE.Vector3(
          res.nextCenter.x,
          res.nextCenter.y,
          res.nextCenter.z
        );
        const nextWorldPos = nextWorldCenter.clone().sub(scaledCenterOffsetWorld);
        drag.lastWorldPos.copy(nextWorldPos);

        writeWorldTransformToObject(
          drag.targetObject,
          nextWorldPos,
          drag.startWorldQuat,
          previewLocalScale
        );

        const unitShort = formatUnitShort(ctx.unitSystem);
        setLiveBadge({
          pos: [
            nextWorldCenter.x,
            nextWorldCenter.y + res.nextDims.height * 0.5 + 0.3,
            nextWorldCenter.z,
          ],
          text: `${res.nextDims.width.toFixed(2)} × ${res.nextDims.height.toFixed(2)} × ${res.nextDims.depth.toFixed(2)} ${unitShort}`,
        });
      }
    };

    const handlePointerUp = () => {
      const drag = dragRef.current;
      if (!drag) return;
      dragRef.current = null;
      releaseCapture();
      const ctx = liveInteractionPropsRef.current;
      ctx.setOrbitControlsEnabled(true);
      setLiveBadge(null);
      setSnapGuides([]);
      setLivePreviewDims(null);

      const { targetObject, targetNode } = drag;

      if (drag.kind === "resize_handle") {
        const changedDims =
          Math.abs(drag.nextDims.width - drag.baseDims.width) > 0.004 ||
          Math.abs(drag.nextDims.height - drag.baseDims.height) > 0.004 ||
          Math.abs(drag.nextDims.depth - drag.baseDims.depth) > 0.004;
        if (changedDims) {
          ctx.onCommitResize(targetNode, drag.nextDims, {
            x: Number(targetObject.position.x.toFixed(4)),
            y: Number(targetObject.position.y.toFixed(4)),
            z: Number(targetObject.position.z.toFixed(4)),
          });
        } else {
          writeWorldTransformToObject(
            targetObject,
            drag.startWorldPos,
            drag.startWorldQuat,
            drag.startLocalScale
          );
        }
        return;
      }

      const movedPos =
        drag.kind === "ground_body" || drag.kind === "axis_move"
          ? (() => {
              const cur = new THREE.Vector3();
              targetObject.updateMatrixWorld(true);
              targetObject.getWorldPosition(cur);
              return cur.distanceTo(drag.startWorldPos) > 0.003;
            })()
          : false;
      const movedRot =
        drag.kind === "rotate_ring" && Math.abs(drag.currentDeg) > 0.1;

      if (!movedPos && !movedRot) return;

      const p = targetObject.position;
      const q = targetObject.quaternion;
      const s = targetObject.scale;
      ctx.onCommitTransform(
        targetNode.id,
        {
          x: Number(p.x.toFixed(4)),
          y: Number(p.y.toFixed(4)),
          z: Number(p.z.toFixed(4)),
        },
        {
          x: Number(q.x.toFixed(6)),
          y: Number(q.y.toFixed(6)),
          z: Number(q.z.toFixed(6)),
          w: Number(q.w.toFixed(6)),
        },
        {
          x: Number(s.x.toFixed(5)),
          y: Number(s.y.toFixed(5)),
          z: Number(s.z.toFixed(5)),
        }
      );
    };

    const handlePointerCancel = () => {
      cancelActiveDrag();
    };

    const handleWindowBlur = () => {
      cancelActiveDrag();
    };

    const handleVisibilityChange = () => {
      if (document.hidden) {
        cancelActiveDrag();
      }
    };

    const handleKeyDownCapture = (e: KeyboardEvent) => {
      if (e.key === "Escape" && dragRef.current) {
        e.preventDefault();
        e.stopPropagation();
        cancelActiveDrag();
      }
    };

    const handleDoubleClick = (e: MouseEvent) => {
      const ctx = liveInteractionPropsRef.current;
      if (ctx.pendingPlacementAsset) return;
      if (!useWorkspaceStore.getState().doubleClickFocusEnabled) return;
      const raycaster = getClientRay(e.clientX, e.clientY, dom, camera);
      const selectableGroups: THREE.Object3D[] = [];
      for (const n of ctx.nodes) {
        if (!n.visible || (n.nodeType !== "mesh" && n.nodeType !== "group")) continue;
        const grp = ctx.nodeGroupMapRef.current.get(n.id);
        if (grp) selectableGroups.push(grp);
      }
      const hits = raycaster.intersectObjects(selectableGroups, true);
      const hit = hits.find((h) => !h.object.userData?.isEditorHelper);
      if (hit) {
        let cur: THREE.Object3D | null = hit.object;
        while (cur) {
          const nid = cur.userData?.starkNodeId;
          if (typeof nid === "string") {
            ctx.onSelectNode(nid, false);
            ctx.triggerCameraCommand("focus");
            return;
          }
          cur = cur.parent;
        }
      }
    };

    dom.addEventListener("pointerdown", handlePointerDownCapture, { capture: true });
    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    window.addEventListener("pointercancel", handlePointerCancel);
    window.addEventListener("blur", handleWindowBlur);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("keydown", handleKeyDownCapture, { capture: true });
    dom.addEventListener("dblclick", handleDoubleClick);

    return () => {
      cancelActiveDrag();
      dom.removeEventListener("pointerdown", handlePointerDownCapture, { capture: true });
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      window.removeEventListener("pointercancel", handlePointerCancel);
      window.removeEventListener("blur", handleWindowBlur);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("keydown", handleKeyDownCapture, { capture: true });
      dom.removeEventListener("dblclick", handleDoubleClick);
    };
  }, [camera, gl.domElement]);

  // Synchronize gizmo transforms, proportional knob scale, screen anchor & dev diagnostics in 60fps useFrame
  useFrame(({ clock }) => {
    if (!selectedNode || !selectedObject) {
      if (typeof window !== "undefined") {
        (window as unknown as Record<string, unknown>).__STARK_INTERACTION_DEBUG__ = null;
      }
      onScreenAnchorUpdate?.(null);
      if (onLiveDiagnosticsUpdate && lastDiagEmitRef.current !== -1) {
        lastDiagEmitRef.current = -1;
        onLiveDiagnosticsUpdate(null);
      }
      return;
    }

    const pose = getObjectWorldPose(selectedObject);

    if (obbFrameRef.current) {
      obbFrameRef.current.position.copy(pose.worldCenter);
      obbFrameRef.current.quaternion.copy(pose.worldQuat);
    }

    if (axisGizmoRef.current) {
      axisGizmoRef.current.position.copy(pose.worldCenter);
      if (transformSpace === "local") {
        axisGizmoRef.current.quaternion.copy(pose.worldQuat);
      } else {
        axisGizmoRef.current.quaternion.identity();
      }
    }

    const camDist = camera.position.distanceTo(pose.worldCenter);
    const visScale = computeHandleVisualScale(camDist);
    for (const k of Object.values(knobRefs.current)) {
      if (k) {
        k.scale.setScalar(visScale);
      }
    }

    if (onScreenAnchorUpdate) {
      const topCenter = new THREE.Vector3(0, halfH + 0.16, 0)
        .applyQuaternion(pose.worldQuat)
        .add(pose.worldCenter);
      const projected = topCenter.project(camera);
      const inFront = projected.z >= -1 && projected.z <= 1;
      onScreenAnchorUpdate({
        x: (projected.x * 0.5 + 0.5) * size.width,
        y: (-projected.y * 0.5 + 0.5) * size.height,
        visible: inFront,
      });
    }

    if (typeof window !== "undefined") {
      const rect = gl.domElement.getBoundingClientRect();
      const projectClient = (worldPt: THREE.Vector3) => {
        const p = worldPt.clone().project(camera);
        return {
          x: Number((rect.left + (p.x * 0.5 + 0.5) * rect.width).toFixed(1)),
          y: Number((rect.top + (-p.y * 0.5 + 0.5) * rect.height).toFixed(1)),
        };
      };
      const handleCoords: Record<string, { x: number; y: number }> = {};
      for (const [hid, kObj] of Object.entries(knobRefs.current)) {
        if (kObj) {
          const wp = new THREE.Vector3();
          kObj.getWorldPosition(wp);
          handleCoords[hid] = projectClient(wp);
        }
      }
      (window as unknown as Record<string, unknown>).__STARK_INTERACTION_DEBUG__ = {
        nodeId: selectedNode.id,
        nodeName: selectedNode.name,
        dragMode: dragRef.current?.kind ?? "idle",
        worldCenter: {
          x: Number(pose.worldCenter.x.toFixed(4)),
          y: Number(pose.worldCenter.y.toFixed(4)),
          z: Number(pose.worldCenter.z.toFixed(4)),
        },
        centerClient: projectClient(pose.worldCenter),
        handles: handleCoords,
      };
    }

    if (showInteractionDiagnostics && onLiveDiagnosticsUpdate) {
      const now = clock.elapsedTime;
      if (now - lastDiagEmitRef.current > 0.12) {
        lastDiagEmitRef.current = now;
        onLiveDiagnosticsUpdate({
          nodeId: selectedNode.id,
          nodeName: selectedNode.name,
          activeTool,
          transformSpace,
          dragMode: dragRef.current?.kind ?? "idle",
          parentId: selectedNode.parentId ?? null,
          worldDims: {
            w: Number(effectiveDims.width.toFixed(3)),
            h: Number(effectiveDims.height.toFixed(3)),
            d: Number(effectiveDims.depth.toFixed(3)),
          },
          worldCenter: {
            x: Number(pose.worldCenter.x.toFixed(3)),
            y: Number(pose.worldCenter.y.toFixed(3)),
            z: Number(pose.worldCenter.z.toFixed(3)),
          },
          localScale: {
            x: Number(selectedObject.scale.x.toFixed(3)),
            y: Number(selectedObject.scale.y.toFixed(3)),
            z: Number(selectedObject.scale.z.toFixed(3)),
          },
          parametricMode: Boolean(
            selectedNode.assetDefinitionId && selectedNode.parametricConfig
          ),
        });
      }
    } else if (lastDiagEmitRef.current !== -1 && onLiveDiagnosticsUpdate) {
      lastDiagEmitRef.current = -1;
      onLiveDiagnosticsUpdate(null);
    }
  });

  if (!selectedNode) return null;

  const canManipulate =
    !selectedNode.locked &&
    (selectedNode.nodeType === "mesh" || selectedNode.nodeType === "group");
  const showMoveArrows =
    canManipulate && (activeTool === "select" || activeTool === "move");
  const showResizeKnobs =
    canManipulate &&
    !dimensionLock &&
    selectedNode.nodeType === "mesh" &&
    (activeTool === "select" || activeTool === "scale" || activeTool === "push_pull");
  const showRotateControls =
    canManipulate && (activeTool === "select" || activeTool === "rotate");

  const arrowExtX = halfW + 0.58;
  const arrowExtY = halfH + 0.58;
  const arrowExtZ = halfD + 0.58;
  const rotateKnobY = halfH + (showMoveArrows ? 0.92 : 0.48);
  const rotRadiusXZ = Math.max(0.65, Math.max(halfW, halfD) + 0.28);
  const visibleResizeHandles =
    activeTool === "push_pull"
      ? RESIZE_HANDLES.filter((h) => h.kind === "face")
      : activeTool === "scale"
        ? RESIZE_HANDLES
        : RESIZE_HANDLES.filter((h) => h.kind === "corner");

  const unitShort = formatUnitShort(unitSystem);
  const isCalibratedMetric =
    scaleStatus !== "arbitrary" ||
    Boolean(
      selectedNode.assetDefinitionId ||
        selectedNode.geometryType === "parametric" ||
        selectedNode.metadata?.librarySlug ||
        selectedNode.metadata?.parametricComponent
    );

  return (
    <group ref={gizmoRootRef} userData={{ isEditorHelper: true }}>
      {/* Oriented Bounding Frame & Resize Handles aligned strictly with object OBB */}
      <group ref={obbFrameRef} userData={{ isEditorHelper: true }}>
        {boxGeometryWire && (
          <lineSegments geometry={boxGeometryWire} userData={{ isEditorHelper: true }}>
            <lineBasicMaterial
              color={selectedNode.locked ? "#f59e0b" : "#38bdf8"}
              transparent
              opacity={0.88}
            />
          </lineSegments>
        )}

        {/* Ground footprint highlight */}
        <Line
          points={[
            [-halfW, -halfH + 0.004, -halfD],
            [halfW, -halfH + 0.004, -halfD],
            [halfW, -halfH + 0.004, halfD],
            [-halfW, -halfH + 0.004, halfD],
            [-halfW, -halfH + 0.004, -halfD],
          ]}
          color="#38bdf8"
          lineWidth={1.5}
          userData={{ isEditorHelper: true }}
        />

        {/* Corner & Edge Resize Handles: visible cubes locked strictly to true geometry corners/faces with separate invisible hit colliders */}
        {showResizeKnobs &&
          visibleResizeHandles.map((h) => {
            const key = `resize_${h.id}`;
            const isHot = hoveredHandle === key;
            const sizeHandle = h.kind === "corner" ? 0.11 : 0.088;
            const placement = computeResizeHandlePlacement(effectiveDims, h.dir);
            return (
              <group
                key={h.id}
                ref={(el) => {
                  knobRefs.current[key] = el;
                }}
                position={placement.visualPosition}
                userData={{ isEditorHelper: true }}
              >
                <mesh userData={{ isEditorHelper: true }}>
                  <boxGeometry args={[sizeHandle, sizeHandle, sizeHandle]} />
                  <meshBasicMaterial
                    color={
                      isHot
                        ? "#fbbf24"
                        : h.kind === "corner"
                          ? "#f8fafc"
                          : "#38bdf8"
                    }
                  />
                </mesh>
                <mesh
                  position={placement.colliderLocalOffset}
                  userData={{
                    isEditorHelper: true,
                    handleAction: {
                      type: "resize",
                      handleId: h.id,
                      dir: h.dir,
                    },
                  }}
                  onPointerOver={() => setHoveredHandle(key)}
                  onPointerOut={() => setHoveredHandle(null)}
                >
                  <boxGeometry args={placement.colliderSize} />
                  <meshBasicMaterial
                    transparent
                    opacity={0}
                    depthWrite={false}
                    colorWrite={false}
                  />
                </mesh>
              </group>
            );
          })}

        {showDimensionsOverlay && !liveBadge && (
          <Html position={[0, -halfH - 0.18, halfD + 0.12]} center zIndexRange={[10, 0]}>
            <div className="pointer-events-none whitespace-nowrap rounded-full border border-stark-borderStrong bg-stark-surface/95 px-2.5 py-0.5 font-mono text-[10px] text-stark-text shadow-lg backdrop-blur-sm">
              {effectiveDims.width.toFixed(2)} × {effectiveDims.height.toFixed(2)} ×{" "}
              {effectiveDims.depth.toFixed(2)}{" "}
              {isCalibratedMetric ? unitShort : "u"}
            </div>
          </Html>
        )}
      </group>

      {/* World or Local Coordinate-Space Move & Rotate Gizmos */}
      <group ref={axisGizmoRef} userData={{ isEditorHelper: true }}>
        {showMoveArrows && (
          <group userData={{ isEditorHelper: true }}>
            {(
              [
                { axis: "x" as const, color: "#ef4444", len: arrowExtX, dir: [1, 0, 0] },
                { axis: "y" as const, color: "#10b981", len: arrowExtY, dir: [0, 1, 0] },
                { axis: "z" as const, color: "#3b82f6", len: arrowExtZ, dir: [0, 0, 1] },
              ] as const
            ).map(({ axis, color, len, dir }) => {
              const isHot = hoveredHandle === `axis_${axis}`;
              const rot: [number, number, number] =
                axis === "x"
                  ? [0, 0, -Math.PI / 2]
                  : axis === "z"
                    ? [Math.PI / 2, 0, 0]
                    : [0, 0, 0];
              const startOffset =
                axis === "x"
                  ? Math.min(halfW * 0.4, 0.25)
                  : axis === "y"
                    ? Math.min(halfH * 0.4, 0.25)
                    : Math.min(halfD * 0.4, 0.25);
              return (
                <group key={axis} userData={{ isEditorHelper: true }}>
                  <Line
                    points={[
                      [dir[0] * startOffset, dir[1] * startOffset, dir[2] * startOffset],
                      [dir[0] * len, dir[1] * len, dir[2] * len],
                    ]}
                    color={isHot ? "#fde047" : color}
                    lineWidth={isHot ? 3 : 2}
                    userData={{ isEditorHelper: true }}
                  />
                  <mesh
                    ref={(el) => {
                      knobRefs.current[`axis_${axis}`] = el;
                    }}
                    position={[dir[0] * (len + 0.08), dir[1] * (len + 0.08), dir[2] * (len + 0.08)]}
                    rotation={rot}
                    userData={{
                      isEditorHelper: true,
                      handleAction: { type: "axis", axis },
                    }}
                    onPointerOver={() => setHoveredHandle(`axis_${axis}`)}
                    onPointerOut={() => setHoveredHandle(null)}
                  >
                    <coneGeometry args={[isHot ? 0.1 : 0.085, 0.24, 14]} />
                    <meshBasicMaterial color={isHot ? "#fde047" : color} />
                  </mesh>
                  <Html
                    zIndexRange={[10, 0]}
                    position={[
                      dir[0] * (len + 0.28),
                      dir[1] * (len + 0.28),
                      dir[2] * (len + 0.28),
                    ]}
                    center
                  >
                    <span
                      className="pointer-events-none select-none rounded px-1 py-0.5 font-mono text-[9px] font-bold text-white shadow"
                      style={{ backgroundColor: color }}
                    >
                      {axis.toUpperCase()}
                    </span>
                  </Html>
                </group>
              );
            })}
          </group>
        )}

        {showRotateControls && (
          <group userData={{ isEditorHelper: true }}>
            <Line
              points={[
                [0, halfH, 0],
                [0, rotateKnobY, 0],
              ]}
              color="#f59e0b"
              lineWidth={1.5}
              userData={{ isEditorHelper: true }}
            />
            <mesh
              ref={(el) => {
                knobRefs.current["rot_y_knob"] = el;
              }}
              position={[0, rotateKnobY, 0]}
              rotation={[Math.PI / 2, 0, 0]}
              userData={{
                isEditorHelper: true,
                handleAction: { type: "rotate", axis: "y" },
              }}
              onPointerOver={() => setHoveredHandle("rot_y_knob")}
              onPointerOut={() => setHoveredHandle(null)}
            >
              <torusGeometry args={[0.14, 0.036, 12, 28]} />
              <meshBasicMaterial
                color={hoveredHandle === "rot_y_knob" ? "#fde047" : "#f59e0b"}
              />
            </mesh>
            <mesh
              position={[0, -Math.max(0.14, halfH * 0.6), 0]}
              rotation={[Math.PI / 2, 0, 0]}
              userData={{
                isEditorHelper: true,
                handleAction: { type: "rotate", axis: "y" },
              }}
              onPointerOver={() => setHoveredHandle("rot_y_ring")}
              onPointerOut={() => setHoveredHandle(null)}
            >
              <torusGeometry args={[rotRadiusXZ, 0.03, 10, 56]} />
              <meshBasicMaterial
                color={hoveredHandle === "rot_y_ring" ? "#fde047" : "#f59e0b"}
                transparent
                opacity={activeTool === "rotate" ? 0.92 : 0.48}
              />
            </mesh>

            {(activeTool === "rotate" || interactionMode === "advanced") && (
              <>
                <mesh
                  rotation={[0, Math.PI / 2, 0]}
                  userData={{
                    isEditorHelper: true,
                    handleAction: { type: "rotate", axis: "x" },
                  }}
                  onPointerOver={() => setHoveredHandle("rot_x_ring")}
                  onPointerOut={() => setHoveredHandle(null)}
                >
                  <torusGeometry
                    args={[Math.max(0.6, Math.max(halfH, halfD) + 0.25), 0.025, 8, 48]}
                  />
                  <meshBasicMaterial
                    color={hoveredHandle === "rot_x_ring" ? "#fde047" : "#ef4444"}
                    transparent
                    opacity={0.62}
                  />
                </mesh>
                <mesh
                  userData={{
                    isEditorHelper: true,
                    handleAction: { type: "rotate", axis: "z" },
                  }}
                  onPointerOver={() => setHoveredHandle("rot_z_ring")}
                  onPointerOut={() => setHoveredHandle(null)}
                >
                  <torusGeometry
                    args={[Math.max(0.6, Math.max(halfW, halfH) + 0.25), 0.025, 8, 48]}
                  />
                  <meshBasicMaterial
                    color={hoveredHandle === "rot_z_ring" ? "#fde047" : "#3b82f6"}
                    transparent
                    opacity={0.62}
                  />
                </mesh>
              </>
            )}
          </group>
        )}
      </group>

      {liveBadge && (
        <Html position={liveBadge.pos} center zIndexRange={[10, 0]}>
          <div className="pointer-events-none whitespace-nowrap rounded-full border border-stark-warn bg-stark-surface/95 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-stark-warn shadow-xl">
            {liveBadge.text}
          </div>
        </Html>
      )}

      {snapGuides.map((g, idx) => (
        <group key={`${g.axis}_${idx}`}>
          <Line
            points={[g.from, g.to]}
            color={
              g.kind === "equal"
                ? "#f59e0b"
                : g.kind === "edge"
                  ? "#38bdf8"
                  : "#34d399"
            }
            lineWidth={1.75}
            dashed
            dashSize={0.18}
            gapSize={0.1}
            userData={{ isEditorHelper: true }}
          />
          {g.label && (
            <Html
              position={[
                (g.from[0] + g.to[0]) * 0.5,
                Math.max(g.from[1], g.to[1]) + 0.14,
                (g.from[2] + g.to[2]) * 0.5,
              ]}
              center
              zIndexRange={[10, 0]}
            >
              <span className="pointer-events-none whitespace-nowrap rounded border border-amber-400/70 bg-slate-950/90 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-amber-300 shadow">
                {g.label}
              </span>
            </Html>
          )}
        </group>
      ))}
    </group>
  );
}
