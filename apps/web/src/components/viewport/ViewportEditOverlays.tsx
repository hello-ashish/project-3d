"use client";

import { useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Html, Line, TransformControls } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import type { LengthUnit, ScaleStatus } from "@stark/shared-types";
import * as THREE from "three";

import { formatUnitShort } from "@/components/projects/project-meta";
import type { PresenceParticipantItem, ProjectCommentItem } from "@/lib/api";
import {
  useWorkspaceStore,
  type ClipPlaneState,
} from "@/stores/workspace-store";
import type { RegisteredPointCloud } from "./viewport-registry";

export interface ViewportPickApi {
  pickRayPoint: (
    clientX: number,
    clientY: number
  ) => {
    nodeId: string;
    index: number;
    localPoint: [number, number, number];
    worldPoint: [number, number, number];
  } | null;
  pickRegionSphere: (
    clientX: number,
    clientY: number,
    radius: number
  ) => { nodeId: string; indices: number[] } | null;
  pickScreenRect: (
    x1: number,
    y1: number,
    x2: number,
    y2: number,
    preferredNodeId: string | null
  ) => { nodeId: string; indices: number[] } | null;
  pickScreenLasso: (
    pointsClient: ReadonlyArray<readonly [number, number]>,
    preferredNodeId: string | null
  ) => { nodeId: string; indices: number[] } | null;
  pickSceneMeshHit: (
    clientX: number,
    clientY: number
  ) => { nodeId: string; slotName?: string } | null;
}

