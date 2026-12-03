"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Html } from "@react-three/drei";
import { useThree, type ThreeEvent } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import * as THREE from "three";

import { useWorkspaceStore } from "@/stores/workspace-store";

interface HandleDef {
  id: string;
  dir: [number, number, number];
  kind: "corner" | "face";
}

const RESIZE_HANDLES: HandleDef[] = [
  // 6 face / edge handles
  { id: "+x", dir: [1, 0, 0], kind: "face" },
  { id: "-x", dir: [-1, 0, 0], kind: "face" },
  { id: "+y", dir: [0, 1, 0], kind: "face" },
  { id: "-y", dir: [0, -1, 0], kind: "face" },
  { id: "+z", dir: [0, 0, 1], kind: "face" },
  { id: "-z", dir: [0, 0, -1], kind: "face" },
  // 8 corner handles
  { id: "+x+y+z", dir: [1, 1, 1], kind: "corner" },
  { id: "-x+y+z", dir: [-1, 1, 1], kind: "corner" },
  { id: "+x+y-z", dir: [1, 1, -1], kind: "corner" },
  { id: "-x+y-z", dir: [-1, 1, -1], kind: "corner" },
  { id: "+x-y+z", dir: [1, -1, 1], kind: "corner" },
  { id: "-x-y+z", dir: [-1, -1, 1], kind: "corner" },
  { id: "+x-y-z", dir: [1, -1, -1], kind: "corner" },
  { id: "-x-y-z", dir: [-1, -1, -1], kind: "corner" },
];

