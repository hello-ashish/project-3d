import assert from "node:assert/strict";
import test from "node:test";

import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

test("workspace store manages Master Component edit session and drag material preview state", () => {
  const store = useWorkspaceStore.getState();

  assert.equal(store.editingMasterComponent, null);
  store.setEditingMasterComponent({
    assetDefinitionId: "comp-123",
    projectId: "proj-456",
    nodeId: "node-789",
  });
  assert.deepEqual(useWorkspaceStore.getState().editingMasterComponent, {
    assetDefinitionId: "comp-123",
    projectId: "proj-456",
    nodeId: "node-789",
  });
  store.setEditingMasterComponent(null);
  assert.equal(useWorkspaceStore.getState().editingMasterComponent, null);

  store.setPendingDragMaterialMeta({ materialId: "mat.walnut", name: "Walnut" });
  store.setDraggedMaterialPreview({
    nodeId: "node-789",
    nodeName: "Dining Chair",
    slotName: "Seat",
    materialName: "Walnut",
  });
  assert.equal(useWorkspaceStore.getState().pendingDragMaterialMeta?.materialId, "mat.walnut");
  assert.equal(useWorkspaceStore.getState().draggedMaterialPreview?.slotName, "Seat");

  store.setDraggedMaterialPreview(null);
  store.setPendingDragMaterialMeta(null);
  assert.equal(useWorkspaceStore.getState().draggedMaterialPreview, null);
  assert.equal(useWorkspaceStore.getState().pendingDragMaterialMeta, null);
});

test("workspace store interaction mode switches between Basic and Advanced PBR cleanly", () => {
  const store = useWorkspaceStore.getState();
  store.setInteractionMode("simple");
  assert.equal(useWorkspaceStore.getState().interactionMode, "simple");
  store.setInteractionMode("advanced");
  assert.equal(useWorkspaceStore.getState().interactionMode, "advanced");
  store.setInteractionMode("simple");
});
