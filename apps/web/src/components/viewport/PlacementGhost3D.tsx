"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Html, Line } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import * as THREE from "three";

import { useWorkspaceStore } from "@/stores/workspace-store";
import {
  computeAlignmentSnapXZ,
  computeGroundContactCenterY,
  detectPlacementOverlap,
  type AlignmentGuideSegment,
} from "./manipulation-math";
import { disposeObject3DResources, loadGlbModel } from "./spatial-data";

export { detectPlacementOverlap };

export interface PlacementResult {
  position: { x: number; y: number; z: number };
  rotationDeg: { x: number; y: number; z: number };
  normal: [number, number, number];
  snappedTarget?: string | null;
  hasOverlapWarning?: boolean;
}

function snapValue(v: number, step: number): number {
  if (step <= 0) return v;
  return Math.round(v / step) * step;
}

export function computePlacementAtClientXY({
  clientX,
  clientY,
  domElement,
  camera,
  scene,
  ghostRoot,
  dims,
  localMinY = null,
  mode,
  snapEnabled,
  snapStep,
  surfaceSnapEnabled,
  nodes,
  rotationOffsetDeg = 0,
}: {
  clientX: number;
  clientY: number;
  domElement: HTMLElement;
  camera: THREE.Camera;
  scene: THREE.Scene;
  ghostRoot: THREE.Object3D | null;
  dims: { width: number; height: number; depth: number };
  localMinY?: number | null;
  mode: "surface" | "ground" | "wall";
  snapEnabled: boolean;
  snapStep: number;
  surfaceSnapEnabled: boolean;
  nodes: SceneNode[];
  rotationOffsetDeg?: number;
}): PlacementResult & { guides: AlignmentGuideSegment[] } {
  const rect = domElement.getBoundingClientRect();
  const ndcX = rect.width > 0 ? ((clientX - rect.left) / rect.width) * 2 - 1 : 0;
  const ndcY = rect.height > 0 ? -(((clientY - rect.top) / rect.height) * 2 - 1) : 0;

  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(new THREE.Vector2(ndcX, ndcY), camera);

  // Depth safety clamp: prevent placing behind camera or astronomically far away
  const maxDistance = 65;
  const minDistance = 0.6;

  const hitPoint = new THREE.Vector3();
  const hitNormal = new THREE.Vector3(0, 1, 0);
  let hitObjectSurface = false;

  if (mode !== "ground") {
    const meshes: THREE.Object3D[] = [];
    scene.traverse((obj) => {
      if (ghostRoot && (obj === ghostRoot || ghostRoot.children.includes(obj))) {
        return;
      }
      if ((obj as THREE.Mesh).isMesh && !obj.userData?.isEditorHelper) {
        meshes.push(obj);
      }
    });
    const hits = raycaster.intersectObjects(meshes, false);
    const validHit = hits.find(
      (h) => h.distance >= minDistance && h.distance <= maxDistance
    );
    if (validHit) {
      hitPoint.copy(validHit.point);
      if (validHit.face) {
        const normalMat = new THREE.Matrix3().getNormalMatrix(
          validHit.object.matrixWorld
        );
        hitNormal.copy(validHit.face.normal).applyMatrix3(normalMat).normalize();
      }
      hitObjectSurface = true;
    }
  }

  if (!hitObjectSurface) {
    const groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    const target = new THREE.Vector3();
    const intersected = raycaster.ray.intersectPlane(groundPlane, target);
    const dist = intersected ? intersected.distanceTo(camera.position) : 999;
    if (intersected && dist >= minDistance && dist <= maxDistance) {
      hitPoint.copy(intersected);
    } else {
      // Fallback safely 6m in front of camera resting on ground y = 0
      const fwd = new THREE.Vector3();
      camera.getWorldDirection(fwd);
      hitPoint.copy(camera.position).addScaledVector(fwd, 6.0);
      hitPoint.y = 0;
    }
    hitNormal.set(0, 1, 0);
  }

  // Offset object along hit normal by half its extent so it sits flush on floor / surface / wall
  const halfExtentX = dims.width * 0.5;
  const halfExtentY = dims.height * 0.5;
  const halfExtentZ = dims.depth * 0.5;

  let yawDeg = 0;
  if (mode === "wall" && hitObjectSurface && Math.abs(hitNormal.y) < 0.45) {
    yawDeg = (Math.atan2(hitNormal.x, hitNormal.z) * 180) / Math.PI;
    hitPoint.addScaledVector(hitNormal, Math.max(halfExtentZ, 0.05));
  } else if (surfaceSnapEnabled && hitObjectSurface) {
    if (hitNormal.y > 0.7) {
      hitPoint.y = computeGroundContactCenterY(localMinY, dims.height, hitPoint.y);
    } else {
      hitPoint.x += hitNormal.x * halfExtentX;
      hitPoint.y += hitNormal.y * halfExtentY;
      hitPoint.z += hitNormal.z * halfExtentZ;
    }
  } else {
    hitPoint.y = computeGroundContactCenterY(localMinY, dims.height, hitPoint.y);
  }

  // Grid snapping + object-to-object alignment snap guides
  let snappedTarget: string | null = null;

  if (snapEnabled) {
    hitPoint.x = snapValue(hitPoint.x, snapStep);
    hitPoint.z = snapValue(hitPoint.z, snapStep);
    if (!hitObjectSurface) {
      hitPoint.y = Math.max(
        computeGroundContactCenterY(localMinY, dims.height, 0),
        hitPoint.y
      );
    }
  }

  const aligned = computeAlignmentSnapXZ(
    hitPoint.x,
    hitPoint.z,
    hitPoint.y,
    nodes,
    null,
    0.16,
    dims
  );
  hitPoint.x = aligned.x;
  hitPoint.z = aligned.z;
  snappedTarget = aligned.snappedTargetX ?? aligned.snappedTargetZ;
  const guides: AlignmentGuideSegment[] = aligned.guides;
  const finalYawDeg = (((yawDeg + rotationOffsetDeg) % 360) + 360) % 360;
  const posOut = {
    x: Number(hitPoint.x.toFixed(3)),
    y: Number(hitPoint.y.toFixed(3)),
    z: Number(hitPoint.z.toFixed(3)),
  };
  const hasOverlapWarning = detectPlacementOverlap(posOut, dims, nodes);

  return {
    position: posOut,
    rotationDeg: { x: 0, y: Number(finalYawDeg.toFixed(1)), z: 0 },
    normal: [
      Number(hitNormal.x.toFixed(2)),
      Number(hitNormal.y.toFixed(2)),
      Number(hitNormal.z.toFixed(2)),
    ],
    snappedTarget,
    hasOverlapWarning,
    guides,
  };
}