export function ViewportOctreePickerBridge({
  apiRef,
  registryRef,
}: {
  apiRef: React.MutableRefObject<ViewportPickApi | null>;
  registryRef: React.MutableRefObject<Map<string, RegisteredPointCloud>>;
}) {
  const { camera, gl, scene } = useThree();

  useImperativeHandle(
    apiRef,
    () => ({
      pickRayPoint(clientX, clientY) {
        const rect = gl.domElement.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return null;
        const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
        const ndcY = -(((clientY - rect.top) / rect.height) * 2 - 1);

        const raycaster = new THREE.Raycaster();
        raycaster.setFromCamera(new THREE.Vector2(ndcX, ndcY), camera);

        let bestHit: {
          nodeId: string;
          index: number;
          localPoint: [number, number, number];
          worldPoint: [number, number, number];
          distToCamera: number;
        } | null = null;

        for (const entry of registryRef.current.values()) {
          const worldMat = entry.getWorldMatrix();
          if (!worldMat) continue;
          const invMat = worldMat.clone().invert();
          const rayLocal = raycaster.ray.clone().applyMatrix4(invMat);

          // Scale tolerance gently by camera distance to cloud origin
          const cloudPos = new THREE.Vector3().setFromMatrixPosition(worldMat);
          const camDist = Math.max(0.5, camera.position.distanceTo(cloudPos));
          const maxRayDist = Math.min(0.35, Math.max(0.05, camDist * 0.02));

          const hit = entry.octree.queryRay(
            rayLocal,
            maxRayDist,
            entry.hiddenMask
          );
          if (!hit) continue;

          const worldVec = new THREE.Vector3(...hit.point).applyMatrix4(worldMat);
          const distToCam = worldVec.distanceTo(camera.position);
          if (!bestHit || distToCam < bestHit.distToCamera) {
            bestHit = {
              nodeId: entry.nodeId,
              index: hit.index,
              localPoint: hit.point,
              worldPoint: [worldVec.x, worldVec.y, worldVec.z],
              distToCamera: distToCam,
            };
          }
        }

        if (!bestHit) return null;
        return {
          nodeId: bestHit.nodeId,
          index: bestHit.index,
          localPoint: bestHit.localPoint,
          worldPoint: bestHit.worldPoint,
        };
      },

      pickRegionSphere(clientX, clientY, radius) {
        const rayHit = this.pickRayPoint(clientX, clientY);
        if (!rayHit) return null;
        const entry = registryRef.current.get(rayHit.nodeId);
        if (!entry) return null;
        const centerLocal = new THREE.Vector3(...rayHit.localPoint);
        const indices = entry.octree.querySphere(
          centerLocal,
          radius,
          entry.hiddenMask
        );
        return { nodeId: entry.nodeId, indices };
      },

      pickScreenRect(x1, y1, x2, y2, preferredNodeId) {
        const rect = gl.domElement.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return null;

        const toNdc = (cx: number, cy: number): [number, number] => [
          ((cx - rect.left) / rect.width) * 2 - 1,
          -(((cy - rect.top) / rect.height) * 2 - 1),
        ];

        const [ax, ay] = toNdc(x1, y1);
        const [bx, by] = toNdc(x2, y2);
        const minX = Math.min(ax, bx);
        const maxX = Math.max(ax, bx);
        const minY = Math.min(ay, by);
        const maxY = Math.max(ay, by);

        const entries = Array.from(registryRef.current.values());
        if (entries.length === 0) return null;

        const ordered = preferredNodeId
          ? [
              ...entries.filter((e) => e.nodeId === preferredNodeId),
              ...entries.filter((e) => e.nodeId !== preferredNodeId),
            ]
          : entries;

        for (const entry of ordered) {
          const worldMat = entry.getWorldMatrix();
          if (!worldMat) continue;
          const indices = entry.octree.queryScreenRect(
            minX,
            minY,
            maxX,
            maxY,
            worldMat,
            camera,
            entry.hiddenMask
          );
          if (indices.length > 0 || ordered.length === 1) {
            return { nodeId: entry.nodeId, indices };
          }
        }
        return null;
      },

      pickScreenLasso(pointsClient, preferredNodeId) {
        if (pointsClient.length < 3) return null;
        const rect = gl.domElement.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return null;

        const polyNdc: [number, number][] = pointsClient.map(([cx, cy]) => [
          ((cx - rect.left) / rect.width) * 2 - 1,
          -(((cy - rect.top) / rect.height) * 2 - 1),
        ]);

        const entries = Array.from(registryRef.current.values());
        if (entries.length === 0) return null;

        const ordered = preferredNodeId
          ? [
              ...entries.filter((e) => e.nodeId === preferredNodeId),
              ...entries.filter((e) => e.nodeId !== preferredNodeId),
            ]
          : entries;

        for (const entry of ordered) {
          const worldMat = entry.getWorldMatrix();
          if (!worldMat) continue;
          const indices = entry.octree.queryScreenPolygon(
            polyNdc,
            worldMat,
            camera,
            entry.hiddenMask
          );
          if (indices.length > 0 || ordered.length === 1) {
            return { nodeId: entry.nodeId, indices };
          }
        }
        return null;
      },
      pickSceneMeshHit(clientX, clientY) {
        const rect = gl.domElement.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return null;
        const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
        const ndcY = -(((clientY - rect.top) / rect.height) * 2 - 1);
        const raycaster = new THREE.Raycaster();
        raycaster.setFromCamera(new THREE.Vector2(ndcX, ndcY), camera);
        const hits = raycaster.intersectObjects(scene.children, true);
        for (const hit of hits) {
          let cur: THREE.Object3D | null = hit.object;
          while (cur) {
            const nid = cur.userData?.starkNodeId;
            if (typeof nid === "string" && nid.length > 0) {
              const meshMat = (hit.object as THREE.Mesh).material;
              const slotName =
                meshMat && !Array.isArray(meshMat) && meshMat.name
                  ? meshMat.name
                  : undefined;
              return { nodeId: nid, slotName };
            }
            cur = cur.parent;
          }
        }
        return null;
      },
    }),
    [camera, gl, scene, registryRef]
  );

  return null;
}

