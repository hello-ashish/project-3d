"use client";

import { useEffect, useRef } from "react";
import { OrthographicCamera, PerspectiveCamera, OrbitControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { useWorkspaceStore } from "@/stores/workspace-store";
import {
  computeCameraPresetPose,
  type CameraPresetPose,
} from "./camera-framing-math";

export { computeCameraPresetPose, type CameraPresetPose };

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
  const {
    cameraMode,
    cameraCommand,
    activeTool,
    isDraggingGizmo,
    clearCameraCommand,
  } = useWorkspaceStore();

  const controlsRef = useRef<OrbitControlsImpl>(null);
  const { camera, size } = useThree();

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

  useFrame((_, delta) => {
    const controls = controlsRef.current;
    const goal = transitionRef.current;
    if (!controls) return;

    if (!goal) {
      savedPoseRef.current.position.copy(camera.position);
      savedPoseRef.current.target.copy(controls.target);
      if (camera instanceof THREE.OrthographicCamera) {
        savedPoseRef.current.orthoZoom = camera.zoom;
      }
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
          position={[4.5, 3.2, 5.5]}
          fov={50}
          near={0.01}
          far={2000}
        />
      ) : (
        <OrthographicCamera
          makeDefault
          position={[4.5, 3.2, 5.5]}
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
      />
    </>
  );
}
