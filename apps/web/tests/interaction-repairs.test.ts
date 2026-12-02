import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import {
  computeCameraPresetPose,
  computeCameraSliderRange,
  computeThumbnailCameraFraming,
  translateCameraAlongAxis,
} from "../src/components/viewport/camera-framing-math.ts";
import {
  computeCornerResizeResult,
  computeResizeHandlePlacement,
} from "../src/components/viewport/manipulation-math.ts";
import {
  resolveWorkspaceShortcutAction,
  shouldHandleWorkspaceShortcut,
  type ShortcutEventLike,
  type WorkspaceRootLike,
} from "../src/components/workspace/workspace-shortcuts.ts";
import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

function makeNodeTarget(overrides: {
  tagName?: string;
  role?: string;
  insideRoot?: boolean;
  insideModal?: boolean;
  insideMenu?: boolean;
} = {}) {
  const {
    tagName = "DIV",
    role,
    insideRoot = true,
    insideModal = false,
    insideMenu = false,
  } = overrides;
  return {
    node: { tagName, role, insideRoot },
    target: {
      tagName,
      isContentEditable: false,
      getAttribute: (attr: string) => (attr === "role" ? role ?? null : null),
      closest: (selector: string) => {
        if (selector.includes("role='dialog'") && insideModal) return {};
        if (selector.includes("role='menu'") && insideMenu) return {};
        if (tagName === "INPUT" || tagName === "TEXTAREA" || tagName === "SELECT") {
          return selector.toLowerCase().includes(tagName.toLowerCase()) ? {} : null;
        }
        return null;
      },
    },
  };
}

test("Test 5/6: thin-slab resize handles align strictly to geometry bounds with non-overlapping hit colliders", () => {
  const slabDims = { width: 4.4, height: 0.22, depth: 3.4 };
  const topCorner = computeResizeHandlePlacement(slabDims, [1, 1, 1]);
  const bottomCorner = computeResizeHandlePlacement(slabDims, [1, -1, 1]);

  // Visual handles must sit strictly on +/- half-height (0.11m), never displaced vertically off the slab
  assert.equal(topCorner.visualPosition[0], 2.2);
  assert.equal(topCorner.visualPosition[1], 0.11);
  assert.equal(topCorner.visualPosition[2], 1.7);
  assert.equal(bottomCorner.visualPosition[1], -0.11);

  // Invisible hit colliders on top (+Y) and bottom (-Y) must stay vertically separated
  const topColliderMinY =
    topCorner.visualPosition[1] +
    topCorner.colliderLocalOffset[1] -
    topCorner.colliderSize[1] * 0.5;
  const bottomColliderMaxY =
    bottomCorner.visualPosition[1] +
    bottomCorner.colliderLocalOffset[1] +
    bottomCorner.colliderSize[1] * 0.5;
  assert.ok(
    topColliderMinY > bottomColliderMaxY,
    `Top collider bottom (${topColliderMinY}) must stay strictly above bottom collider top (${bottomColliderMaxY})`
  );
});

test("Test 4: workspace shortcuts ignore repeat keys, open menus/dialogs, editable controls, and outside focus", () => {
  const insideSet = new Set<unknown>();
  const root: WorkspaceRootLike = { contains: (n) => insideSet.has(n) };

  const canvasTarget = makeNodeTarget({ tagName: "CANVAS", insideRoot: true });
  insideSet.add(canvasTarget.target);

  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "r", target: canvasTarget.target as unknown as EventTarget },
      root,
      canvasTarget.target,
      false
    ),
    true
  );

  // Key repeat must be suppressed to avoid destructive delete/duplicate/tool loops
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "Delete", repeat: true, target: canvasTarget.target as unknown as EventTarget },
      root,
      canvasTarget.target,
      false
    ),
    false
  );

  // Open popup menu blocks viewport hotkeys
  const menuBtn = makeNodeTarget({ tagName: "BUTTON", insideMenu: true });
  insideSet.add(menuBtn.target);
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "f", target: menuBtn.target as unknown as EventTarget },
      root,
      menuBtn.target,
      false
    ),
    false
  );

  // Typing in searchbox/textarea ignores W/E/R/F and Ctrl+K inside workspace shortcut handler
  const searchBox = makeNodeTarget({ tagName: "INPUT", role: "searchbox" });
  insideSet.add(searchBox.target);
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "k", ctrlKey: true, target: searchBox.target as unknown as EventTarget },
      root,
      searchBox.target,
      false
    ),
    false
  );

  // Outside workspace target is rejected
  const outsideBtn = makeNodeTarget({ tagName: "BUTTON", insideRoot: false });
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "w", target: outsideBtn.target as unknown as EventTarget },
      root,
      outsideBtn.target,
      false
    ),
    false
  );

  assert.deepEqual(
    resolveWorkspaceShortcutAction({ key: "k", metaKey: true, target: null } as ShortcutEventLike),
    { type: "toggle_command_palette" }
  );
});