export function ViewportTransformGizmo({
  selectedNode,
  selectedObject,
  onCommitTransform,
}: {
  selectedNode: SceneNode | null;
  selectedObject: THREE.Object3D | null;
  onCommitTransform: (
    nodeId: string,
    translation: { x: number; y: number; z: number },
    rotation: { x: number; y: number; z: number; w: number },
    scale: { x: number; y: number; z: number }
  ) => void;
}) {
  const {
    activeTool,
    transformSpace,
    snapEnabled,
    translationSnap,
    rotationSnapDeg,
    scaleSnap,
    setIsDraggingGizmo,
  } = useWorkspaceStore();

  const gizmoMode: "translate" | "rotate" | "scale" | null =
    activeTool === "move"
      ? "translate"
      : activeTool === "rotate"
        ? "rotate"
        : activeTool === "scale"
          ? "scale"
          : null;

  useEffect(() => {
    return () => {
      setIsDraggingGizmo(false);
    };
  }, [setIsDraggingGizmo, selectedNode?.id, gizmoMode]);

  if (!gizmoMode || !selectedNode || selectedNode.locked || !selectedObject) {
    return null;
  }

  return (
    <TransformControls
      object={selectedObject}
      mode={gizmoMode}
      space={transformSpace}
      translationSnap={snapEnabled ? translationSnap : null}
      rotationSnap={
        snapEnabled ? (rotationSnapDeg * Math.PI) / 180 : null
      }
      scaleSnap={snapEnabled ? scaleSnap : null}
      onMouseDown={() => setIsDraggingGizmo(true)}
      onMouseUp={() => {
        setIsDraggingGizmo(false);
        const p = selectedObject.position;
        const q = selectedObject.quaternion;
        const s = selectedObject.scale;
        onCommitTransform(
          selectedNode.id,
          {
            x: Number(p.x.toFixed(5)),
            y: Number(p.y.toFixed(5)),
            z: Number(p.z.toFixed(5)),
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
      }}
    />
  );
}

export function MultiObjectPivotGizmo({
  selectedNodes,
  nodeGroupMapRef,
  onCommitBatchTransform,
}: {
  selectedNodes: SceneNode[];
  nodeGroupMapRef: React.MutableRefObject<Map<string, THREE.Group>>;
  onCommitBatchTransform: (
    updates: Array<{
      nodeId: string;
      transform: {
        translation: { x: number; y: number; z: number };
        rotation: { x: number; y: number; z: number; w: number };
        scale: { x: number; y: number; z: number };
      };
    }>
  ) => void;
}) {
  const {
    activeTool,
    transformSpace,
    snapEnabled,
    translationSnap,
    rotationSnapDeg,
    scaleSnap,
    setIsDraggingGizmo,
  } = useWorkspaceStore();

  const pivotRef = useRef<THREE.Group | null>(null);
  const [pivotObj, setPivotObj] = useState<THREE.Group | null>(null);
  const startStateRef = useRef<{
    invPivotMat: THREE.Matrix4;
    children: Array<{
      nodeId: string;
      obj: THREE.Object3D;
      startWorldMat: THREE.Matrix4;
      parentWorldMatInv: THREE.Matrix4;
    }>;
  } | null>(null);

  const gizmoMode: "translate" | "rotate" | "scale" =
    activeTool === "rotate"
      ? "rotate"
      : activeTool === "scale"
        ? "scale"
        : "translate";

  const unlockedNodes = useMemo(
    () => selectedNodes.filter((n) => !n.locked),
    [selectedNodes]
  );

  const sharedBoundsBox = useMemo(() => {
    if (unlockedNodes.length < 2) return null;
    const box = new THREE.Box3();
    let hasPoint = false;
    for (const n of unlockedNodes) {
      const grp = nodeGroupMapRef.current.get(n.id);
      if (grp) {
        grp.updateMatrixWorld(true);
        const nb = new THREE.Box3().setFromObject(grp);
        if (!nb.isEmpty()) {
          box.union(nb);
          hasPoint = true;
          continue;
        }
      }
      if (n.bounds?.min && n.bounds?.max) {
        box.expandByPoint(new THREE.Vector3(n.bounds.min.x, n.bounds.min.y, n.bounds.min.z));
        box.expandByPoint(new THREE.Vector3(n.bounds.max.x, n.bounds.max.y, n.bounds.max.z));
        hasPoint = true;
      }
    }
    if (!hasPoint || box.isEmpty()) return null;
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    box.getCenter(center);
    box.getSize(size);
    return {
      center,
      size: new THREE.Vector3(
        Math.max(0.05, size.x),
        Math.max(0.05, size.y),
        Math.max(0.05, size.z)
      ),
    };
  }, [unlockedNodes, nodeGroupMapRef]);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key !== "Escape" || !startStateRef.current) return;
      const st = startStateRef.current;
      startStateRef.current = null;
      setIsDraggingGizmo(false);
      for (const c of st.children) {
        const nextLocal = new THREE.Matrix4().multiplyMatrices(
          c.parentWorldMatInv,
          c.startWorldMat
        );
        const pos = new THREE.Vector3();
        const quat = new THREE.Quaternion();
        const scl = new THREE.Vector3();
        nextLocal.decompose(pos, quat, scl);
        c.obj.position.copy(pos);
        c.obj.quaternion.copy(quat);
        c.obj.scale.copy(scl);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [setIsDraggingGizmo]);

  const centroid = useMemo(() => {
    if (unlockedNodes.length < 2) return new THREE.Vector3();
    if (sharedBoundsBox) return sharedBoundsBox.center.clone();
    const sum = new THREE.Vector3();
    for (const n of unlockedNodes) {
      const t = n.transform?.translation ?? { x: 0, y: 0, z: 0 };
      sum.add(new THREE.Vector3(t.x, t.y, t.z));
    }
    return sum.divideScalar(unlockedNodes.length);
  }, [unlockedNodes, sharedBoundsBox]);

  const sharedBoundsEdgesGeo = useMemo(() => {
    if (!sharedBoundsBox) return null;
    const boxGeo = new THREE.BoxGeometry(
      sharedBoundsBox.size.x,
      sharedBoundsBox.size.y,
      sharedBoundsBox.size.z
    );
    const edges = new THREE.EdgesGeometry(boxGeo);
    boxGeo.dispose();
    return edges;
  }, [sharedBoundsBox]);

  useEffect(() => {
    return () => {
      sharedBoundsEdgesGeo?.dispose();
    };
  }, [sharedBoundsEdgesGeo]);

  useEffect(() => {
    if (pivotRef.current) {
      pivotRef.current.position.copy(centroid);
      pivotRef.current.quaternion.identity();
      pivotRef.current.scale.set(1, 1, 1);
      pivotRef.current.updateMatrixWorld(true);
    }
  }, [centroid, unlockedNodes]);

  if (unlockedNodes.length < 2) return null;

  return (
    <group userData={{ isEditorHelper: true }}>
      {sharedBoundsBox && sharedBoundsEdgesGeo && (
        <lineSegments
          geometry={sharedBoundsEdgesGeo}
          position={[
            sharedBoundsBox.center.x,
            sharedBoundsBox.center.y,
            sharedBoundsBox.center.z,
          ]}
          userData={{ isEditorHelper: true }}
        >
          <lineBasicMaterial color="#38bdf8" transparent opacity={0.85} />
        </lineSegments>
      )}
      <group
        ref={(el) => {
          pivotRef.current = el;
          if (el !== pivotObj) setPivotObj(el);
        }}
        position={[centroid.x, centroid.y, centroid.z]}
        userData={{ isEditorHelper: true }}
      />
      {pivotObj && (
        <TransformControls
          object={pivotObj}
          mode={gizmoMode}
          space={transformSpace}
          translationSnap={snapEnabled ? translationSnap : null}
          rotationSnap={
            snapEnabled ? (rotationSnapDeg * Math.PI) / 180 : null
          }
          scaleSnap={snapEnabled ? scaleSnap : null}
          onMouseDown={() => {
            setIsDraggingGizmo(true);
            if (!pivotRef.current) return;
            pivotRef.current.updateMatrixWorld(true);
            const invPivotMat = pivotRef.current.matrixWorld.clone().invert();
            const children: NonNullable<typeof startStateRef.current>["children"] = [];
            for (const n of unlockedNodes) {
              const grp = nodeGroupMapRef.current.get(n.id);
              if (!grp) continue;
              grp.updateMatrixWorld(true);
              const parentInv = grp.parent
                ? grp.parent.matrixWorld.clone().invert()
                : new THREE.Matrix4().identity();
              children.push({
                nodeId: n.id,
                obj: grp,
                startWorldMat: grp.matrixWorld.clone(),
                parentWorldMatInv: parentInv,
              });
            }
            startStateRef.current = { invPivotMat, children };
          }}
          onObjectChange={() => {
            const st = startStateRef.current;
            const piv = pivotRef.current;
            if (!st || !piv) return;
            piv.updateMatrixWorld(true);
            const deltaWorld = new THREE.Matrix4().multiplyMatrices(
              piv.matrixWorld,
              st.invPivotMat
            );
            for (const c of st.children) {
              const nextWorld = new THREE.Matrix4().multiplyMatrices(
                deltaWorld,
                c.startWorldMat
              );
              const nextLocal = new THREE.Matrix4().multiplyMatrices(
                c.parentWorldMatInv,
                nextWorld
              );
              const pos = new THREE.Vector3();
              const quat = new THREE.Quaternion();
              const scl = new THREE.Vector3();
              nextLocal.decompose(pos, quat, scl);
              c.obj.position.copy(pos);
              c.obj.quaternion.copy(quat);
              c.obj.scale.copy(scl);
            }
          }}
          onMouseUp={() => {
            setIsDraggingGizmo(false);
            const st = startStateRef.current;
            startStateRef.current = null;
            if (!st) return;
            const updates = st.children.map((c) => ({
              nodeId: c.nodeId,
              transform: {
                translation: {
                  x: Number(c.obj.position.x.toFixed(4)),
                  y: Number(c.obj.position.y.toFixed(4)),
                  z: Number(c.obj.position.z.toFixed(4)),
                },
                rotation: {
                  x: Number(c.obj.quaternion.x.toFixed(6)),
                  y: Number(c.obj.quaternion.y.toFixed(6)),
                  z: Number(c.obj.quaternion.z.toFixed(6)),
                  w: Number(c.obj.quaternion.w.toFixed(6)),
                },
                scale: {
                  x: Number(c.obj.scale.x.toFixed(4)),
                  y: Number(c.obj.scale.y.toFixed(4)),
                  z: Number(c.obj.scale.z.toFixed(4)),
                },
              },
            }));
            if (updates.length > 0) {
              onCommitBatchTransform(updates);
            }
          }}
        />
      )}
    </group>
  );
}

export function computeMeasureReadout(
  measureMode: "distance" | "angle",
  measurePoints: [number, number, number][]
): { value: string; label: string } | null {
  if (measureMode === "distance" && measurePoints.length === 2) {
    const a = new THREE.Vector3(...measurePoints[0]);
    const b = new THREE.Vector3(...measurePoints[1]);
    const dist = a.distanceTo(b);
    return {
      value: dist.toFixed(4),
      label: `${dist.toFixed(4)}`,
    };
  }
  if (measureMode === "angle" && measurePoints.length === 3) {
    const a = new THREE.Vector3(...measurePoints[0]);
    const b = new THREE.Vector3(...measurePoints[1]); // Vertex
    const c = new THREE.Vector3(...measurePoints[2]);
    const ba = a.clone().sub(b).normalize();
    const bc = c.clone().sub(b).normalize();
    const dot = Math.max(-1, Math.min(1, ba.dot(bc)));
    const deg = (Math.acos(dot) * 180) / Math.PI;
    return {
      value: deg.toFixed(2),
      label: `${deg.toFixed(2)}°`,
    };
  }
  return null;
}

export function ViewportMeasurements3D({
  unitSystem,
  scaleStatus,
}: {
  unitSystem: LengthUnit;
  scaleStatus: ScaleStatus;
}) {
  const { measureMode, measurePoints } = useWorkspaceStore();
  const readout = useMemo(
    () => computeMeasureReadout(measureMode, measurePoints),
    [measureMode, measurePoints]
  );

  if (measurePoints.length === 0) return null;

  const midPoint: [number, number, number] =
    measurePoints.length >= 2
      ? [
          (measurePoints[0][0] + measurePoints[1][0]) * 0.5,
          (measurePoints[0][1] + measurePoints[1][1]) * 0.5,
          (measurePoints[0][2] + measurePoints[1][2]) * 0.5,
        ]
      : measurePoints[0];

  const unitLabel =
    measureMode === "angle"
      ? ""
      : scaleStatus === "arbitrary"
        ? ` units (arbitrary)`
        : ` ${formatUnitShort(unitSystem)}`;

  return (
    <group>
      {measurePoints.map((pt, idx) => (
        <mesh key={idx} position={pt}>
          <sphereGeometry args={[0.045, 14, 14]} />
          <meshBasicMaterial color="#38bdf8" />
        </mesh>
      ))}
      {measurePoints.length >= 2 && (
        <Line points={measurePoints} color="#38bdf8" lineWidth={2} />
      )}
      {readout && (
        <Html position={midPoint} center distanceFactor={8} zIndexRange={[10, 0]}>
          <div className="pointer-events-none whitespace-nowrap border border-stark-accent bg-stark-canvas/95 px-2 py-0.5 font-mono text-[10px] text-stark-accent shadow">
            {readout.label}
            {unitLabel}
          </div>
        </Html>
      )}
    </group>
  );
}

export function AnnotationMarker3D({
  node,
  isSelected,
  onSelect,
}: {
  node: SceneNode;
  isSelected: boolean;
  onSelect: (nodeId: string) => void;
}) {
  const note =
    typeof node.metadata?.note === "string" ? node.metadata.note : "";

  return (
    <group>
      <mesh
        onClick={(e) => {
          e.stopPropagation();
          onSelect(node.id);
        }}
      >
        <sphereGeometry args={[0.06, 16, 16]} />
        <meshBasicMaterial color={isSelected ? "#f59e0b" : "#38bdf8"} />
      </mesh>
      <Html position={[0, 0.14, 0]} center distanceFactor={10} zIndexRange={[10, 0]}>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onSelect(node.id);
          }}
          className={`whitespace-nowrap border px-2 py-0.5 text-left font-mono text-[10px] shadow ${
            isSelected
              ? "border-stark-warn bg-stark-canvas text-stark-warn"
              : "border-stark-accent/70 bg-stark-canvas/90 text-stark-text"
          }`}
        >
          <div className="font-semibold">{node.name}</div>
          {note && (
            <div className="max-w-[160px] truncate text-[9px] text-stark-muted">
              {note}
            </div>
          )}
        </button>
      </Html>
    </group>
  );
}

