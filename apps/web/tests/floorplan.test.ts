import assert from "node:assert/strict";
import test from "node:test";
import type { SceneNode } from "@stark/scene-schema";
import * as THREE from "three";

import {
  checkPolygonValid2D,
  computeWallSplitT2D,
  computeWallTransformFromEndpoints2D,
  detectClosedRoomLoop2D,
  findConnectedWallEndpoints2D,
  formatFloorplanArea,
  formatFloorplanLength,
  getWallEndpoints2D,
  isFloorOrRoomNode2D,
  isWallNode2D,
  projectPointOntoWall2D,
  snapAnglePoint2D,
  snapPoint2D,
} from "../src/components/viewport/floorplan-math.ts";

function makeWallNode(params: {
  id: string;
  cx: number;
  cz: number;
  length: number;
  thickness?: number;
  height?: number;
  yawDeg?: number;
}): SceneNode {
  const yawRad = ((params.yawDeg ?? 0) * Math.PI) / 180;
  const q = new THREE.Quaternion().setFromAxisAngle(
    new THREE.Vector3(0, 1, 0),
    yawRad
  );
  const h = params.height ?? 2.8;
  const t = params.thickness ?? 0.2;
  return {
    id: params.id,
    sceneId: "scene-1",
    parentId: null,
    name: "Wall",
    nodeType: "mesh",
    transform: {
      translation: { x: params.cx, y: h * 0.5, z: params.cz },
      rotation: { x: q.x, y: q.y, z: q.z, w: q.w },
      scale: { x: 1, y: 1, z: 1 },
    },
    visible: true,
    locked: false,
    geometryType: "parametric",
    parametricConfig: {
      length: params.length,
      height: h,
      thickness: t,
      openings: [],
    },
    metadata: { librarySlug: "arch.wall" },
    representationId: null,
    bounds: null,
    createdAt: "2026-12-03T00:00:00Z",
    updatedAt: "2026-12-03T00:00:00Z",
    sortOrder: 0,
  };
}

test("2D floorplan wall endpoint round-trip matches 3D Three.js +Y yaw convention", () => {
  const wall = makeWallNode({
    id: "w1",
    cx: 1.5,
    cz: -2.0,
    length: 4.0,
    yawDeg: 90,
  });
  assert.equal(isWallNode2D(wall), true);
  assert.equal(isFloorOrRoomNode2D(wall), false);

  const seg = getWallEndpoints2D(wall);
  // 90 deg around +Y maps local +X -> -Z
  assert.ok(Math.abs(seg.ax - 1.5) < 1e-3);
  assert.ok(Math.abs(seg.az - 0.0) < 1e-3);
  assert.ok(Math.abs(seg.bx - 1.5) < 1e-3);
  assert.ok(Math.abs(seg.bz - -4.0) < 1e-3);

  const rebuilt = computeWallTransformFromEndpoints2D({
    ax: seg.ax,
    az: seg.az,
    bx: seg.bx,
    bz: seg.bz,
    height: 2.8,
  });
  assert.ok(Math.abs(rebuilt.length - 4.0) < 1e-3);
  assert.ok(Math.abs(rebuilt.center.x - 1.5) < 1e-3);
  assert.ok(Math.abs(rebuilt.center.z - -2.0) < 1e-3);
  assert.ok(Math.abs(rebuilt.yawDeg - 90) < 0.1);
});

test("2D floorplan corner snapping and opening projection operate accurately", () => {
  const seg = getWallEndpoints2D(
    makeWallNode({ id: "w2", cx: 0, cz: 0, length: 5.0, yawDeg: 0 })
  );
  const snapped = snapPoint2D({
    x: 2.42,
    z: 0.12,
    wallSegments: [seg],
    gridStep: 0.25,
    snapEnabled: true,
  });
  assert.equal(snapped.snappedCorner, true);
  assert.ok(Math.abs(snapped.x - 2.5) < 1e-3);
  assert.ok(Math.abs(snapped.z - 0.0) < 1e-3);

  const proj = projectPointOntoWall2D(1.1, 0.2, seg, 1.0);
  assert.ok(proj.distance < 0.25);
  assert.ok(Math.abs(proj.xOffset - 1.1) < 1e-3);
});

test("2D floorplan angle constraints, connected corners, split ratio, polygon validation and loop detection", () => {
  // Angle snap locks nearly horizontal drag to exact horizontal
  const ortho = snapAnglePoint2D({ x: 0, z: 0 }, 4.0, 0.12);
  assert.equal(ortho.z, 0);
  // Diagonal 45° lock
  const diag = snapAnglePoint2D({ x: 0, z: 0 }, 3.0, 3.15);
  assert.ok(Math.abs(diag.x - diag.z) < 0.05);
  // Alt override bypasses angle snap
  const raw = snapAnglePoint2D({ x: 0, z: 0 }, 4.0, 0.12, { disabled: true });
  assert.equal(raw.z, 0.12);

  // Connected corner discovery
  const wA = getWallEndpoints2D(makeWallNode({ id: "wA", cx: 2, cz: 0, length: 4, yawDeg: 0 }));
  const wB = getWallEndpoints2D(makeWallNode({ id: "wB", cx: 4, cz: -2, length: 4, yawDeg: 90 }));
  const joined = findConnectedWallEndpoints2D({ x: 4, z: 0 }, [wA, wB], { excludeWallId: "wA" });
  assert.equal(joined.length, 1);
  assert.equal(joined[0].nodeId, "wB");

  // Split ratio clamped cleanly
  const split = computeWallSplitT2D(1.0, 0.0, wA);
  assert.ok(Math.abs(split.splitT - 0.25) < 1e-3);

  // Polygon validation: L-shape valid, self-crossing bowtie invalid
  const lShape = checkPolygonValid2D([
    { x: 0, z: 0 },
    { x: 4, z: 0 },
    { x: 4, z: 2 },
    { x: 2, z: 2 },
    { x: 2, z: 4 },
    { x: 0, z: 4 },
  ]);
  assert.equal(lShape.valid, true);
  assert.equal(lShape.areaSqm, 12);

  const bowtie = checkPolygonValid2D([
    { x: 0, z: 0 },
    { x: 4, z: 4 },
    { x: 4, z: 0 },
    { x: 0, z: 4 },
  ]);
  assert.equal(bowtie.valid, false);

  // Closed wall loop auto-detection
  const s1 = getWallEndpoints2D(makeWallNode({ id: "s1", cx: 2, cz: 0, length: 4, yawDeg: 0 }));
  const s2 = getWallEndpoints2D(makeWallNode({ id: "s2", cx: 4, cz: -2, length: 4, yawDeg: 90 }));
  const s3 = getWallEndpoints2D(makeWallNode({ id: "s3", cx: 2, cz: -4, length: 4, yawDeg: 0 }));
  const s4 = getWallEndpoints2D(makeWallNode({ id: "s4", cx: 0, cz: -2, length: 4, yawDeg: 90 }));
  const loop = detectClosedRoomLoop2D([s1, s2, s3, s4]);
  assert.ok(loop !== null);
  assert.equal(loop!.points.length, 4);
  assert.equal(loop!.areaSqm, 16);

  // Imperial/metric formatting
  assert.equal(formatFloorplanLength(2.5, "metric"), "2.50m");
  assert.ok(formatFloorplanLength(3.048, "imperial").startsWith("10'"));
  assert.equal(formatFloorplanArea(20, "metric"), "20.0 m²");
  assert.ok(formatFloorplanArea(10, "imperial").endsWith("ft²"));
});
