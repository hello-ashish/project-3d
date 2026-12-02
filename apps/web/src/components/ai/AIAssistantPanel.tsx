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
  Eye,
  Loader2,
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

export function AIAssistantPanel({
  projectId,
  project,
  nodes,
  selectedNode,
}: AIAssistantPanelProps) {
  const {
    selectedNodeId,
    selectedPointIndices,
    selectionPointCloudNodeId,
    activeProposalPreview,
    setActiveProposalPreview,
    setSelectedNodeId,
    setSaveStatus,
  } = useWorkspaceStore();

  const statusQuery = useAIStatusQuery(projectId);
  const historyQuery = useAIHistoryQuery(projectId);
  const sceneQuery = useSceneGraphQuery(projectId);
  const proposeMutation = useProposeAIMutation(projectId);
  const approveMutation = useApproveAIMutation(projectId);
  const reapplyMutation = useReapplyAIMutation(projectId);
  const rejectMutation = useRejectAIMutation(projectId);
  const undoMutation = useUndoSceneMutation(projectId);

  const [prompt, setPrompt] = useState("");
  const [liveEditMode, setLiveEditMode] = useState(true);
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
  }, [messages.length, proposeMutation.isPending, approveMutation.isPending]);

  const handleApprove = async (
    proposalId: string,
    operationIndices?: number[]
  ) => {
    setActionError(null);
    setSaveStatus("saving");
    try {
      const res = await approveMutation.mutateAsync(
        operationIndices !== undefined
          ? { proposalId, operationIndices }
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
    if (liveEditMode) {
      setSaveStatus("saving");
    }
    try {
      const res = await proposeMutation.mutateAsync({
        prompt: trimmed,
        selectedNodeIds: selectedNodeId ? [selectedNodeId] : [],
        selectedPointIndices:
          selectionPointCloudNodeId &&
          selectionPointCloudNodeId === selectedNodeId
            ? selectedPointIndices
            : [],
        clarifyNodeIds,
        autoApprove: liveEditMode,
      });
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
        setActiveProposalPreview(res.proposal);
        setSaveStatus("saved");
      } else {
        setSaveStatus("saved");
      }
    } catch (err) {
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
          "Create a 5m x 4m room with 3m walls",
          "Add a modern sofa",
          "Create a modern living room",
          "Build a simple modern house",
        ]
      : [
          "Add two windows along one wall",
          "Put the sofa against the left wall and coffee table in front",
          selectedNode
            ? `Increase ${selectedNode.name} height to 3.5m`
            : "Add a dining table",
          primaryCloud
            ? `Make ${primaryCloud.name} larger`
            : "Change wall material to brick",
        ];

  return (
    <div className="flex h-full flex-col font-mono text-[11px]">
      {/* Provider Status & Active Context Strip */}
      <div className="space-y-2 border-b border-stark-border pb-2.5">
        <div className="flex items-center justify-between gap-1.5">
          <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-stark-accent">
            <Bot className="h-3.5 w-3.5" />
            <span>Live Design AI</span>
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setLiveEditMode((v) => !v)}
              title="Toggle immediate live edits vs review-before-apply"
              className={`flex items-center gap-1 border px-1.5 py-0.5 text-[9px] uppercase tracking-wider transition-colors ${
                liveEditMode
                  ? "border-stark-ok/60 bg-stark-ok/15 text-stark-ok"
                  : "border-stark-borderStrong bg-stark-panel text-stark-muted hover:text-stark-text"
              }`}
            >
              <Zap className="h-2.5 w-2.5" />
              <span>{liveEditMode ? "Live Edit" : "Review"}</span>
            </button>
            <Badge tone={aiEnabled ? "accent" : "warn"}>
              {aiStatus?.provider ?? "checking..."}
            </Badge>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px] text-stark-muted">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="border border-stark-border bg-stark-panel px-1.5 py-0.5">
              {project.name}
            </span>
            {selectedNode ? (
              <span className="border border-stark-accent/40 bg-stark-accentMuted/20 px-1.5 py-0.5 text-stark-accent">
                Selected: {selectedNode.name}
                {selectionPointCloudNodeId === selectedNode.id &&
                selectedPointIndices.length > 0
                  ? ` (${selectedPointIndices.length} pts)`
                  : ""}
              </span>
            ) : (
              <span className="border border-stark-border px-1.5 py-0.5 text-stark-dim">
                No node selected
              </span>
            )}
          </div>
          <div className="flex items-center gap-1">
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
              className="border border-stark-border bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-dim"
            >
              CTX {contextTurnsCount}/12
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
              Natural-Language 3D Editing
            </div>
            <p className="leading-relaxed">
              Describe an inspection or edit command. All changes produce a
              validated structured preview for your explicit approval before
              touching geometry.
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
                    <span>
                      {msg.role === "user" ? "Engineer" : "STARK AI"}
                    </span>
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
                  <div className="whitespace-pre-wrap text-[11px] leading-relaxed">
                    {msg.content}
                  </div>
                </div>

                {/* Clarification Candidates (show only for latest pending message) */}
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

                {/* Proposal Preview & Approve/Reject Controls */}
                {prop &&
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
                                  <span>{op.operationType}</span>
                                  <span className="text-[9px] text-stark-accent">
                                    {(op.targetNames ?? []).join(", ") ||
                                      `${op.targetNodeIds.length} target(s)`}
                                  </span>
                                </div>
                                <div className="mt-0.5 truncate text-[9px] text-stark-dim">
                                  {JSON.stringify(op.parameters)}
                                </div>
                              </div>
                            </label>
                          );
                        })}
                      </div>

                      {prop.previewData && (
                        <div className="space-y-1 border-t border-stark-border pt-1.5 text-[10px]">
                          <div className="text-stark-muted">
                            Affected:{" "}
                            <span className="text-stark-text">
                              {prop.previewData.affectedObjects
                                .map((o) => o.name)
                                .join(", ")}
                            </span>
                          </div>
                          {Object.keys(prop.previewData.estimatedChanges)
                            .length > 0 && (
                            <div className="text-stark-accent">
                              Estimate:{" "}
                              {JSON.stringify(prop.previewData.estimatedChanges)}
                            </div>
                          )}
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
                          Modify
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
                      <span className="text-stark-dim">
                        {prop.providerName}
                      </span>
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
                ? "Applying 3D design edit to scene..."
                : "Interpreting 3D design prompt..."}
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
              ? "Edit design live (e.g. 'Add windows and doors', 'Add balcony', 'Paint door red', 'Make roof wider')..."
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
              ? "Enter to apply live · Undoable"
              : "Enter to propose · Review before apply"}
          </span>
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={
              !aiEnabled || !prompt.trim() || proposeMutation.isPending || approveMutation.isPending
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
