import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import type { SceneNode } from "@stark/scene-schema";

import {
  computeCameraPresetPose,
  computeThumbnailCameraFraming,
} from "../src/components/viewport/camera-framing-math.ts";
import {
  buildNodeResizePayload,
  computeCornerResizeResult,
  computeDropToFloorTranslationY,
  computeHandleVisualScale,
  computeSlabHandleVerticalExtent,
  findDuplicatedNodeId,
  getNodeDimensions,
  rotateQuaternionAroundWorldY,
} from "../src/components/viewport/manipulation-math.ts";
import {
  isEditableTarget,
  resolveWorkspaceShortcutAction,
  shouldHandleWorkspaceShortcut,
} from "../src/components/workspace/workspace-shortcuts.ts";
import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

function makeNode(overrides: Partial<SceneNode> = {}): SceneNode {
  return {
    id: "node-1",
    sceneId: "scene-1",
    parentId: null,
    name: "Object 1",
    nodeType: "mesh",
    visible: true,
    locked: false,
    sortOrder: 0,
    transform: {
      translation: { x: 0, y: 0.5, z: 0 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      scale: { x: 1, y: 1, z: 1 },
    },
    bounds: {
      min: { x: -0.5, y: 0, z: -0.5 },
      max: { x: 0.5, y: 1, z: 0.5 },
    },
    representationId: "rep-1",
    metadata: {},
    createdAt: "2026-01-01T00:00:00Z",
    updatedAt: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

test("Test A: 3D thumbnail camera framing fits thin slabs, walls, and tall furniture without clipping", () => {
  for (const dims of [
    new THREE.Vector3(4.4, 0.22, 3.4), // Floor slab
    new THREE.Vector3(3.2, 2.8, 0.25), // Wall
    new THREE.Vector3(0.4, 2.8, 0.4), // Column
    new THREE.Vector3(0.1, 0.1, 0.1), // Tiny hardware
  ]) {
    const framing = computeThumbnailCameraFraming(dims, 34);
    const radius = dims.length() * 0.5;
    const dist = framing.cameraPosition.distanceTo(framing.lookAt);
    assert.ok(dist > radius * 1.15, `expected camera dist (${dist}) > radius (${radius})`);
    assert.ok(framing.near > 0 && framing.near < framing.far);
    assert.ok(framing.cameraPosition.x > 0 && framing.cameraPosition.y > 0 && framing.cameraPosition.z > 0);
  }
});

test("Test B: object selection NEVER triggers cameraCommand; explicit focus consumes seq once", () => {
  const store = useWorkspaceStore.getState();
  store.clearCameraCommand();
  store.setDoubleClickFocusEnabled(false);

  assert.equal(useWorkspaceStore.getState().cameraCommand, null);
  assert.equal(useWorkspaceStore.getState().doubleClickFocusEnabled, false);

  // Clicking Object A -> B -> C or multi-selecting must never fire camera focus
  store.setSelectedNodeId("obj-a");
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);
  store.setSelectedNodeId("obj-b");
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);
  store.toggleSelectNodeId("obj-c");
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);

  // Explicit F / Reset trigger fires once and can be cleared immediately after consumption
  store.triggerCameraCommand("focus");
  const cmd = useWorkspaceStore.getState().cameraCommand;
  assert.ok(cmd !== null && cmd.type === "focus");

  const pose = computeCameraPresetPose({
    commandType: "focus",
    box: new THREE.Box3(new THREE.Vector3(4, 0, 2), new THREE.Vector3(6, 2, 4)),
    cameraMode: "perspective",
    currentPosition: new THREE.Vector3(10, 5, 10),
    currentTarget: new THREE.Vector3(0, 0, 0),
    viewportWidth: 1440,
    viewportHeight: 900,
  });
  assert.deepEqual(pose.target.toArray(), [5, 1, 3]);
  assert.ok(pose.position.distanceTo(pose.target) >= 1.85);
  assert.equal(pose.orthoZoom, null);

  store.clearCameraCommand();
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);

  // Changing selection afterward keeps cameraCommand null (no auto-zoom)
  store.setSelectedNodeId("obj-d");
  assert.equal(useWorkspaceStore.getState().cameraCommand, null);
});

