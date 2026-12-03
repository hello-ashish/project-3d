"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import type { AIProposal } from "@stark/operation-schema";
import type { SceneNode } from "@stark/scene-schema";
import type { Project } from "@stark/shared-types";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Compass,
  Eye,
  Loader2,
  MessageSquarePlus,
  Minimize2,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  X,
  Zap,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import {
  useAIHistoryQuery,
  useAIStatusQuery,
  useApproveAIMutation,
  useProposeAIMutation,
  useReapplyAIMutation,
  useRejectAIMutation,
  useResetAIConversationMutation,
  useSceneGraphQuery,
  useUndoSceneMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface AIAssistantPanelProps {
  projectId: string;
  project: Project;
  nodes: SceneNode[];
  selectedNode: SceneNode | null;
}

type ContextScope =
  | "auto"
  | "selection"
  | "group"
  | "floor"
  | "room"
  | "project";

export function AIAssistantPanel({
  projectId,
  project,
  nodes,
  selectedNode,
}: AIAssistantPanelProps) {
  const {
    selectedNodeId,
    selectedNodeIds,
    selectedPointIndices,
    selectionPointCloudNodeId,
    activeProposalPreview,
    activeVariationPreviewIndex,
    aiDraftByProject,
    aiFloatingMode,
    setActiveProposalPreview,
    setAiDraft,
    setAiFloatingMode,
    toggleRightPanel,
    setSelectedNodeId,
    triggerCameraGoto,
    setSaveStatus,
  } = useWorkspaceStore();

  const statusQuery = useAIStatusQuery(projectId);
  const historyQuery = useAIHistoryQuery(projectId);
  const sceneQuery = useSceneGraphQuery(projectId);
  const proposeMutation = useProposeAIMutation(projectId);
  const approveMutation = useApproveAIMutation(projectId);
  const reapplyMutation = useReapplyAIMutation(projectId);
  const rejectMutation = useRejectAIMutation(projectId);
  const resetMutation = useResetAIConversationMutation(projectId);
  const undoMutation = useUndoSceneMutation(projectId);

  const prompt = aiDraftByProject[projectId] ?? "";
  const setPrompt = (val: string) => setAiDraft(projectId, val);

  const [liveEditMode, setLiveEditMode] = useState(true);
  const [contextScope, setContextScope] = useState<ContextScope>("auto");
  const [streamStage, setStreamStage] = useState<string | null>(null);
  const [selectedOpsByProposal, setSelectedOpsByProposal] = useState<
    Record<string, number[]>
  >({});
  const [actionError, setActionError] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  const aiStatus = statusQuery.data;
  const aiEnabled = aiStatus ? aiStatus.enabled : true;
  const canUndo = Boolean(sceneQuery.data?.canUndo);

  const proposalsById = new Map<string, AIProposal>();
  for (const p of historyQuery.data?.proposals ?? []) {
    proposalsById.set(p.id, p);
  }
  const messages = historyQuery.data?.messages ?? [];

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [
    messages.length,
    proposeMutation.isPending,
    approveMutation.isPending,
    streamStage,
  ]);

  const effectiveSelectedIds =
    selectedNodeIds.length > 0
      ? selectedNodeIds
      : selectedNodeId
        ? [selectedNodeId]
        : [];

  const handleFocusPreview = (prop: AIProposal) => {
    const vars = prop.previewData?.variations ?? [];
    const activeOps =
      activeVariationPreviewIndex !== null &&
      vars[activeVariationPreviewIndex]?.operations
        ? vars[activeVariationPreviewIndex].operations
        : (prop.proposedOperations ?? []);

    let fx = 0;
    let fy = 1.0;
    let fz = 0;
    let found = false;

    for (const op of activeOps) {
      const p = (op.parameters ?? {}) as Record<string, unknown>;
      const pos = p.position as { x?: number; y?: number; z?: number } | undefined;
      if (pos && typeof pos.x === "number" && typeof pos.z === "number") {
        fx = pos.x;
        fy = typeof pos.y === "number" ? pos.y + 0.6 : 1.0;
        fz = pos.z;
        found = true;
        break;
      }
      if (op.operationType === "create_room") {
        fx = Number(p.centerX ?? 0);
        fz = Number(p.centerZ ?? 0);
        fy = Number(p.elevation ?? 0) + 1.4;
        found = true;
        break;
      }
      if (op.targetNodeIds.length > 0) {
        const tgt = nodes.find((n) => n.id === op.targetNodeIds[0]);
        if (tgt?.bounds) {
          fx = (tgt.bounds.min.x + tgt.bounds.max.x) * 0.5;
          fy = (tgt.bounds.min.y + tgt.bounds.max.y) * 0.5;
          fz = (tgt.bounds.min.z + tgt.bounds.max.z) * 0.5;
          found = true;
          break;
        }
      }
    }

    if (found) {
      triggerCameraGoto({
        position: { x: fx + 5.5, y: fy + 4.0, z: fz + 6.5 },
        target: { x: fx, y: fy, z: fz },
      });
    }
  };

  const handleApprove = async (
    proposalId: string,
    operationIndices?: number[],
    variationIndex?: number
  ) => {
    setActionError(null);
    setSaveStatus("saving");
    try {
      const res = await approveMutation.mutateAsync(
        operationIndices !== undefined || variationIndex !== undefined
          ? { proposalId, operationIndices, variationIndex }
          : proposalId
      );
      setActiveProposalPreview(null);
      if (res.selectedNodeIds.length > 0) {
        setSelectedNodeId(res.selectedNodeIds[0]);
      }
      setSaveStatus("saved");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to apply AI proposal";
      setActionError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const handleReapply = async (proposalId: string) => {
    setActionError(null);
    setSaveStatus("saving");
    try {
      const res = await reapplyMutation.mutateAsync(proposalId);
      if (res.selectedNodeIds.length > 0) {
        setSelectedNodeId(res.selectedNodeIds[0]);
      }
      setSaveStatus("saved");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to reapply proposal";
      setActionError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const submitPrompt = async (
    text: string,
    clarifyNodeIds: string[] = []
  ) => {
    const trimmed = text.trim();
    if (!trimmed || !aiEnabled) return;
    setActionError(null);
    setStreamStage("Analyzing project scene graph...");
    if (liveEditMode) {
      setSaveStatus("saving");
    }
    try {
      const res = await proposeMutation.mutateAsync({
        prompt: trimmed,
        selectedNodeIds: effectiveSelectedIds,
        selectedPointIndices:
          selectionPointCloudNodeId &&
          selectionPointCloudNodeId === selectedNodeId
            ? selectedPointIndices
            : [],
        clarifyNodeIds,
        contextScope,
        autoApprove: liveEditMode,
        onStage: (_stage, msg) => setStreamStage(msg),
      });
      setStreamStage(null);
      if (clarifyNodeIds.length === 0) {
        setPrompt("");
      }
      if (res.proposal.status === "approved") {
        setActiveProposalPreview(null);
        if (res.selectedNodeIds.length > 0) {
          setSelectedNodeId(res.selectedNodeIds[0]);
        }
        setSaveStatus("saved");
      } else if (res.proposal.status === "pending_review") {
        const hasVars = (res.proposal.previewData?.variations?.length ?? 0) > 0;
        setActiveProposalPreview(res.proposal, hasVars ? 0 : null);
        setSaveStatus("saved");
      } else {
        setSaveStatus("saved");
      }
    } catch (err) {
      setStreamStage(null);
      const msg =
        err instanceof Error ? err.message : "AI proposal request failed";
      setActionError(msg);
      if (liveEditMode) {
        setSaveStatus("save_failed", msg);
      }
    }
  };

  const handleUndo = async () => {
    setActionError(null);
    setSaveStatus("saving");
    try {
      await undoMutation.mutateAsync();
      setSaveStatus("saved");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to undo edit";
      setActionError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const handleResetChat = async () => {
    setActionError(null);
    try {
      setActiveProposalPreview(null);
      await resetMutation.mutateAsync();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to start new conversation"
      );
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await submitPrompt(prompt);
  };

  const handleReject = async (proposalId: string) => {
    setActionError(null);
    try {
      await rejectMutation.mutateAsync(proposalId);
      if (activeProposalPreview?.id === proposalId) {
        setActiveProposalPreview(null);
      }
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to reject proposal"
      );
    }
  };

  const primaryCloud = nodes.find((n) => n.nodeType === "point_cloud");
  const lastExecutedProposal = [...(historyQuery.data?.proposals ?? [])]
    .reverse()
    .find(
      (p) =>
        (p.status === "approved" || p.status === "pending_review") &&
        (p.proposedOperations?.length ?? 0) > 0
    );
  const contextTurnsCount = Math.min(12, messages.length);
  const starterPrompts =
    nodes.length === 0
      ? [
          "Create a 5 by 4 metre modern bedroom with a king-size bed, two bedside tables, a wardrobe, two large windows and warm oak flooring",
          "Give me three living room designs",
          "Build a two-storey house with a garage",
          "Create a kitchen with cabinets, a refrigerator, an oven and an island",
          "Make a small office with two workstations",
          "Create a simple warehouse with structural columns",
        ]
      : [
          "Make this room look more Scandinavian",
          "Add two windows to the north wall",
          selectedNode
            ? `Make ${selectedNode.name} wider`
            : "Add a dining table with six chairs",
          primaryCloud
            ? `Make ${primaryCloud.name} larger`
            : "Move all furniture slightly farther from the walls",
        ];

  return (
    <div className="flex h-full flex-col font-mono text-[11px]">
      {/* Provider Status & Active Context Strip */}
      <div className="space-y-2 border-b border-stark-border pb-2.5">
        <div className="flex items-center justify-between gap-1.5">
          <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-stark-accent">
            <Bot className="h-3.5 w-3.5" />
            <span>Design Assistant</span>
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setLiveEditMode((v) => !v)}
              title="Toggle review preview before applying vs immediate live execution"
              className={`flex items-center gap-1 border px-1.5 py-0.5 text-[9px] uppercase tracking-wider transition-colors ${
                liveEditMode
                  ? "border-stark-ok/60 bg-stark-ok/15 text-stark-ok"
                  : "border-stark-borderStrong bg-stark-panel text-stark-muted hover:text-stark-text"
              }`}
            >
              <Zap className="h-2.5 w-2.5" />
              <span>{liveEditMode ? "Live Edit" : "Review"}</span>
            </button>
            <button
              type="button"
              disabled={resetMutation.isPending || messages.length === 0}
              onClick={() => void handleResetChat()}
              title="Start a new AI conversation without altering your 3D project"
              className="border border-stark-borderStrong bg-stark-panel p-1 text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
            >
              <MessageSquarePlus className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={() => {
                if (aiFloatingMode) {
                  setAiFloatingMode(false);
                } else {
                  toggleRightPanel();
                }
              }}
              title="Minimize AI assistant without losing draft or conversation"
              className="border border-stark-borderStrong bg-stark-panel p-1 text-stark-muted hover:border-stark-accent hover:text-stark-text"
            >
              <Minimize2 className="h-3 w-3" />
            </button>
            <Badge tone={aiEnabled ? "accent" : "warn"}>
              {aiStatus?.provider ?? "..."}
            </Badge>
          </div>
        </div>

        {/* Project & Context Scope Strip */}
        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px] text-stark-muted">
          <div className="flex flex-wrap items-center gap-1">
            <span className="border border-stark-border bg-stark-panel px-1.5 py-0.5 truncate max-w-[120px]">
              {project.name}
            </span>
            {selectedNode ? (
              <span className="border border-stark-accent/40 bg-stark-accentMuted/20 px-1.5 py-0.5 text-stark-accent truncate max-w-[140px]">
                Selected: {selectedNode.name}
                {effectiveSelectedIds.length > 1
                  ? ` (+${effectiveSelectedIds.length - 1})`
                  : ""}
                {selectionPointCloudNodeId === selectedNode.id &&
                selectedPointIndices.length > 0
                  ? ` (${selectedPointIndices.length} pts)`
                  : ""}
              </span>
            ) : (
              <span className="border border-stark-border px-1.5 py-0.5 text-stark-dim">
                Whole scene
              </span>
            )}
          </div>
          <div className="flex items-center gap-1">
            <select
              aria-label="AI Context Scope"
              value={contextScope}
              onChange={(e) => setContextScope(e.target.value as ContextScope)}
              className="border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-text focus:border-stark-accent focus:outline-none"
            >
              <option value="auto">Scope: Auto</option>
              <option value="selection">Selection Only</option>
              <option value="group">Selected Group</option>
              <option value="floor">Current Floor</option>
              <option value="room">Entire Room</option>
              <option value="project">Entire Project</option>
            </select>
            {canUndo && (
              <button
                type="button"
                disabled={undoMutation.isPending}
                onClick={() => void handleUndo()}
                className="flex items-center gap-1 border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
              >
                <RotateCcw className="h-2.5 w-2.5" />
                <span>Undo</span>
              </button>
            )}
            <span
              title="Multi-turn AI context memory turns active"
              className="border border-stark-border bg-stark-panel px-1 py-0.5 text-[9px] text-stark-dim"
            >
              {contextTurnsCount}/12
            </span>
          </div>
        </div>

        {lastExecutedProposal && (
          <div className="flex flex-wrap items-center gap-1 text-[9px]">
            <button
              type="button"
              disabled={!aiEnabled || proposeMutation.isPending}
              onClick={() => void submitPrompt("again")}
              title={`Repeat "${lastExecutedProposal.prompt}"`}
              className="border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
            >
              Repeat Last
            </button>
            {nodes.length > 1 && (
              <button
                type="button"
                disabled={!aiEnabled || proposeMutation.isPending}
                onClick={() => void submitPrompt("do the same for remaining")}
                title="Apply last edit to remaining untouched objects"
                className="border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-stark-muted hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
              >
                Apply to Remaining
              </button>
            )}
          </div>
        )}

        {!aiEnabled && (
          <div className="border border-stark-warn/50 bg-stark-warn/10 p-2 text-[10px] text-stark-warn">
            {aiStatus?.reason ??
              "AI assistant is disabled via backend configuration. Manual 3D editing remains available."}
          </div>
        )}
      </div>

      {/* Conversation History & Proposal Previews */}
      <div className="flex-1 space-y-2.5 overflow-y-auto py-2.5 pr-0.5">
        {historyQuery.isLoading ? (
          <div className="flex items-center gap-2 py-4 text-stark-dim">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>Loading assistant history...</span>
          </div>
        ) : messages.length === 0 ? (
          <div className="space-y-2 border border-dashed border-stark-border p-3 text-[10px] text-stark-muted">
            <div className="font-semibold text-stark-text">
              Describe Your 3D Design in Plain Language
            </div>
            <p className="leading-relaxed">
              Create furnished rooms, multi-storey houses, or modify selected objects. Every change creates real editable 3D geometry with preview &amp; undo support.
            </p>
            <div className="flex flex-wrap gap-1 pt-1">
              {starterPrompts.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={!aiEnabled || proposeMutation.isPending}
                  onClick={() => void submitPrompt(s)}
                  className="border border-stark-borderStrong bg-stark-panel px-1.5 py-1 text-left text-[10px] text-stark-text hover:border-stark-accent hover:text-stark-accent disabled:opacity-40"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg, msgIndex) => {
            const prop = msg.proposalId
              ? proposalsById.get(msg.proposalId)
              : undefined;
            const isPreviewing = Boolean(
              prop && activeProposalPreview?.id === prop.id
            );
            const isLatestMessage = msgIndex === messages.length - 1;
            const variations = prop?.previewData?.variations ?? [];
            const conflicts = prop?.previewData?.conflicts ?? [];
            const assumptions = prop?.previewData?.assumptions ?? [];
            const usage = prop?.previewData?.usageMetrics as
              | { latencyMs?: number; estimatedTokens?: number }
              | null
              | undefined;

            return (
              <div key={msg.id} className="space-y-1.5">
                <div
                  className={`border px-2.5 py-2 ${
                    msg.role === "user"
                      ? "ml-4 border-stark-accent/40 bg-stark-accentMuted/20 text-stark-text"
                      : "mr-2 border-stark-border bg-stark-panel text-stark-text"
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between text-[9px] uppercase tracking-wider text-stark-dim">
                    <span>{msg.role === "user" ? "You" : "STARK AI"}</span>
                    <div className="flex items-center gap-1">
                      {usage?.latencyMs ? (
                        <span className="text-[8px] text-stark-dim">
                          {usage.latencyMs}ms
                        </span>
                      ) : null}
                      {prop && (
                        <Badge
                          tone={
                            prop.status === "approved"
                              ? "ok"
                              : prop.status === "pending_review"
                                ? "accent"
                                : prop.status === "needs_clarification"
                                  ? "warn"
                                  : prop.status === "rejected"
                                    ? "neutral"
                                    : "fault"
                          }
                        >
                          {prop.status.replace("_", " ")}
                        </Badge>
                      )}
                    </div>
                  </div>
                  <div className="whitespace-pre-wrap text-[11px] leading-relaxed">
                    {msg.content}
                  </div>
                </div>

                {/* Clarification Candidates */}
                {isLatestMessage &&
                  prop &&
                  prop.status === "needs_clarification" &&
                  prop.candidates.length > 0 && (
                    <div className="mr-2 space-y-1 border border-stark-warn/50 bg-stark-surface p-2 text-[10px]">
                      <div className="font-semibold text-stark-warn">
                        SELECT TARGET OBJECT TO CONTINUE:
                      </div>
                      <div className="space-y-1">
                        {prop.candidates.map((cand) => (
                          <button
                            key={cand.nodeId}
                            type="button"
                            disabled={proposeMutation.isPending}
                            onClick={() =>
                              void submitPrompt(prop.prompt, [cand.nodeId])
                            }
                            className="flex w-full items-center justify-between border border-stark-borderStrong bg-stark-panel px-2 py-1 text-left hover:border-stark-accent hover:text-stark-accent"
                          >
                            <span className="truncate font-semibold">
                              {cand.name}
                            </span>
                            <span className="ml-2 shrink-0 text-[9px] text-stark-dim">
                              {cand.nodeType} · {cand.reason}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                {/* Multiple Design Variations Switcher */}
                {prop &&
                  prop.status === "pending_review" &&
                  variations.length > 0 && (
                    <div className="mr-2 space-y-2 border border-stark-accent/70 bg-stark-surface p-2.5 text-[10px]">
                      <div className="flex items-center justify-between">
                        <span className="flex items-center gap-1 font-semibold text-stark-accent">
                          <Sparkles className="h-3 w-3" />
                          <span>DESIGN VARIATIONS ({variations.length})</span>
                        </span>
                        <button
                          type="button"
                          onClick={() => handleFocusPreview(prop)}
                          className="inline-flex items-center gap-1 border border-stark-border bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                        >
                          <Compass className="h-2.5 w-2.5" />
                          <span>Focus Preview</span>
                        </button>
                      </div>

                      <div className="space-y-1.5">
                        {variations.map((v, vIdx) => {
                          const isVarActive =
                            isPreviewing &&
                            activeVariationPreviewIndex === vIdx;
                          return (
                            <div
                              key={v.id}
                              className={`space-y-1 border p-2 ${
                                isVarActive
                                  ? "border-stark-accent bg-stark-accentMuted/20"
                                  : "border-stark-border bg-stark-panel"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold text-stark-text">
                                  Option {vIdx + 1}: {v.title}
                                </span>
                                {v.style && <Badge tone="neutral">{v.style}</Badge>}
                              </div>
                              {v.description && (
                                <p className="text-[9px] text-stark-muted">
                                  {v.description}
                                </p>
                              )}
                              {v.materialChoices && v.materialChoices.length > 0 && (
                                <div className="text-[9px] text-stark-dim">
                                  Materials: {v.materialChoices.join(", ")}
                                </div>
                              )}
                              <div className="flex items-center gap-1.5 pt-1">
                                <button
                                  type="button"
                                  onClick={() =>
                                    setActiveProposalPreview(
                                      isVarActive ? null : prop,
                                      isVarActive ? null : vIdx
                                    )
                                  }
                                  className="inline-flex items-center gap-1 border border-stark-borderStrong bg-stark-surface px-2 py-0.5 text-[9px] text-stark-muted hover:text-stark-text"
                                >
                                  <Eye className="h-2.5 w-2.5" />
                                  <span>{isVarActive ? "Hide" : "Preview"}</span>
                                </button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="primary"
                                  disabled={approveMutation.isPending}
                                  onClick={() =>
                                    void handleApprove(prop.id, undefined, vIdx)
                                  }
                                  className="px-2 py-0.5 text-[9px]"
                                >
                                  <Check className="h-2.5 w-2.5" />
                                  <span>Apply Option {vIdx + 1}</span>
                                </Button>
                              </div>
                            </div>
                          );
                        })}
                      </div>

                      <div className="flex justify-end">
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          disabled={rejectMutation.isPending}
                          onClick={() => void handleReject(prop.id)}
                        >
                          <X className="h-3 w-3" />
                          <span>Reject All</span>
                        </Button>
                      </div>
                    </div>
                  )}

                {/* Proposal Preview & Approve/Reject Controls */}
                {prop &&
                  variations.length === 0 &&
                  (prop.status === "pending_review" ||
                    prop.status === "invalid") && (
                    <div className="mr-2 space-y-2 border border-stark-accent/60 bg-stark-surface p-2.5 text-[10px]">
                      <div className="flex items-center justify-between">
                        <span className="flex items-center gap-1 font-semibold text-stark-accent">
                          <Sparkles className="h-3 w-3" />
                          <span>OPERATION PREVIEW</span>
                        </span>
                        <span className="text-[9px] text-stark-dim">
                          Scene v{prop.sceneVersionSequence}
                        </span>
                      </div>

                      <div className="space-y-1">
                        {prop.proposedOperations.map((op, i) => {
                          const checkedList =
                            selectedOpsByProposal[prop.id] ??
                            prop.proposedOperations.map((_, idx) => idx);
                          const isChecked = checkedList.includes(i);
                          return (
                            <label
                              key={i}
                              className="flex cursor-pointer items-start gap-1.5 border border-stark-border bg-stark-panel p-1.5"
                            >
                              {prop.proposedOperations.length > 1 &&
                                prop.status === "pending_review" && (
                                  <input
                                    type="checkbox"
                                    checked={isChecked}
                                    onChange={() => {
                                      const cur =
                                        selectedOpsByProposal[prop.id] ??
                                        prop.proposedOperations.map(
                                          (_, idx) => idx
                                        );
                                      const next = cur.includes(i)
                                        ? cur.filter((x) => x !== i)
                                        : [...cur, i].sort((a, b) => a - b);
                                      setSelectedOpsByProposal((prev) => ({
                                        ...prev,
                                        [prop.id]: next,
                                      }));
                                    }}
                                    className="mt-0.5 accent-stark-accent"
                                  />
                                )}
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center justify-between font-semibold text-stark-text">
                                  <span>{op.operationType.replace(/_/g, " ")}</span>
                                  <span className="text-[9px] text-stark-accent">
                                    {(op.targetNames ?? []).join(", ") ||
                                      `${op.targetNodeIds.length} target(s)`}
                                  </span>
                                </div>
                                {op.previewRequirement?.summary && (
                                  <div className="mt-0.5 truncate text-[9px] text-stark-dim">
                                    {op.previewRequirement.summary}
                                  </div>
                                )}
                              </div>
                            </label>
                          );
                        })}
                      </div>

                      {prop.previewData && (
                        <div className="space-y-1 border-t border-stark-border pt-1.5 text-[10px]">
                          {prop.previewData.affectedObjects.length > 0 && (
                            <div className="text-stark-muted">
                              Affected:{" "}
                              <span className="text-stark-text">
                                {prop.previewData.affectedObjects
                                  .map((o) => o.name)
                                  .join(", ")}
                              </span>
                            </div>
                          )}
                          {assumptions.map((a, ai) => (
                            <div key={ai} className="text-[9px] text-stark-dim">
                              • Assumption: {a}
                            </div>
                          ))}
                          {conflicts.map((c, ci) => (
                            <div
                              key={ci}
                              className="flex items-start gap-1 text-stark-warn"
                            >
                              <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                              <span>Conflict check: {c}</span>
                            </div>
                          ))}
                          {prop.previewData.warnings.map((w, wi) => (
                            <div
                              key={wi}
                              className="flex items-start gap-1 text-stark-warn"
                            >
                              <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                              <span>{w}</span>
                            </div>
                          ))}
                        </div>
                      )}

                      {prop.validationReport &&
                        !prop.validationReport.valid && (
                          <div className="space-y-1 border border-stark-fault/60 bg-stark-fault/10 p-1.5 text-stark-fault">
                            <div className="flex items-center gap-1 font-semibold">
                              <ShieldAlert className="h-3 w-3" />
                              <span>Validation Blocked</span>
                            </div>
                            {prop.validationReport.errors.map((e, ei) => (
                              <div key={ei}>{e}</div>
                            ))}
                          </div>
                        )}

                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setActiveProposalPreview(isPreviewing ? null : prop)
                          }
                          className={`flex items-center gap-1 border px-2 py-1 text-[10px] ${
                            isPreviewing
                              ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                              : "border-stark-borderStrong bg-stark-panel text-stark-muted hover:text-stark-text"
                          }`}
                        >
                          <Eye className="h-3 w-3" />
                          <span>{isPreviewing ? "Hide Preview" : "Preview"}</span>
                        </button>

                        <button
                          type="button"
                          onClick={() => handleFocusPreview(prop)}
                          title="Move camera to inspect this proposed design without committing"
                          className="flex items-center gap-1 border border-stark-borderStrong bg-stark-panel px-2 py-1 text-[10px] text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                        >
                          <Compass className="h-3 w-3" />
                          <span>Focus Preview</span>
                        </button>

                        {prop.status === "pending_review" && (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              variant="primary"
                              disabled={
                                approveMutation.isPending ||
                                rejectMutation.isPending
                              }
                              onClick={() => void handleApprove(prop.id)}
                            >
                              <Check className="h-3 w-3" />
                              <span>
                                {prop.proposedOperations.length > 1
                                  ? "Apply Entire Design"
                                  : "Apply"}
                              </span>
                            </Button>
                            {prop.proposedOperations.length > 1 && (
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                disabled={
                                  approveMutation.isPending ||
                                  rejectMutation.isPending ||
                                  (selectedOpsByProposal[prop.id]?.length ??
                                    prop.proposedOperations.length) === 0
                                }
                                onClick={() =>
                                  void handleApprove(
                                    prop.id,
                                    selectedOpsByProposal[prop.id] ??
                                      prop.proposedOperations.map((_, idx) => idx)
                                  )
                                }
                              >
                                <span>
                                  Apply Selected (
                                  {selectedOpsByProposal[prop.id]?.length ??
                                    prop.proposedOperations.length}
                                  )
                                </span>
                              </Button>
                            )}
                          </>
                        )}

                        <button
                          type="button"
                          onClick={() => setPrompt(prop.prompt)}
                          className="border border-stark-borderStrong bg-stark-panel px-2 py-1 text-[10px] text-stark-muted hover:text-stark-text"
                        >
                          Revise
                        </button>

                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          disabled={
                            approveMutation.isPending ||
                            rejectMutation.isPending
                          }
                          onClick={() => void handleReject(prop.id)}
                        >
                          <X className="h-3 w-3" />
                          <span>Reject</span>
                        </Button>
                      </div>
                    </div>
                  )}

                {/* Applied Audit Trail + Historical Reapply */}
                {prop && prop.status === "approved" && (
                  <div className="mr-2 flex items-center justify-between gap-2 border border-stark-ok/40 bg-stark-ok/10 px-2 py-1 text-[9px] text-stark-ok">
                    <span className="flex items-center gap-1">
                      <CheckCircle2 className="h-3 w-3" />
                      <span>
                        Applied ({prop.resultingOperationIds.length} undoable op)
                      </span>
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={reapplyMutation.isPending}
                        onClick={() => void handleReapply(prop.id)}
                        className="border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-text hover:border-stark-accent hover:text-stark-accent"
                      >
                        Reapply
                      </button>
                      <span className="text-stark-dim">{prop.providerName}</span>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}

        {(proposeMutation.isPending || approveMutation.isPending) && (
          <div className="flex items-center gap-2 border border-stark-accent/40 bg-stark-panel px-2.5 py-2 text-[10px] text-stark-accent">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>
              {approveMutation.isPending
                ? "Applying validated 3D operations..."
                : (streamStage ?? "Planning 3D scene edits...")}
            </span>
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      {/* Error Alert */}
      {actionError && (
        <div className="mb-2 border border-stark-fault/60 bg-stark-fault/10 p-2 text-[10px] text-stark-fault">
          {actionError}
        </div>
      )}

      {/* Prompt Input Box */}
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="space-y-1.5 border-t border-stark-border pt-2.5"
      >
        <textarea
          rows={2}
          disabled={!aiEnabled || proposeMutation.isPending || approveMutation.isPending}
          placeholder={
            aiEnabled
              ? "Describe a room, object, layout, style, or change (e.g. 'Create a 5 by 4 metre modern bedroom...')..."
              : "AI Assistant disabled"
          }
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void submitPrompt(prompt);
            }
          }}
          className="w-full resize-none rounded-starkSm border border-stark-borderStrong bg-stark-surface px-2.5 py-1.5 font-sans text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none disabled:opacity-45"
        />
        <div className="flex items-center justify-between">
          <span className="font-sans text-[11px] text-stark-dim">
            {liveEditMode
              ? "Enter applies live · Undoable"
              : "Enter previews proposal before apply"}
          </span>
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={
              !aiEnabled ||
              !prompt.trim() ||
              proposeMutation.isPending ||
              approveMutation.isPending
            }
          >
            {liveEditMode ? <Zap className="h-3 w-3" /> : <Send className="h-3 w-3" />}
            <span>{liveEditMode ? "Apply Live" : "Propose"}</span>
          </Button>
        </div>
      </form>
    </div>
  );
}
