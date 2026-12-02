import assert from "node:assert/strict";
import test from "node:test";

import {
  formatCategoryLabel,
  formatTimestamp,
  formatUnitShort,
} from "../src/components/projects/project-meta.ts";
import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

test("project-meta formatters render expected labels and unit abbreviations", () => {
  assert.equal(formatCategoryLabel("building"), "Building");
  assert.equal(formatCategoryLabel("natural_environment"), "Natural environment");
  assert.equal(formatUnitShort("meter"), "m");
  assert.equal(formatUnitShort("centimeter"), "cm");
  assert.equal(formatUnitShort("millimeter"), "mm");
  assert.equal(formatTimestamp("invalid-date"), "invalid-date");
});

test("workspace store preserves object selection synchronization across node and asset views", () => {
  const store = useWorkspaceStore.getState();

  store.setSelectedNodeId("node-1");
  assert.equal(useWorkspaceStore.getState().selectedNodeId, "node-1");
  assert.deepEqual(useWorkspaceStore.getState().selectedNodeIds, ["node-1"]);
  assert.equal(useWorkspaceStore.getState().selectedAssetId, null);

  store.toggleSelectNodeId("node-2");
  assert.deepEqual(useWorkspaceStore.getState().selectedNodeIds, ["node-1", "node-2"]);
  assert.equal(useWorkspaceStore.getState().selectedNodeId, "node-2");

  // Selecting an image asset clears scene node selection cleanly
  store.setSelectedAssetId("asset-99");
  assert.equal(useWorkspaceStore.getState().selectedAssetId, "asset-99");
  assert.equal(useWorkspaceStore.getState().selectedNodeId, null);

  store.selectAllNodes(["node-1", "node-2", "node-3"]);
  assert.equal(useWorkspaceStore.getState().selectedNodeIds.length, 3);
  store.invertSelectedNodes(["node-1", "node-2", "node-3", "node-4"]);
  assert.deepEqual(useWorkspaceStore.getState().selectedNodeIds, ["node-4"]);
});

test("workspace store tracks dirty/save lifecycle, panel clamping, fullscreen, and favorites", () => {
  const store = useWorkspaceStore.getState();

  store.setSaveStatus("unsaved");
  assert.equal(useWorkspaceStore.getState().saveStatus, "unsaved");
  assert.equal(useWorkspaceStore.getState().saveError, null);

  store.setSaveStatus("saved");
  assert.equal(useWorkspaceStore.getState().saveStatus, "saved");
  assert.ok(useWorkspaceStore.getState().lastSavedAt !== null);

  store.setSaveStatus("save_failed", "Network timeout");
  assert.equal(useWorkspaceStore.getState().saveStatus, "save_failed");
  assert.equal(useWorkspaceStore.getState().saveError, "Network timeout");

  // Panel width bounds clamping
  store.setLeftPanelWidth(50);
  assert.equal(useWorkspaceStore.getState().leftPanelWidth, 260);
  store.setLeftPanelWidth(900);
  assert.equal(useWorkspaceStore.getState().leftPanelWidth, 540);

  store.setRightPanelWidth(100);
  assert.equal(useWorkspaceStore.getState().rightPanelWidth, 280);
  store.setRightPanelWidth(999);
  assert.equal(useWorkspaceStore.getState().rightPanelWidth, 520);

  // Fullscreen & floating AI toggles
  store.setFullscreenMode(false);
  store.toggleFullscreenMode();
  assert.equal(useWorkspaceStore.getState().fullscreenMode, true);
  store.setAiFloatingMode(true);
  assert.equal(useWorkspaceStore.getState().aiFloatingMode, true);

  // Favorites persistence list toggle
  store.toggleFavoriteProjectId("proj-a");
  assert.ok(useWorkspaceStore.getState().favoriteProjectIds.includes("proj-a"));
  store.toggleFavoriteProjectId("proj-a");
  assert.ok(!useWorkspaceStore.getState().favoriteProjectIds.includes("proj-a"));

  // Mode transitions (Simple vs Advanced) & Onboarding state
  store.setInteractionMode("advanced");
  store.setActiveTool("lasso");
  store.setCenterTab("reconstruction");
  assert.equal(useWorkspaceStore.getState().interactionMode, "advanced");
  assert.equal(useWorkspaceStore.getState().activeTool, "lasso");

  // Switching back to Simple resets advanced-only tools & trays cleanly
  store.setInteractionMode("simple");
  assert.equal(useWorkspaceStore.getState().interactionMode, "simple");
  assert.equal(useWorkspaceStore.getState().activeTool, "select");
  assert.equal(useWorkspaceStore.getState().centerTab, "viewport");
  assert.equal(useWorkspaceStore.getState().bottomPanelOpen, false);

  store.setOnboardingStep(2);
  assert.equal(useWorkspaceStore.getState().onboardingStep, 2);
  store.setOnboardingDismissed(true);
  assert.equal(useWorkspaceStore.getState().onboardingDismissed, true);

  store.resetWorkspaceLayout();
  assert.equal(useWorkspaceStore.getState().leftTab, "elements");
  assert.equal(useWorkspaceStore.getState().centerTab, "viewport");
  assert.equal(useWorkspaceStore.getState().activeTool, "select");
  assert.equal(useWorkspaceStore.getState().interactionMode, "simple");
  assert.equal(useWorkspaceStore.getState().bottomPanelOpen, false);
});