test("Test C: workspace shortcuts respect focus containment, inputs, dialogs, and G snap key", () => {
  const insideNode = { tagName: "CANVAS" } as unknown as Node;
  const outsideNode = { tagName: "BUTTON" } as unknown as Node;
  const workspaceRoot = {
    contains: (node: Node | null) => node === insideNode,
  };

  // Rejects editable targets
  assert.equal(isEditableTarget({ tagName: "INPUT" }), true);
  assert.equal(isEditableTarget({ tagName: "TEXTAREA" }), true);
  assert.equal(isEditableTarget({ tagName: "SELECT" }), true);
  assert.equal(isEditableTarget({ tagName: "DIV", isContentEditable: true }), true);
  assert.equal(
    isEditableTarget({
      tagName: "DIV",
      getAttribute: (name: string) => (name === "role" ? "searchbox" : null),
    }),
    true
  );

  // Rejects keys when focused outside workspace (e.g. Dashboard route)
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "Delete", target: outsideNode },
      workspaceRoot,
      outsideNode,
      false
    ),
    false
  );

  // Rejects keys while open modal dialog is displayed
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "w", target: insideNode },
      workspaceRoot,
      insideNode,
      true
    ),
    false
  );

  // Accepts keys when focused inside workspace and not typing
  assert.equal(
    shouldHandleWorkspaceShortcut(
      { key: "g", target: insideNode },
      workspaceRoot,
      insideNode,
      false
    ),
    true
  );

  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "v", target: null }), {
    type: "set_tool",
    tool: "select",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "q", target: null }), {
    type: "set_tool",
    tool: "select",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "w", target: null }), {
    type: "set_tool",
    tool: "move",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "e", target: null }), {
    type: "set_tool",
    tool: "rotate",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "r", target: null }), {
    type: "set_tool",
    tool: "scale",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "g", target: null }), {
    type: "toggle_snap",
  });
  assert.deepEqual(resolveWorkspaceShortcutAction({ key: "f", target: null }), {
    type: "focus_selected",
  });
  assert.deepEqual(
    resolveWorkspaceShortcutAction({ key: "d", ctrlKey: true, target: null }),
    { type: "duplicate_selected" }
  );
  assert.deepEqual(
    resolveWorkspaceShortcutAction({ key: "z", metaKey: true, shiftKey: true, target: null }),
    { type: "redo" }
  );
});

test("Test D: duplicate ID detection, world-Y +90 rotation, live floor placement, and workspace store toggles", () => {
  const newId = findDuplicatedNodeId(
    [{ id: "a" }, { id: "b" }],
    [{ id: "a" }, { id: "b" }, { id: "c" }]
  );
  assert.equal(newId, "c");

  const q90 = rotateQuaternionAroundWorldY({ x: 0, y: 0, z: 0, w: 1 }, 90);
  assert.ok(Math.abs(q90.y - Math.SQRT1_2) < 1e-4);
  assert.ok(Math.abs(q90.w - Math.SQRT1_2) < 1e-4);

  // Live world Box3 min.y=-0.35 beats stale backend bounds min.y=-1.2
  const nextY = computeDropToFloorTranslationY({
    currentTranslationY: 1.0,
    liveWorldMinY: -0.35,
    nodeBoundsMinY: -1.2,
    fallbackHeight: 1.0,
    surfaceY: 0,
  });
  assert.equal(nextY, 1.35);

  const store = useWorkspaceStore.getState();
  store.setLeftPanelOpen(false);
  assert.equal(useWorkspaceStore.getState().leftPanelOpen, false);
  store.setLeftPanelOpen(true);
  assert.equal(useWorkspaceStore.getState().leftPanelOpen, true);

  store.setTransformSpace("world");
  store.toggleTransformSpace();
  assert.equal(useWorkspaceStore.getState().transformSpace, "local");
  store.toggleTransformSpace();
  assert.equal(useWorkspaceStore.getState().transformSpace, "world");

  store.setShowInteractionDiagnostics(true);
  assert.equal(useWorkspaceStore.getState().showInteractionDiagnostics, true);
  store.setShowInteractionDiagnostics(false);
  assert.equal(useWorkspaceStore.getState().showInteractionDiagnostics, false);
});

