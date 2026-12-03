import assert from "node:assert/strict";
import test from "node:test";
import type { SceneNode } from "@stark/scene-schema";

import {
  detectPlacementOverlap,
  inferDefaultPlacementMode,
} from "../src/components/viewport/manipulation-math.ts";
import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

function makeMeshNode(overrides: Partial<SceneNode> = {}): SceneNode {
  return {
    id: "sofa-1",
    sceneId: "scene-1",
    parentId: null,
    name: "Modern Sofa",
    nodeType: "mesh",
    visible: true,
    locked: false,
    sortOrder: 0,
    transform: {
      translation: { x: 0, y: 0.45, z: 0 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      scale: { x: 1, y: 1, z: 1 },
    },
    bounds: {
      min: { x: -1.0, y: 0, z: -0.45 },
      max: { x: 1.0, y: 0.9, z: 0.45 },
    },
    representationId: "rep-1",
    metadata: {},
    createdAt: "2026-01-01T00:00:00Z",
    updatedAt: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

test("inferDefaultPlacementMode classifies wall, surface, and ground elements", () => {
  assert.equal(
    inferDefaultPlacementMode({ slug: "arch.window", categoryId: "architecture", subcategoryId: "windows", tags: ["opening"] }),
    "wall"
  );
  assert.equal(
    inferDefaultPlacementMode({ slug: "household.wall_sconce", categoryId: "household", subcategoryId: "lighting", tags: ["wall-mounted"] }),
    "wall"
  );
  assert.equal(
    inferDefaultPlacementMode({ slug: "household.table_lamp", categoryId: "household", subcategoryId: "lighting", tags: ["desk"] }),
    "surface"
  );
  assert.equal(
    inferDefaultPlacementMode({ slug: "furniture.sofa", categoryId: "furniture", subcategoryId: "seating", tags: ["sofa"] }),
    "ground"
  );
});

test("detectPlacementOverlap ignores clear floor/empty air and catches real solid intersections", () => {
  const sofa = makeMeshNode();
  const floor = makeMeshNode({
    id: "floor-1",
    name: "Floor Slab",
    metadata: { librarySlug: "arch.floor" },
    bounds: { min: { x: -5, y: -0.2, z: -5 }, max: { x: 5, y: 0, z: 5 } },
  });

  // Intersecting directly with sofa -> overlap detected
  assert.equal(
    detectPlacementOverlap({ x: 0.2, y: 0.45, z: 0.0 }, { width: 1.0, height: 0.9, depth: 0.9 }, [floor, sofa]),
    true
  );
  // Placed cleanly beside sofa on floor -> no overlap
  assert.equal(
    detectPlacementOverlap({ x: 2.5, y: 0.45, z: 0.0 }, { width: 1.0, height: 0.9, depth: 0.9 }, [floor, sofa]),
    false
  );
});

test("workspace store preserves librarySearchState and supports rotatePendingPlacement", () => {
  const store = useWorkspaceStore.getState();
  store.resetLibrarySearchState();
  store.setLibrarySearchState({
    q: "velvet",
    category: "furniture",
    license: "free",
    sort: "recently_used",
    page: 2,
  });
  const saved = useWorkspaceStore.getState().librarySearchState;
  assert.equal(saved.q, "velvet");
  assert.equal(saved.category, "furniture");
  assert.equal(saved.license, "free");
  assert.equal(saved.sort, "recently_used");
  assert.equal(saved.page, 2);

  store.setPendingPlacementAsset({
    assetId: "asset-win",
    slug: "arch.window",
    name: "Window",
    modelUrl: "/api/v1/library/assets/asset-win/model",
    dimensions: { width: 1.2, height: 1.2, depth: 0.14 },
    defaultPlacementMode: "wall",
    rotationOffsetDeg: 0,
  });
  assert.equal(useWorkspaceStore.getState().placementSurfaceMode, "wall");
  store.rotatePendingPlacement(90);
  store.rotatePendingPlacement(90);
  assert.equal(useWorkspaceStore.getState().pendingPlacementAsset?.rotationOffsetDeg, 180);
  store.setPendingPlacementAsset(null);
  store.resetLibrarySearchState();
});