export function ResizeBoxHandles3D({
  node,
  onCommitResize,
}: {
  node: SceneNode;
  onCommitResize: (
    node: SceneNode,
    nextDims: { width: number; height: number; depth: number }
  ) => void;
}) {
  const {
    activeTool,
    resizeAspectLock,
    dimensionLock,
    snapEnabled,
    translationSnap,
    setIsDraggingGizmo,
  } = useWorkspaceStore();

  const { camera, gl } = useThree();
  const [dragState, setDragState] = useState<{
    handleId: string;
    dir: [number, number, number];
    startClient: [number, number];
    baseDims: { width: number; height: number; depth: number };
    curDims: { width: number; height: number; depth: number };
  } | null>(null);

  const dragRef = useRef(dragState);
  dragRef.current = dragState;

  const baseDims = useMemo(() => {
    if (node.bounds) {
      return {
        width: Math.max(0.1, Math.abs(node.bounds.max.x - node.bounds.min.x)),
        height: Math.max(0.05, Math.abs(node.bounds.max.y - node.bounds.min.y)),
        depth: Math.max(0.1, Math.abs(node.bounds.max.z - node.bounds.min.z)),
      };
    }
    return { width: 1.0, height: 1.0, depth: 1.0 };
  }, [node.bounds]);

  const center = useMemo(() => {
    if (node.bounds) {
      return [
        (node.bounds.min.x + node.bounds.max.x) * 0.5,
        (node.bounds.min.y + node.bounds.max.y) * 0.5,
        (node.bounds.min.z + node.bounds.max.z) * 0.5,
      ] as [number, number, number];
    }
    const t = node.transform?.translation ?? { x: 0, y: 0, z: 0 };
    return [t.x, t.y, t.z] as [number, number, number];
  }, [node.bounds, node.transform]);

  const handleWindowMove = useCallback(
    (e: PointerEvent) => {
      const cur = dragRef.current;
      if (!cur) return;

      const rect = gl.domElement.getBoundingClientRect();
      const dxNdc = ((e.clientX - cur.startClient[0]) / Math.max(1, rect.width)) * 2;
      const dyNdc = -((e.clientY - cur.startClient[1]) / Math.max(1, rect.height)) * 2;

      const dist = Math.max(
        1.5,
        camera.position.distanceTo(new THREE.Vector3(...center))
      );
      const scaleFactor = dist * 0.85;

      // Project handle direction vector into screen NDC basis
      const right = new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
      const up = new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
      const dragWorld = new THREE.Vector3()
        .addScaledVector(right, dxNdc * scaleFactor)
        .addScaledVector(up, dyNdc * scaleFactor);

      const next = { ...cur.baseDims };
      const applySnap = (v: number) =>
        snapEnabled && translationSnap > 0
          ? Math.max(0.1, Math.round(v / translationSnap) * translationSnap)
          : Math.max(0.1, v);

      if (resizeAspectLock) {
        const dirVec = new THREE.Vector3(...cur.dir).normalize();
        const delta = dragWorld.dot(dirVec) * 2.0;
        const ratio = Math.max(
          0.15,
          (cur.baseDims.width + delta) / Math.max(0.1, cur.baseDims.width)
        );
        next.width = Number(applySnap(cur.baseDims.width * ratio).toFixed(3));
        next.height = Number(
          Math.max(0.05, cur.baseDims.height * (next.width / cur.baseDims.width)).toFixed(3)
        );
        next.depth = Number(
          Math.max(0.05, cur.baseDims.depth * (next.width / cur.baseDims.width)).toFixed(3)
        );
      } else {
        if (cur.dir[0] !== 0) {
          next.width = Number(
            applySnap(cur.baseDims.width + dragWorld.x * cur.dir[0] * 2.0).toFixed(3)
          );
        }
        if (cur.dir[1] !== 0) {
          next.height = Number(
            applySnap(cur.baseDims.height + dragWorld.y * cur.dir[1] * 2.0).toFixed(3)
          );
        }
        if (cur.dir[2] !== 0) {
          next.depth = Number(
            applySnap(cur.baseDims.depth + dragWorld.z * cur.dir[2] * 2.0).toFixed(3)
          );
        }
      }

      setDragState((prev) => (prev ? { ...prev, curDims: next } : null));
    },
    [camera, center, gl.domElement, resizeAspectLock, snapEnabled, translationSnap]
  );

  const handleWindowUp = useCallback(() => {
    const cur = dragRef.current;
    setDragState(null);
    setIsDraggingGizmo(false);
    window.removeEventListener("pointermove", handleWindowMove);
    window.removeEventListener("pointerup", handleWindowUp);
    if (cur) {
      const changed =
        Math.abs(cur.curDims.width - cur.baseDims.width) > 0.01 ||
        Math.abs(cur.curDims.height - cur.baseDims.height) > 0.01 ||
        Math.abs(cur.curDims.depth - cur.baseDims.depth) > 0.01;
      if (changed) {
        onCommitResize(node, cur.curDims);
      }
    }
  }, [handleWindowMove, node, onCommitResize, setIsDraggingGizmo]);

  useEffect(() => {
    return () => {
      window.removeEventListener("pointermove", handleWindowMove);
      window.removeEventListener("pointerup", handleWindowUp);
    };
  }, [handleWindowMove, handleWindowUp]);

  if (
    activeTool !== "scale" ||
    dimensionLock ||
    node.locked ||
    node.nodeType !== "mesh"
  ) {
    return null;
  }

  const dims = dragState?.curDims ?? baseDims;
  const hx = dims.width * 0.5;
  const hy = dims.height * 0.5;
  const hz = dims.depth * 0.5;

  const startHandleDrag = (e: ThreeEvent<PointerEvent>, h: HandleDef) => {
    e.stopPropagation();
    setIsDraggingGizmo(true);
    setDragState({
      handleId: h.id,
      dir: h.dir,
      startClient: [e.clientX, e.clientY],
      baseDims,
      curDims: baseDims,
    });
    window.addEventListener("pointermove", handleWindowMove);
    window.addEventListener("pointerup", handleWindowUp);
  };

  return (
    <group position={center} userData={{ isEditorHelper: true }}>
      {RESIZE_HANDLES.map((h) => {
        const isActive = dragState?.handleId === h.id;
        const size = h.kind === "corner" ? 0.095 : 0.075;
        return (
          <mesh
            key={h.id}
            position={[h.dir[0] * hx, h.dir[1] * hy, h.dir[2] * hz]}
            userData={{ isEditorHelper: true }}
            onPointerDown={(e) => startHandleDrag(e, h)}
          >
            <boxGeometry args={[size, size, size]} />
            <meshBasicMaterial
              color={
                isActive
                  ? "#fbbf24"
                  : h.kind === "corner"
                    ? "#38bdf8"
                    : "#22d3ee"
              }
            />
          </mesh>
        );
      })}

      {dragState && (
        <Html position={[0, hy + 0.28, 0]} center zIndexRange={[10, 0]}>
          <div className="pointer-events-none whitespace-nowrap border border-amber-400/70 bg-slate-950/95 px-2 py-0.5 font-mono text-[10px] text-amber-200 shadow">
            {dims.width.toFixed(2)} × {dims.height.toFixed(2)} × {dims.depth.toFixed(2)} m
          </div>
        </Html>
      )}
    </group>
  );
}