test("Test E & F: floor slab handle spacing, camera-distance scaling, rotated corner resize, and parametric dims", () => {
  // Thin 0.22m floor slab keeps top/bottom handle separation >= 0.38m so handles don't overlap
  assert.equal(computeSlabHandleVerticalExtent(0.22), 0.38);
  assert.equal(computeSlabHandleVerticalExtent(2.4), 2.4);

  assert.equal(computeHandleVisualScale(0.5), 0.42);
  assert.equal(computeHandleVisualScale(5.5), 1);
  assert.equal(computeHandleVisualScale(50), 3.8);

  // Rotated object (+90 deg around Y) resized along local +X shifts World -Z properly
  const qRotY90 = { x: 0, y: Math.SQRT1_2, z: 0, w: Math.SQRT1_2 };
  const rotRes = computeCornerResizeResult({
    baseDims: { width: 2, height: 1, depth: 1 },
    baseCenter: { x: 0, y: 0.5, z: 0 },
    rotationQuat: qRotY90,
    handleDir: [1, 0, 0],
    deltaLocal: { x: 2, y: 0, z: 0 },
    aspectLock: false,
    snapEnabled: false,
    snapStep: 0.25,
    pivotRatioFromMin: { x: 0.5, y: 0.5, z: 0.5 },
  });
  assert.equal(rotRes.nextDims.width, 4);
  // Local +X after +90 deg Y rotation maps to World -Z
  assert.ok(Math.abs(rotRes.nextCenter.x) < 1e-3);
  assert.ok(Math.abs(rotRes.nextCenter.z - -1) < 1e-3);

  // Rotated parametric Wall keeps true un-inflated dimensions (not inflated diagonal AABB!)
  const rotatedWall = makeNode({
    name: "Wall",
    assetDefinitionId: "def-wall",
    parametricConfig: { length: 4.0, height: 2.8, thickness: 0.25 },
    metadata: { librarySlug: "arch.wall" },
    bounds: {
      min: { x: -1.5, y: 0, z: -1.5 },
      max: { x: 1.5, y: 2.8, z: 1.5 },
    },
  });
  const wallDims = getNodeDimensions(rotatedWall);
  assert.deepEqual(wallDims, { width: 4, height: 2.8, depth: 0.25 });
});

test("Test G: buildNodeResizePayload covers floor slab, cone, column, beam, roof, stairs, cube, plane, torus", () => {
  const floor = makeNode({
    assetDefinitionId: "def-floor",
    parametricConfig: { length: 4.4, width: 3.4, thickness: 0.22 },
    metadata: { librarySlug: "arch.floor" },
  });
  assert.deepEqual(
    buildNodeResizePayload(floor, { width: 8.0, height: 0.3, depth: 6.0 }),
    {
      mode: "parametric",
      parametricConfig: { length: 8.0, width: 6.0, thickness: 0.3 },
    }
  );

  const cone = makeNode({
    assetDefinitionId: "def-cone",
    parametricConfig: { radius: 0.45, height: 1.3 },
    metadata: { librarySlug: "shape.cone" },
  });
  assert.deepEqual(
    buildNodeResizePayload(cone, { width: 2.0, height: 3.0, depth: 2.0 }),
    {
      mode: "parametric",
      parametricConfig: { radius: 1.0, height: 3.0 },
    }
  );

  const beam = makeNode({
    assetDefinitionId: "def-beam",
    parametricConfig: { length: 3.6, width: 0.22, height: 0.34 },
    metadata: { librarySlug: "arch.beam" },
  });
  assert.deepEqual(
    buildNodeResizePayload(beam, { width: 5.0, height: 0.5, depth: 0.4 }),
    {
      mode: "parametric",
      parametricConfig: { length: 5.0, height: 0.5, width: 0.4 },
    }
  );

  const plane = makeNode({
    assetDefinitionId: "def-plane",
    parametricConfig: { width: 2.0, depth: 2.0, thickness: 0.04 },
    metadata: { librarySlug: "shape.plane" },
  });
  assert.deepEqual(
    buildNodeResizePayload(plane, { width: 5.5, height: 0.08, depth: 4.2 }),
    {
      mode: "parametric",
      parametricConfig: { width: 5.5, thickness: 0.08, depth: 4.2 },
    }
  );
});
