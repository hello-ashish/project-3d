"use client";

import { useEffect, useRef } from "react";
import { OrthographicCamera, PerspectiveCamera, OrbitControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { useWorkspaceStore } from "@/stores/workspace-store";
import {
  computeCameraPresetPose,
  translateCameraAlongAxis,
  type CameraPresetPose,
} from "./camera-framing-math";

export { computeCameraPresetPose, type CameraPresetPose };

const INITIAL_CAMERA_POS: [number, number, number] = [4.5, 3.2, 5.5];

interface CameraRigProps {
  sceneBoundsBox: THREE.Box3 | null;
  selectedBoundsBox: THREE.Box3 | null;
  getSelectedWorldBox?: () => THREE.Box3 | null;
  getSceneWorldBox?: () => THREE.Box3 | null;
}

export function CameraRig({
  sceneBoundsBox,
  selectedBoundsBox,
  getSelectedWorldBox,
  getSceneWorldBox,
}: CameraRigProps) {
  const cameraMode = useWorkspaceStore((s) => s.cameraMode);
  const cameraCommand = useWorkspaceStore((s) => s.cameraCommand);
  const cameraAxisCommand = useWorkspaceStore((s) => s.cameraAxisCommand);
  const cameraGotoCommand = useWorkspaceStore((s) => s.cameraGotoCommand);
  const viewportCaptureRequestSeq = useWorkspaceStore(
    (s) => s.viewportCaptureRequestSeq
  );
  const activeTool = useWorkspaceStore((s) => s.activeTool);
  const isDraggingGizmo = useWorkspaceStore((s) => s.isDraggingGizmo);
  const clearCameraCommand = useWorkspaceStore((s) => s.clearCameraCommand);
  const clearCameraAxisCommand = useWorkspaceStore(
    (s) => s.clearCameraAxisCommand
  );
  const syncCameraPosition = useWorkspaceStore((s) => s.syncCameraPosition);
  const setCameraPoseLive = useWorkspaceStore((s) => s.setCameraPoseLive);
  const setLastCapturedRenderDataUrl = useWorkspaceStore(
    (s) => s.setLastCapturedRenderDataUrl
  );

  const controlsRef = useRef<OrbitControlsImpl>(null);
  const { camera, size, gl, scene } = useThree();

  const savedPoseRef = useRef<{
    position: THREE.Vector3;
    target: THREE.Vector3;
    orthoZoom: number;
  }>({
    position: new THREE.Vector3(4.5, 3.2, 5.5),
    target: new THREE.Vector3(0, 0, 0),
    orthoZoom: 70,
  });
  const prevCameraModeRef = useRef(cameraMode);

  // Keep latest box getters / boxes in refs so cameraCommand effect never
  // re-fires when selection, scene bounds, or panel sizes change.
  const latestStateRef = useRef({
    sceneBoundsBox,
    selectedBoundsBox,
    getSelectedWorldBox,
    getSceneWorldBox,
    cameraMode,
    viewportWidth: size.width,
    viewportHeight: size.height,
  });
  latestStateRef.current = {
    sceneBoundsBox,
    selectedBoundsBox,
    getSelectedWorldBox,
    getSceneWorldBox,
    cameraMode,
    viewportWidth: size.width,
    viewportHeight: size.height,
  };

  const lastHandledSeqRef = useRef<number>(-1);
  const lastHandledAxisSeqRef = useRef<number>(-1);
  const lastHandledGotoSeqRef = useRef<number>(-1);
  const lastHandledCaptureSeqRef = useRef<number>(0);
  const lastSyncedPosRef = useRef<{ x: number; y: number; z: number }>({
    x: 4.5,
    y: 3.2,
    z: 5.5,
  });
  const lastSyncTimestampRef = useRef<number>(0);
  const suppressSyncUntilMsRef = useRef<number>(0);
  const transitionRef = useRef<{
    target: THREE.Vector3;
    position: THREE.Vector3;
    orthoZoom: number | null;
  } | null>(null);

  // Preserve exact camera position, target, and framing scale across projection switches.
  useEffect(() => {
    if (prevCameraModeRef.current === cameraMode) return;
    const prevMode = prevCameraModeRef.current;
    prevCameraModeRef.current = cameraMode;
    transitionRef.current = null;

    const saved = savedPoseRef.current;
    const vh = Math.max(120, latestStateRef.current.viewportHeight || 720);
    const fovDeg = 50;
    const halfTan = Math.tan(THREE.MathUtils.degToRad(fovDeg * 0.5));

    if (cameraMode === "orthographic" && camera instanceof THREE.OrthographicCamera) {
      const dist = Math.max(0.25, saved.position.distanceTo(saved.target));
      const matchedZoom = Math.max(8, Math.min(800, vh / (2 * dist * halfTan)));
      saved.orthoZoom = matchedZoom;
      camera.position.copy(saved.position);
      camera.zoom = matchedZoom;
      camera.lookAt(saved.target);
      camera.updateProjectionMatrix();
    } else if (cameraMode === "perspective" && camera instanceof THREE.PerspectiveCamera && prevMode === "orthographic") {
      const dir = saved.position.clone().sub(saved.target);
      const distLen = dir.length();
      if (distLen > 1e-4) {
        dir.divideScalar(distLen);
      } else {
        dir.set(0.6, 0.45, 0.7).normalize();
      }
      const desiredDist = Math.max(0.6, Math.min(400, vh / (2 * Math.max(8, saved.orthoZoom) * halfTan)));
      saved.position.copy(saved.target).addScaledVector(dir, desiredDist);
      camera.position.copy(saved.position);
      camera.lookAt(saved.target);
      camera.updateProjectionMatrix();
    }

    if (controlsRef.current) {
      controlsRef.current.target.copy(saved.target);
      controlsRef.current.update();
    }
  }, [cameraMode, camera]);

  // Cancel smooth camera transition immediately if user manually interacts.
  useEffect(() => {
    const controls = controlsRef.current;
    if (!controls) return;
    const cancelTransition = () => {
      transitionRef.current = null;
    };
    controls.addEventListener("start", cancelTransition);
    return () => {
      controls.removeEventListener("start", cancelTransition);
    };
  }, [cameraMode]);

  useEffect(() => {
    if (!cameraCommand) return;
    if (cameraCommand.seq === lastHandledSeqRef.current) {
      clearCameraCommand();
      return;
    }
    lastHandledSeqRef.current = cameraCommand.seq;
    const cmdType = cameraCommand.type;
    // Consume immediately so changing selectedBoundsBox / size later NEVER auto-zooms.
    clearCameraCommand();

    const latest = latestStateRef.current;
    const liveSelected =
      latest.getSelectedWorldBox?.() ?? latest.selectedBoundsBox;
    const liveScene = latest.getSceneWorldBox?.() ?? latest.sceneBoundsBox;

    const targetBox =
      cmdType === "focus"
        ? liveSelected && !liveSelected.isEmpty()
          ? liveSelected
          : liveScene
        : liveScene;

    const currentTarget =
      controlsRef.current?.target.clone() ?? new THREE.Vector3(0, 0, 0);
    const fovDeg =
      camera instanceof THREE.PerspectiveCamera ? camera.fov : 50;

    const pose = computeCameraPresetPose({
      commandType: cmdType,
      box: targetBox,
      cameraMode: latest.cameraMode,
      currentPosition: camera.position.clone(),
      currentTarget,
      fovDeg,
      viewportWidth: latest.viewportWidth,
      viewportHeight: latest.viewportHeight,
    });

    transitionRef.current = {
      target: pose.target,
      position: pose.position,
      orthoZoom: pose.orthoZoom,
    };
  }, [cameraCommand, clearCameraCommand, camera]);

  useEffect(() => {
    if (!cameraGotoCommand) return;
    if (cameraGotoCommand.seq === lastHandledGotoSeqRef.current) return;
    lastHandledGotoSeqRef.current = cameraGotoCommand.seq;
    transitionRef.current = {
      position: new THREE.Vector3(
        cameraGotoCommand.position.x,
        cameraGotoCommand.position.y,
        cameraGotoCommand.position.z
      ),
      target: new THREE.Vector3(
        cameraGotoCommand.target.x,
        cameraGotoCommand.target.y,
        cameraGotoCommand.target.z
      ),
      orthoZoom: null,
    };
    if (
      typeof cameraGotoCommand.fov === "number" &&
      camera instanceof THREE.PerspectiveCamera
    ) {
      camera.fov = cameraGotoCommand.fov;
      camera.updateProjectionMatrix();
    }
  }, [cameraGotoCommand, camera]);

  useEffect(() => {
    if (
      viewportCaptureRequestSeq === 0 ||
      viewportCaptureRequestSeq === lastHandledCaptureSeqRef.current
    ) {
      return;
    }
    lastHandledCaptureSeqRef.current = viewportCaptureRequestSeq;
    try {
      gl.render(scene, camera);
      const dataUrl = gl.domElement.toDataURL("image/png");
      setLastCapturedRenderDataUrl(dataUrl);
    } catch {
      setLastCapturedRenderDataUrl(null);
    }
  }, [
    viewportCaptureRequestSeq,
    gl,
    scene,
    camera,
    setLastCapturedRenderDataUrl,
  ]);

  // Apply explicit X/Y/Z axis slide changes cleanly to both camera position and OrbitControls target.
  useEffect(() => {
    if (!cameraAxisCommand) return;
    if (cameraAxisCommand.seq === lastHandledAxisSeqRef.current) {
      clearCameraAxisCommand();
      return;
    }
    lastHandledAxisSeqRef.current = cameraAxisCommand.seq;
    const { x, y, z } = cameraAxisCommand;
    clearCameraAxisCommand();

    transitionRef.current = null;
    suppressSyncUntilMsRef.current = performance.now() + 180;
    const controls = controlsRef.current;

    // Flush any residual OrbitControls damping inertia before translating camera cleanly.
    if (controls) {
      const wasDamping = controls.enableDamping;
      controls.enableDamping = false;
      controls.update();
      controls.enableDamping = wasDamping;
    }

    const currentTarget = controls?.target ?? savedPoseRef.current.target;
    let nextPos = {
      x: camera.position.x,
      y: camera.position.y,
      z: camera.position.z,
    };
    let nextTarget = {
      x: currentTarget.x,
      y: currentTarget.y,
      z: currentTarget.z,
    };

    for (const [axis, nextVal] of [
      ["x", x],
      ["y", y],
      ["z", z],
    ] as const) {
      if (typeof nextVal === "number" && Number.isFinite(nextVal)) {
        const step = translateCameraAlongAxis(nextPos, nextTarget, axis, nextVal);
        nextPos = step.position;
        nextTarget = step.target;
      }
    }

    camera.position.set(nextPos.x, nextPos.y, nextPos.z);
    savedPoseRef.current.position.copy(camera.position);
    savedPoseRef.current.target.set(nextTarget.x, nextTarget.y, nextTarget.z);

    if (controls) {
      const wasDamping = controls.enableDamping;
      controls.enableDamping = false;
      controls.target.copy(savedPoseRef.current.target);
      controls.update();
      controls.enableDamping = wasDamping;
    } else {
      camera.lookAt(savedPoseRef.current.target);
    }
    camera.updateProjectionMatrix();

    lastSyncedPosRef.current = {
      x: Number(camera.position.x.toFixed(2)),
      y: Number(camera.position.y.toFixed(2)),
      z: Number(camera.position.z.toFixed(2)),
    };
  }, [cameraAxisCommand, clearCameraAxisCommand, camera]);

  useFrame((state, delta) => {
    const controls = controlsRef.current;
    const goal = transitionRef.current;
    if (!controls) return;

    const syncLivePosition = (force: boolean) => {
      if (!force && performance.now() < suppressSyncUntilMsRef.current) return;
      const rx = Number(camera.position.x.toFixed(2));
      const ry = Number(camera.position.y.toFixed(2));
      const rz = Number(camera.position.z.toFixed(2));
      const prev = lastSyncedPosRef.current;
      const moved =
        Math.abs(prev.x - rx) >= 0.02 ||
        Math.abs(prev.y - ry) >= 0.02 ||
        Math.abs(prev.z - rz) >= 0.02;
      if (!moved) return;
      const nowMs = state.clock.elapsedTime * 1000;
      if (!force && nowMs - lastSyncTimestampRef.current < 60) return;
      lastSyncTimestampRef.current = nowMs;
      lastSyncedPosRef.current = { x: rx, y: ry, z: rz };
      syncCameraPosition({ x: rx, y: ry, z: rz });
    };

    if (!goal) {
      savedPoseRef.current.position.copy(camera.position);
      savedPoseRef.current.target.copy(controls.target);
      if (camera instanceof THREE.OrthographicCamera) {
        savedPoseRef.current.orthoZoom = camera.zoom;
      }
      syncLivePosition(false);
      return;
    }

    const dt = Math.min(0.05, Math.max(0.001, delta));
    const alpha = 1 - Math.exp(-dt * 14);

    camera.position.lerp(goal.position, alpha);
    controls.target.lerp(goal.target, alpha);

    let zoomSettled = true;
    if (
      goal.orthoZoom !== null &&
      camera instanceof THREE.OrthographicCamera
    ) {
      camera.zoom = THREE.MathUtils.lerp(camera.zoom, goal.orthoZoom, alpha);
      camera.updateProjectionMatrix();
      if (Math.abs(camera.zoom - goal.orthoZoom) > 0.25) {
        zoomSettled = false;
      }
    }

    controls.update();
    savedPoseRef.current.position.copy(camera.position);
    savedPoseRef.current.target.copy(controls.target);
    if (camera instanceof THREE.OrthographicCamera) {
      savedPoseRef.current.orthoZoom = camera.zoom;
    }

    const posDist = camera.position.distanceTo(goal.position);
    const tgtDist = controls.target.distanceTo(goal.target);
    if (posDist < 0.008 && tgtDist < 0.008 && zoomSettled) {
      camera.position.copy(goal.position);
      controls.target.copy(goal.target);
      if (
        goal.orthoZoom !== null &&
        camera instanceof THREE.OrthographicCamera
      ) {
        camera.zoom = goal.orthoZoom;
        camera.updateProjectionMatrix();
      }
      controls.update();
      savedPoseRef.current.position.copy(camera.position);
      savedPoseRef.current.target.copy(controls.target);
      transitionRef.current = null;
      syncLivePosition(true);
    } else {
      syncLivePosition(false);
    }
  });

  const mouseButtons =
    activeTool === "pan"
      ? {
          LEFT: THREE.MOUSE.PAN,
          MIDDLE: THREE.MOUSE.DOLLY,
          RIGHT: THREE.MOUSE.ROTATE,
        }
      : {
          LEFT: THREE.MOUSE.ROTATE,
          MIDDLE: THREE.MOUSE.DOLLY,
          RIGHT: THREE.MOUSE.PAN,
        };

  return (
    <>
      {cameraMode === "perspective" ? (
        <PerspectiveCamera
          makeDefault
          position={INITIAL_CAMERA_POS}
          fov={50}
          near={0.01}
          far={2000}
        />
      ) : (
        <OrthographicCamera
          makeDefault
          position={INITIAL_CAMERA_POS}
          zoom={70}
          near={-1000}
          far={2000}
        />
      )}
      <OrbitControls
        ref={controlsRef}
        makeDefault
        enabled={
          !isDraggingGizmo &&
          activeTool !== "box" &&
          activeTool !== "lasso" &&
          activeTool !== "crop"
        }
        enableDamping
        dampingFactor={0.08}
        screenSpacePanning
        mouseButtons={mouseButtons}
        onEnd={() => {
          const ctrl = controlsRef.current;
          setCameraPoseLive({
            position: {
              x: Number(camera.position.x.toFixed(3)),
              y: Number(camera.position.y.toFixed(3)),
              z: Number(camera.position.z.toFixed(3)),
            },
            target: ctrl
              ? {
                  x: Number(ctrl.target.x.toFixed(3)),
                  y: Number(ctrl.target.y.toFixed(3)),
                  z: Number(ctrl.target.z.toFixed(3)),
                }
              : { x: 0, y: 0, z: 0 },
            fov: camera instanceof THREE.PerspectiveCamera ? camera.fov : 50,
          });
        }}
      />
    </>
  );
}