export function ClipPlaneVisual({ clipPlane }: { clipPlane: ClipPlaneState }) {
  if (!clipPlane.enabled) return null;

  const position: [number, number, number] = [
    clipPlane.axis === "x" ? clipPlane.offset : 0,
    clipPlane.axis === "y" ? clipPlane.offset : 0,
    clipPlane.axis === "z" ? clipPlane.offset : 0,
  ];
  const rotation: [number, number, number] =
    clipPlane.axis === "x"
      ? [0, Math.PI / 2, 0]
      : clipPlane.axis === "y"
        ? [-Math.PI / 2, 0, 0]
        : [0, 0, 0];

  return (
    <group position={position} rotation={rotation}>
      <mesh renderOrder={2}>
        <planeGeometry args={[12, 12]} />
        <meshBasicMaterial
          color="#38bdf8"
          transparent
          opacity={0.1}
          side={THREE.DoubleSide}
          depthWrite={false}
        />
      </mesh>
      <gridHelper args={[12, 12, "#38bdf8", "#1e3a5f"]} rotation={[Math.PI / 2, 0, 0]} />
    </group>
  );
}

export function AIProposalPreview3D({ nodes }: { nodes: SceneNode[] }) {
  const { activeProposalPreview, activeVariationPreviewIndex } =
    useWorkspaceStore();

  const previewBoxes = useMemo(() => {
    if (!activeProposalPreview) return [];
    const out: Array<{
      id: string;
      center: [number, number, number];
      size: [number, number, number];
      color: string;
      label: string;
    }> = [];

    const vars = activeProposalPreview.previewData?.variations ?? [];
    const activeOps =
      activeVariationPreviewIndex !== null &&
      vars[activeVariationPreviewIndex]?.operations
        ? vars[activeVariationPreviewIndex].operations
        : (activeProposalPreview.proposedOperations ?? []);

    for (const [opIdx, op] of activeOps.entries()) {
      if (
        op.operationType === "add_object" ||
        op.operationType === "instantiate_asset" ||
        op.operationType === "create_object" ||
        op.operationType === "create_parametric_wall"
      ) {
        const p = (op.parameters ?? {}) as {
          name?: string;
          kind?: string;
          assetSlug?: string;
          position?: { x: number; y: number; z: number };
          dimensions?: { width?: number; height?: number; depth?: number };
        };
        const pos = p.position ?? { x: 0, y: 1.0, z: 0 };
        const dims = p.dimensions ?? {};
        out.push({
          id: `add_${opIdx}_${p.kind ?? p.assetSlug ?? "obj"}`,
          center: [pos.x, pos.y + (dims.height ?? 1.0) * 0.5, pos.z],
          size: [dims.width ?? 1.2, dims.height ?? 1.2, dims.depth ?? 0.6],
          color: "#10b981",
          label: `add: ${p.name ?? p.assetSlug ?? p.kind ?? "Element"}`,
        });
        continue;
      }

      if (op.operationType === "create_room") {
        const p = (op.parameters ?? {}) as {
          width?: number;
          length?: number;
          height?: number;
        };
        const rw = p.width ?? 5;
        const rl = p.length ?? 4;
        const rh = p.height ?? 3;
        out.push({
          id: `room_${opIdx}`,
          center: [0, rh * 0.5, 0],
          size: [rw, rh, rl],
          color: "#10b981",
          label: `room: ${rw}×${rl}×${rh}m`,
        });
        continue;
      }

      for (const tid of op.targetNodeIds ?? []) {
        const node = nodes.find((n) => n.id === tid);
        if (!node || !node.bounds) continue;

        const xf =
          (op.operationType === "transform_node" ||
            op.operationType === "transform_object") &&
          op.parameters?.transform &&
          typeof op.parameters.transform === "object"
            ? (op.parameters.transform as {
                translation?: { x: number; y: number; z: number };
                scale?: { x: number; y: number; z: number };
              })
            : node.transform;

        const tr = xf?.translation ?? { x: 0, y: 0, z: 0 };
        const scl = xf?.scale ?? { x: 1, y: 1, z: 1 };
        const min = node.bounds.min;
        const max = node.bounds.max;
        const w = Math.max(0.08, Math.abs(max.x - min.x) * Math.abs(scl.x));
        const h = Math.max(0.08, Math.abs(max.y - min.y) * Math.abs(scl.y));
        const d = Math.max(0.08, Math.abs(max.z - min.z) * Math.abs(scl.z));
        const cx = ((min.x + max.x) * 0.5) * scl.x + tr.x;
        const cy = ((min.y + max.y) * 0.5) * scl.y + tr.y;
        const cz = ((min.z + max.z) * 0.5) * scl.z + tr.z;

        out.push({
          id: `${tid}_${op.operationType}_${opIdx}`,
          center: [cx, cy, cz],
          size: [w, h, d],
          color:
            op.operationType === "delete_segment" ||
            op.operationType === "delete_object"
              ? "#ef4444"
              : op.operationType === "transform_node" ||
                  op.operationType === "transform_object"
                ? "#f59e0b"
                : "#38bdf8",
          label: `${op.operationType}: ${node.name}`,
        });
      }
    }
    return out;
  }, [activeProposalPreview, activeVariationPreviewIndex, nodes]);

  const measureLine = useMemo(() => {
    const est = activeProposalPreview?.previewData?.estimatedChanges as
      | {
          fromCenter?: [number, number, number];
          toCenter?: [number, number, number];
          centerDistance?: number;
          unitSystem?: string;
        }
      | undefined;
    if (!est?.fromCenter || !est?.toCenter) return null;
    return {
      points: [est.fromCenter, est.toCenter] as [number, number, number][],
      mid: [
        (est.fromCenter[0] + est.toCenter[0]) * 0.5,
        (est.fromCenter[1] + est.toCenter[1]) * 0.5,
        (est.fromCenter[2] + est.toCenter[2]) * 0.5,
      ] as [number, number, number],
      label: `${est.centerDistance ?? ""} ${est.unitSystem ?? ""}`,
    };
  }, [activeProposalPreview]);

  if (!activeProposalPreview) return null;

  return (
    <group>
      {previewBoxes.map((b) => (
        <group key={b.id} position={b.center}>
          <mesh>
            <boxGeometry args={b.size} />
            <meshBasicMaterial color={b.color} wireframe />
          </mesh>
          <Html position={[0, b.size[1] * 0.5 + 0.12, 0]} center distanceFactor={10} zIndexRange={[10, 0]}>
            <div className="pointer-events-none whitespace-nowrap border border-stark-accent bg-stark-canvas/95 px-1.5 py-0.5 font-mono text-[9px] text-stark-accent">
              PREVIEW · {b.label}
            </div>
          </Html>
        </group>
      ))}
      {measureLine && (
        <>
          <Line points={measureLine.points} color="#f59e0b" lineWidth={2} />
          <Html position={measureLine.mid} center distanceFactor={8} zIndexRange={[10, 0]}>
            <div className="pointer-events-none whitespace-nowrap border border-stark-warn bg-stark-canvas/95 px-2 py-0.5 font-mono text-[10px] text-stark-warn">
              PREVIEW DIST: {measureLine.label}
            </div>
          </Html>
        </>
      )}
    </group>
  );
}