export function PlacementGhost3D({
  nodes,
  pointerClientRef,
  latestPlacementRef,
  computeDropPlacementRef,
}: {
  nodes: SceneNode[];
  pointerClientRef: React.MutableRefObject<[number, number] | null>;
  latestPlacementRef: React.MutableRefObject<PlacementResult | null>;
  computeDropPlacementRef?: React.MutableRefObject<
    ((clientX: number, clientY: number, dims: { width: number; height: number; depth: number }) => PlacementResult) | null
  >;
}) {
  const {
    pendingPlacementAsset,
    placementSurfaceMode,
    snapEnabled,
    translationSnap,
    surfaceSnapEnabled,
  } = useWorkspaceStore();

  const { camera, scene, gl } = useThree();
  const ghostRootRef = useRef<THREE.Group | null>(null);
  const [ghostGlb, setGhostGlb] = useState<THREE.Group | null>(null);
  const ghostLocalMinYRef = useRef<number | null>(null);
  const [previewState, setPreviewState] = useState<
    (PlacementResult & { guides: AlignmentGuideSegment[] }) | null
  >(null);

  const rotationOffsetDeg = pendingPlacementAsset?.rotationOffsetDeg ?? 0;

  useEffect(() => {
    if (!computeDropPlacementRef) return;
    computeDropPlacementRef.current = (cx, cy, dims) =>
      computePlacementAtClientXY({
        clientX: cx,
        clientY: cy,
        domElement: gl.domElement,
        camera,
        scene,
        ghostRoot: ghostRootRef.current,
        dims,
        localMinY: ghostLocalMinYRef.current,
        mode: placementSurfaceMode,
        snapEnabled,
        snapStep: translationSnap,
        surfaceSnapEnabled,
        nodes,
        rotationOffsetDeg,
      });
    return () => {
      computeDropPlacementRef.current = null;
    };
  }, [
    camera,
    computeDropPlacementRef,
    gl.domElement,
    nodes,
    placementSurfaceMode,
    rotationOffsetDeg,
    scene,
    snapEnabled,
    surfaceSnapEnabled,
    translationSnap,
  ]);

  useEffect(() => {
    if (!pendingPlacementAsset) {
      setGhostGlb(null);
      ghostLocalMinYRef.current = null;
      setPreviewState(null);
      latestPlacementRef.current = null;
      return;
    }
    const controller = new AbortController();
    let loaded: THREE.Group | null = null;
    void loadGlbModel(pendingPlacementAsset.modelUrl, controller.signal)
      .then((group) => {
        if (controller.signal.aborted) {
          disposeObject3DResources(group);
          return;
        }
        const gBox = new THREE.Box3().setFromObject(group);
        ghostLocalMinYRef.current = gBox.isEmpty() ? null : gBox.min.y;
        group.traverse((obj) => {
          obj.userData.isEditorHelper = true;
          if ((obj as THREE.Mesh).isMesh) {
            const m = obj as THREE.Mesh;
            m.material = new THREE.MeshStandardMaterial({
              color: "#38bdf8",
              transparent: true,
              opacity: 0.45,
              roughness: 0.35,
              metalness: 0.1,
              depthWrite: false,
            });
          }
        });
        loaded = group;
        setGhostGlb(group);
      })
      .catch(() => {
        ghostLocalMinYRef.current = null;
        // Wireframe box remains visible as fallback
      });

    return () => {
      controller.abort();
      if (loaded) disposeObject3DResources(loaded);
    };
  }, [pendingPlacementAsset, latestPlacementRef]);

  useFrame(() => {
    if (!pendingPlacementAsset || !pointerClientRef.current) return;
    const [cx, cy] = pointerClientRef.current;
    const res = computePlacementAtClientXY({
      clientX: cx,
      clientY: cy,
      domElement: gl.domElement,
      camera,
      scene,
      ghostRoot: ghostRootRef.current,
      dims: pendingPlacementAsset.dimensions,
      localMinY: ghostLocalMinYRef.current,
      mode: placementSurfaceMode,
      snapEnabled,
      snapStep: translationSnap,
      surfaceSnapEnabled,
      nodes,
      rotationOffsetDeg,
    });
    latestPlacementRef.current = res;
    if (ghostRootRef.current) {
      ghostRootRef.current.position.set(
        res.position.x,
        res.position.y,
        res.position.z
      );
      ghostRootRef.current.rotation.set(
        0,
        (res.rotationDeg.y * Math.PI) / 180,
        0
      );
    }
    if (
      !previewState ||
      Math.abs(previewState.position.x - res.position.x) > 0.01 ||
      Math.abs(previewState.position.y - res.position.y) > 0.01 ||
      Math.abs(previewState.position.z - res.position.z) > 0.01 ||
      Math.abs(previewState.rotationDeg.y - res.rotationDeg.y) > 0.1 ||
      Boolean(previewState.hasOverlapWarning) !== Boolean(res.hasOverlapWarning) ||
      previewState.guides.length !== res.guides.length
    ) {
      setPreviewState(res);
    }
  });

  const wireBoxGeo = useMemo(() => {
    if (!pendingPlacementAsset) return null;
    const { width, height, depth } = pendingPlacementAsset.dimensions;
    const box = new THREE.BoxGeometry(width, height, depth);
    const edges = new THREE.EdgesGeometry(box);
    box.dispose();
    return edges;
  }, [pendingPlacementAsset]);

  useEffect(() => {
    return () => {
      wireBoxGeo?.dispose();
    };
  }, [wireBoxGeo]);

  if (!pendingPlacementAsset) return null;

  const pos = previewState?.position ?? {
    x: 0,
    y: pendingPlacementAsset.dimensions.height * 0.5,
    z: 0,
  };
  const nrm = previewState?.normal ?? [0, 1, 0];

  return (
    <group>
      <group
        ref={ghostRootRef}
        position={[pos.x, pos.y, pos.z]}
        userData={{ isEditorHelper: true }}
      >
        {ghostGlb && <primitive object={ghostGlb} />}
        {wireBoxGeo && (
          <lineSegments geometry={wireBoxGeo} userData={{ isEditorHelper: true }}>
            <lineBasicMaterial
              color={previewState?.hasOverlapWarning ? "#f59e0b" : "#22d3ee"}
            />
          </lineSegments>
        )}

        {/* Normal Vector Indicator */}
        <Line
          points={[
            [0, 0, 0],
            [nrm[0] * 0.75, nrm[1] * 0.75, nrm[2] * 0.75],
          ]}
          color="#10b981"
          lineWidth={2}
        />

        <Html
          position={[0, pendingPlacementAsset.dimensions.height * 0.5 + 0.35, 0]}
          center
          zIndexRange={[10, 0]}
        >
          <div
            className={`pointer-events-none whitespace-nowrap border bg-stark-surface/95 px-2 py-0.5 font-mono text-[10px] shadow ${
              previewState?.hasOverlapWarning
                ? "border-amber-400/80 text-amber-300"
                : "border-stark-accent/80 text-stark-accent"
            }`}
          >
            {pendingPlacementAsset.name} · ({pos.x.toFixed(2)}, {pos.y.toFixed(2)},{" "}
            {pos.z.toFixed(2)}m)
            {previewState?.rotationDeg?.y
              ? ` · ${previewState.rotationDeg.y.toFixed(0)}°`
              : ""}
            {previewState?.snappedTarget
              ? ` · Aligned: ${previewState.snappedTarget}`
              : ""}
            {previewState?.hasOverlapWarning ? " · Overlap" : ""}
          </div>
        </Html>
      </group>

      {/* Object-to-Object Alignment Snap Guides */}
      {(previewState?.guides ?? []).map((g, idx) => (
        <Line
          key={`${g.axis}_${idx}`}
          points={[g.from, g.to]}
          color={g.kind === "equal" ? "#f59e0b" : g.kind === "edge" ? "#38bdf8" : "#34d399"}
          lineWidth={1.5}
          dashed
          dashSize={0.18}
          gapSize={0.1}
        />
      ))}
    </group>
  );
}