test("Test 2 & 3: thumbnail framing and Persp/Ortho focus computation keep objects non-clipped and selection leaves camera idle", () => {
  const store = useWorkspaceStore.getState();
  const initialSeq = store.cameraCommand?.seq ?? 0;

  store.setSelectedNodeId("node-a");
  store.setSelectedNodeId("node-b");
  store.setSelectedNodeId("node-c");
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);

  store.triggerCameraCommand("focus");
  const cmd = useWorkspaceStore.getState().cameraCommand;
  assert.ok(cmd && cmd.type === "focus" && cmd.seq > initialSeq);
  store.clearCameraCommand();

  const slabThumb = computeThumbnailCameraFraming(
    new THREE.Vector3(4.4, 0.22, 3.4),
    34
  );
  assert.ok(slabThumb.cameraPosition.length() > 3.5);
  assert.ok(slabThumb.near > 0 && slabThumb.far > slabThumb.near);

  // Verify corner resize keeps opposite floor corner stationary on rotated wall (30 deg around Y)
  // Geometric bounding center is always at ratio 0.5 across [min, max]; arbitrary node origin
  // offset is handled via `nextWorldPos = nextWorldCenter - scaledCenterOffsetWorld`.
  const rad30 = (30 * Math.PI) / 180;
  const q30 = { x: 0, y: Math.sin(rad30 / 2), z: 0, w: Math.cos(rad30 / 2) };
  const resized = computeCornerResizeResult({
    baseDims: { width: 3.2, height: 2.8, depth: 0.3 },
    baseCenter: { x: 0, y: 1.4, z: 0 },
    rotationQuat: q30,
    handleDir: [1, 1, 1],
    deltaLocal: { x: 0.8, y: 0.4, z: 0 },
    aspectLock: false,
    snapEnabled: false,
    snapStep: 0.1,
    pivotRatioFromMin: { x: 0.5, y: 0.5, z: 0.5 },
  });
  assert.ok(Math.abs(resized.nextDims.width - 4.0) < 1e-4);
  assert.ok(Math.abs(resized.nextDims.height - 3.2) < 1e-4);
  assert.ok(Math.abs(resized.nextCenter.y - 1.6) < 1e-4);
  // Check bottom-origin pivot stays grounded at y=0
  const scaledCenterOffsetY = 1.4 * resized.scaleMultiplier.y;
  assert.ok(Math.abs(resized.nextCenter.y - scaledCenterOffsetY - 0) < 1e-4);

  const orthoPose = computeCameraPresetPose({
    commandType: "focus",
    box: new THREE.Box3(
      new THREE.Vector3(-2.2, 0, -1.7),
      new THREE.Vector3(2.2, 0.22, 1.7)
    ),
    cameraMode: "orthographic",
    currentPosition: new THREE.Vector3(5, 4, 6),
    currentTarget: new THREE.Vector3(0, 0, 0),
    fovDeg: 50,
    viewportWidth: 1280,
    viewportHeight: 720,
  });
  assert.ok(orthoPose.orthoZoom !== null && orthoPose.orthoZoom > 10);
});

test("Camera X/Y/Z axis sliders translate position and target equally and sync store cleanly", () => {
  const stepX = translateCameraAlongAxis(
    { x: 4.5, y: 3.2, z: 5.5 },
    { x: 0, y: 0, z: 0 },
    "x",
    7.5
  );
  assert.deepEqual(stepX.position, { x: 7.5, y: 3.2, z: 5.5 });
  assert.deepEqual(stepX.target, { x: 3, y: 0, z: 0 });

  const stepY = translateCameraAlongAxis(stepX.position, stepX.target, "y", 6.2);
  assert.deepEqual(stepY.position, { x: 7.5, y: 6.2, z: 5.5 });
  assert.deepEqual(stepY.target, { x: 3, y: 3, z: 0 });

  const stepZ = translateCameraAlongAxis(stepY.position, stepY.target, "z", -2.5);
  assert.deepEqual(stepZ.position, { x: 7.5, y: 6.2, z: -2.5 });
  assert.deepEqual(stepZ.target, { x: 3, y: 3, z: -8 });

  assert.deepEqual(computeCameraSliderRange(4.5), [-20, 20]);
  assert.deepEqual(computeCameraSliderRange(24), [-30, 30]);

  const store = useWorkspaceStore.getState();
  store.setCameraAxisPosition("x", 9.25);
  const afterX = useWorkspaceStore.getState();
  assert.equal(afterX.cameraPosition.x, 9.25);
  assert.equal(afterX.cameraAxisCommand?.x, 9.25);
  store.setCameraAxisPosition("y", 6.0);
  const afterY = useWorkspaceStore.getState();
  assert.equal(afterY.cameraAxisCommand?.x, 9.25);
  assert.equal(afterY.cameraAxisCommand?.y, 6.0);
  store.clearCameraAxisCommand();

  store.syncCameraPosition({ x: 1.5, y: 2.5, z: 3.5 });
  assert.deepEqual(useWorkspaceStore.getState().cameraPosition, {
    x: 1.5,
    y: 2.5,
    z: 3.5,
  });
});