export function ViewportRulers3D({ unitSystem }: { unitSystem: LengthUnit }) {
  const showRuler = useWorkspaceStore((s) => s.showRuler);
  const interactionMode = useWorkspaceStore((s) => s.interactionMode);
  if (!showRuler || interactionMode !== "advanced") return null;

  const ticks = [-4, -3, -2, -1, 0, 1, 2, 3, 4];
  const u = formatUnitShort(unitSystem);

  return (
    <group userData={{ isEditorHelper: true }}>
      <Line points={[[-5, 0.015, 0], [5, 0.015, 0]]} color="#ef4444" lineWidth={1.6} />
      <Line points={[[0, 0.015, -5], [0, 0.015, 5]]} color="#38bdf8" lineWidth={1.6} />
      <Line points={[[0, 0, 0], [0, 4, 0]]} color="#10b981" lineWidth={1.4} />
      {ticks.map((t) => (
        <group key={`rx-${t}`}>
          <Line points={[[t, 0.015, -0.09], [t, 0.015, 0.09]]} color="#ef4444" lineWidth={1.2} />
          <Line points={[[-0.09, 0.015, t], [0.09, 0.015, t]]} color="#38bdf8" lineWidth={1.2} />
          {t !== 0 && t % 2 === 0 && (
            <>
              <Html position={[t, 0.08, 0.22]} center distanceFactor={14} zIndexRange={[10, 0]}>
                <span className="pointer-events-none select-none rounded bg-stark-panel/90 px-1 font-mono text-[8px] text-stark-fault shadow">
                  {t}{u}
                </span>
              </Html>
              <Html position={[0.22, 0.08, t]} center distanceFactor={14} zIndexRange={[10, 0]}>
                <span className="pointer-events-none select-none rounded bg-stark-panel/90 px-1 font-mono text-[8px] text-stark-accent shadow">
                  {t}{u}
                </span>
              </Html>
            </>
          )}
        </group>
      ))}
      {[1, 2, 3, 4].map((h) => (
        <group key={`ry-${h}`}>
          <Line points={[[-0.08, h, 0], [0.08, h, 0]]} color="#10b981" lineWidth={1.2} />
          <Html position={[0.24, h, 0]} center distanceFactor={14} zIndexRange={[10, 0]}>
            <span className="pointer-events-none select-none rounded bg-stark-panel/90 px-1 font-mono text-[8px] text-stark-ok shadow">
              {h}{u}
            </span>
          </Html>
        </group>
      ))}
    </group>
  );
}

