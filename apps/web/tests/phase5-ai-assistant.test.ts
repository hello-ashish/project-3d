import assert from "node:assert/strict";
import test from "node:test";
import type { AIProposal } from "@stark/operation-schema";

import { useWorkspaceStore } from "../src/stores/workspace-store.ts";

test("workspace store preserves AI draft prompts per project across panel toggles and tracks variation previews", () => {
  const store = useWorkspaceStore.getState();

  store.setAiDraft("proj-1", "Create a 5 by 4 metre modern bedroom");
  store.setAiDraft("proj-2", "Build a warehouse with columns");
  assert.equal(useWorkspaceStore.getState().aiDraftByProject["proj-1"], "Create a 5 by 4 metre modern bedroom");
  assert.equal(useWorkspaceStore.getState().aiDraftByProject["proj-2"], "Build a warehouse with columns");

  // Toggle right panel minimize/reopen without losing draft
  store.toggleRightPanel();
  assert.equal(useWorkspaceStore.getState().aiDraftByProject["proj-1"], "Create a 5 by 4 metre modern bedroom");
  store.toggleRightPanel();

  const mockProposal: AIProposal = {
    id: "prop-1",
    projectId: "proj-1",
    sceneId: "scene-1",
    prompt: "Give me three living room designs",
    interpretation: "3 variations",
    providerName: "deterministic",
    modelName: null,
    status: "pending_review",
    sceneVersionSequence: 1,
    proposedOperations: [],
    candidates: [],
    validationReport: null,
    previewData: {
      summary: "3 designs",
      affectedObjects: [],
      beforeState: {},
      afterState: {},
      estimatedChanges: {},
      warnings: [],
      variations: [
        {
          id: "var_modern_minimal",
          title: "Modern Minimal Living Room",
          description: "Minimalist",
          operations: [],
        },
        {
          id: "var_scandinavian",
          title: "Scandinavian Living Room",
          description: "Nordic",
          operations: [],
        },
      ],
    },
    resultingOperationIds: [],
    errorMessage: null,
    createdAt: "2026-12-03T12:00:00Z",
    decidedAt: null,
  };

  store.setActiveProposalPreview(mockProposal, 1);
  assert.equal(useWorkspaceStore.getState().activeProposalPreview?.id, "prop-1");
  assert.equal(useWorkspaceStore.getState().activeVariationPreviewIndex, 1);

  store.setActiveProposalPreview(null);
  assert.equal(useWorkspaceStore.getState().activeProposalPreview, null);
  assert.equal(useWorkspaceStore.getState().activeVariationPreviewIndex, null);
});
