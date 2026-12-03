import assert from "node:assert/strict";
import test from "node:test";
import type { SceneNode } from "@stark/scene-schema";

import {
  buildNodeResizePayload,
  computeAlignmentSnapXZ,
  computeCornerResizeResult,
  computeGroundContactCenterY,
  computeNodePivotProfile,
  computeVisibleToolbarActions,
  isParametricNode,
  snapLinearValue,
  snapRotationDegrees,
} from "../src/components/viewport/manipulation-math.ts";

function makeNode(overrides: Partial<SceneNode> = {}): SceneNode {
  return {
    id: "node-1",
    sceneId: "scene-1",
    parentId: null,
    name: "Cube 1",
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

test("responsive toolbar layout collapses tools smoothly into More across viewport widths", () => {
  for (const w of [1920, 1600, 1440, 1366, 1280]) {
    const layout = computeVisibleToolbarActions(w);
    assert.deepEqual(layout.overflowIds, []);
    assert.ok(layout.inlineIds.includes("undo"));
    assert.ok(layout.inlineIds.includes("redo"));
    assert.ok(layout.inlineIds.includes("select"));
    assert.ok(layout.inlineIds.includes("add"));
    assert.ok(layout.inlineIds.includes("move"));
    assert.ok(layout.inlineIds.includes("rotate"));
    assert.ok(layout.inlineIds.includes("scale"));
    assert.ok(layout.inlineIds.includes("view"));
    assert.ok(layout.inlineIds.includes("more"));
  }

  const medium = computeVisibleToolbarActions(1024);
  assert.ok(medium.inlineIds.includes("rotate"));
  assert.ok(medium.overflowIds.includes("snap"));
  assert.ok(medium.overflowIds.includes("grid"));
  assert.ok(medium.overflowIds.includes("view"));

  const narrow = computeVisibleToolbarActions(820);
  assert.ok(!narrow.inlineIds.includes("rotate"));
  assert.ok(narrow.overflowIds.includes("rotate"));
  assert.ok(narrow.overflowIds.includes("scale"));
});

test("linear and rotational snap math handles 0, 5, 15, 45, 90 degree increments", () => {
  assert.equal(snapLinearValue(1.37, 0.25, true), 1.25);
  assert.equal(snapLinearValue(1.37, 0.25, false), 1.37);

  assert.equal(snapRotationDegrees(17, 15, true), 15);
  assert.equal(snapRotationDegrees(23, 45, true), 45);
  assert.equal(snapRotationDegrees(72, 90, true), 90);
  assert.equal(snapRotationDegrees(37, 5, true), 35);
  assert.equal(snapRotationDegrees(37, 0, true), 37);
  assert.equal(snapRotationDegrees(37, 15, false), 37);
});

test("parametric vs static node resize payload routing updates real geometry parameters vs scale", () => {
  const wall = makeNode({
    name: "Exterior Wall",
    assetDefinitionId: "asset-wall",
    parametricConfig: { length: 4.0, height: 2.8, thickness: 0.24 },
    metadata: { librarySlug: "arch.wall" },
    bounds: { min: { x: -2, y: 0, z: -0.12 }, max: { x: 2, y: 2.8, z: 0.12 } },
  });
  assert.equal(isParametricNode(wall), true);
  const wallPayload = buildNodeResizePayload(wall, {
    width: 6.5,
    height: 3.1,
    depth: 0.3,
  });
  assert.equal(wallPayload.mode, "parametric");
  if (wallPayload.mode === "parametric") {
    assert.deepEqual(wallPayload.parametricConfig, {
      length: 6.5,
      height: 3.1,
      thickness: 0.3,
    });
  }

  const staticSofa = makeNode({
    name: "Imported Sofa",
    assetDefinitionId: null,
    parametricConfig: null,
    bounds: { min: { x: -1, y: 0, z: -0.5 }, max: { x: 1, y: 1, z: 0.5 } },
  });
  assert.equal(isParametricNode(staticSofa), false);
  const sofaPayload = buildNodeResizePayload(
    staticSofa,
    { width: 4, height: 1.5, depth: 1 },
    { x: 1, y: 0.75, z: 2 }
  );
  assert.equal(sofaPayload.mode, "scale");
  if (sofaPayload.mode === "scale") {
    assert.equal(sofaPayload.scale.x, 2);
    assert.equal(sofaPayload.scale.y, 1.5);
    assert.equal(sofaPayload.scale.z, 1);
    assert.deepEqual(sofaPayload.translation, { x: 1, y: 0.75, z: 2 });
  }
});

test("corner resize keeps opposite corner anchored on floor for both centered and bottom-origin meshes", () => {
  // Centered 1x1x1 cube sitting at y=0.5 (floor minY=0)
  const centeredCube = makeNode();
  const centeredProfile = computeNodePivotProfile(centeredCube);
  assert.ok(Math.abs(centeredProfile.pivotRatioFromMin.y - 0.5) < 0.01);

  // Dragging top (+y) handle upward by +1m should double height to 2m and raise center from 0.5 to 1.0 (bottom stays at 0)
  const upCentered = computeCornerResizeResult({
    baseDims: centeredProfile.dims,
    baseCenter: { x: 0, y: 0.5, z: 0 },
    handleDir: [0, 1, 0],
    deltaLocal: { x: 0, y: 1.0, z: 0 },
    aspectLock: false,
    snapEnabled: false,
    snapStep: 0.25,
    pivotRatioFromMin: centeredProfile.pivotRatioFromMin,
  });
  assert.equal(upCentered.nextDims.height, 2);
  assert.equal(upCentered.nextCenter.y, 1.0);
  // minY = centerY - height/2 = 1.0 - 1.0 = 0
  assert.equal(upCentered.nextCenter.y - upCentered.nextDims.height * 0.5, 0);

  // Bottom-origin custom mesh (translation y=0, bounds minY=0, maxY=1)
  const bottomOriginNode = makeNode({
    transform: {
      translation: { x: 0, y: 0, z: 0 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      scale: { x: 1, y: 1, z: 1 },
    },
    bounds: { min: { x: -0.5, y: 0, z: -0.5 }, max: { x: 0.5, y: 1, z: 0.5 } },
  });
  const bottomProfile = computeNodePivotProfile(bottomOriginNode);
  assert.ok(Math.abs(bottomProfile.pivotRatioFromMin.y - 0.0) < 0.01);

  const upBottomOrigin = computeCornerResizeResult({
    baseDims: bottomProfile.dims,
    baseCenter: { x: 0, y: 0, z: 0 },
    handleDir: [0, 1, 0],
    deltaLocal: { x: 0, y: 1.0, z: 0 },
    aspectLock: false,
    snapEnabled: false,
    snapStep: 0.25,
    pivotRatioFromMin: bottomProfile.pivotRatioFromMin,
  });
  assert.equal(upBottomOrigin.nextDims.height, 2);
  assert.equal(upBottomOrigin.nextCenter.y, 0);

  // Proportional aspect lock
  const locked = computeCornerResizeResult({
    baseDims: { width: 2, height: 1, depth: 1 },
    baseCenter: { x: 0, y: 0.5, z: 0 },
    handleDir: [1, 1, 1],
    deltaLocal: { x: 2, y: 2, z: 2 },
    aspectLock: true,
    snapEnabled: false,
    snapStep: 0.25,
  });
  assert.ok(Math.abs(locked.nextDims.width / locked.nextDims.height - 2) < 0.01);
  assert.ok(Math.abs(locked.nextDims.height - locked.nextDims.depth) < 0.01);
});

test("ground contact placement and XZ alignment snapping compute exact floor positions and guides", () => {
  assert.equal(computeGroundContactCenterY(-0.6, 1.2, 0), 0.6);
  assert.equal(computeGroundContactCenterY(0, 1.8, 0), 0);
  assert.equal(computeGroundContactCenterY(null, 2.4, 1.0), 2.2);

  const otherNodes = [
    makeNode({
      id: "chair-1",
      name: "Oak Chair",
      transform: {
        translation: { x: 2.0, y: 0.4, z: -3.0 },
        rotation: { x: 0, y: 0, z: 0, w: 1 },
        scale: { x: 1, y: 1, z: 1 },
      },
    }),
    makeNode({
      id: "hidden-1",
      name: "Hidden Table",
      visible: false,
      transform: {
        translation: { x: 2.05, y: 0.4, z: -3.05 },
        rotation: { x: 0, y: 0, z: 0, w: 1 },
        scale: { x: 1, y: 1, z: 1 },
      },
    }),
  ];

  const snapped = computeAlignmentSnapXZ(2.08, -2.92, 0.4, otherNodes, "dragging-node", 0.16);
  assert.equal(snapped.x, 2.0);
  assert.equal(snapped.z, -3.0);
  assert.equal(snapped.snappedTargetX, "Oak Chair");
  assert.equal(snapped.snappedTargetZ, "Oak Chair");
  assert.equal(snapped.guides.length, 2);

  // Edge flush snap (1.0m wide object touching right edge of 1.0m wide Oak Chair at x=2.0 -> flush center = 3.0)
  const flushSnap = computeAlignmentSnapXZ(
    3.09,
    0.0,
    0.4,
    otherNodes,
    "dragging-node",
    0.16,
    { width: 1.0, depth: 1.0 }
  );
  assert.equal(flushSnap.x, 3.0);
  assert.ok(flushSnap.guides.some((g) => g.kind === "edge"));

  // Equal-spacing snap along X between two chairs ([-2..0] and [2..4] -> free gap = 2.0m for a 1.0m box at x=1.0 => 0.5m gaps)
  const spacingPeers = [
    makeNode({
      id: "left-peer",
      name: "Left Peer",
      bounds: { min: { x: -2.0, y: 0, z: -0.5 }, max: { x: 0.0, y: 1, z: 0.5 } },
      transform: { translation: { x: -1.0, y: 0.5, z: 0 }, rotation: { x: 0, y: 0, z: 0, w: 1 }, scale: { x: 1, y: 1, z: 1 } },
    }),
    makeNode({
      id: "right-peer",
      name: "Right Peer",
      bounds: { min: { x: 2.0, y: 0, z: -0.5 }, max: { x: 4.0, y: 1, z: 0.5 } },
      transform: { translation: { x: 3.0, y: 0.5, z: 0 }, rotation: { x: 0, y: 0, z: 0, w: 1 }, scale: { x: 1, y: 1, z: 1 } },
    }),
  ];
  const eqSnap = computeAlignmentSnapXZ(
    1.07,
    0.8,
    0.5,
    spacingPeers,
    "mid-box",
    0.16,
    { width: 1.0, depth: 1.0 }
  );
  assert.equal(eqSnap.x, 1.0);
  const equalGuides = eqSnap.guides.filter((g) => g.kind === "equal");
  assert.equal(equalGuides.length, 2);
  assert.equal(equalGuides[0].label, "0.50m");
});