export function WorkplaneVisual3D() {
  const workplaneEnabled = useWorkspaceStore((s) => s.workplaneEnabled);
  const workplaneElevation = useWorkspaceStore((s) => s.workplaneElevation);
  const interactionMode = useWorkspaceStore((s) => s.interactionMode);

  if (!workplaneEnabled || interactionMode !== "advanced") return null;

  return (
    <group position={[0, workplaneElevation, 0]} userData={{ isEditorHelper: true }}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} userData={{ isEditorHelper: true }}>
        <planeGeometry args={[12, 12]} />
        <meshBasicMaterial
          color="#0ea5e9"
          transparent
          opacity={0.1}
          side={THREE.DoubleSide}
          depthWrite={false}
        />
      </mesh>
      <gridHelper args={[12, 24, "#38bdf8", "#0284c7"]} />
    </group>
  );
}

export function CommentPins3D({
  comments,
  nodes,
  onSelectCommentNode,
}: {
  comments: ProjectCommentItem[];
  nodes: SceneNode[];
  onSelectCommentNode: (nodeId: string | null) => void;
}) {
  const openPinned = comments.filter(
    (c) => !c.parentCommentId && !c.resolved && (c.anchorPosition || c.nodeId)
  );
  if (openPinned.length === 0) return null;

  return (
    <group userData={{ isEditorHelper: true }}>
      {openPinned.map((c) => {
        const node = c.nodeId ? nodes.find((n) => n.id === c.nodeId) : null;
        const pos: [number, number, number] | null = c.anchorPosition
          ? [c.anchorPosition.x, c.anchorPosition.y, c.anchorPosition.z]
          : node?.transform?.translation
            ? [
                node.transform.translation.x,
                node.transform.translation.y + 0.75,
                node.transform.translation.z,
              ]
            : null;
        if (!pos) return null;
        return (
          <Html key={c.id} position={pos} center distanceFactor={11} zIndexRange={[10, 0]}>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onSelectCommentNode(c.nodeId);
              }}
              title={`${c.authorName}: ${c.body}`}
              className="flex items-center gap-1 whitespace-nowrap rounded-full border border-amber-400/70 bg-stark-panel/95 px-2 py-0.5 font-sans text-[10px] font-medium text-amber-600 shadow-lg dark:text-amber-300"
            >
              <span>💬</span>
              <span className="max-w-[90px] truncate">{c.body}</span>
            </button>
          </Html>
        );
      })}
    </group>
  );
}

export function CollaboratorCursors3D({
  participants,
  currentUserId,
}: {
  participants: PresenceParticipantItem[];
  currentUserId?: string | null;
}) {
  const others = participants.filter(
    (p) => p.userId !== currentUserId && p.cursorPosition
  );
  if (others.length === 0) return null;

  return (
    <group userData={{ isEditorHelper: true }}>
      {others.map((p) => (
        <group
          key={p.userId}
          position={[
            p.cursorPosition!.x,
            p.cursorPosition!.y,
            p.cursorPosition!.z,
          ]}
          userData={{ isEditorHelper: true }}
        >
          <mesh position={[0, 0.14, 0]} rotation={[Math.PI, 0, 0]}>
            <coneGeometry args={[0.07, 0.24, 12]} />
            <meshBasicMaterial color={p.color} />
          </mesh>
          <Html position={[0, 0.36, 0]} center distanceFactor={11} zIndexRange={[10, 0]}>
            <span
              className="pointer-events-none whitespace-nowrap rounded-full px-2 py-0.5 font-sans text-[10px] font-semibold text-white shadow"
              style={{ backgroundColor: p.color }}
            >
              {p.displayName}
            </span>
          </Html>
        </group>
      ))}
    </group>
  );
}
