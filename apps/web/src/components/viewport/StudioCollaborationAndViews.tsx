"use client";

import type { SceneNode } from "@stark/scene-schema";
import type { ProjectRole } from "@stark/shared-types";
import {
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  Code2,
  Copy,
  Download,
  ExternalLink,
  Image as ImageIcon,
  Link2,
  MessageSquare,
  Plus,
  Send,
  Trash2,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge, Button, Modal } from "@/components/ui";
import { getProjectRenderImageUrl, type CameraViewItem } from "@/lib/api";
import {
  useCameraViewsQuery,
  useCreateCameraViewMutation,
  useCreateProjectCommentMutation,
  useCreateProjectRenderMutation,
  useCreateProjectShareMutation,
  useDeleteCameraViewMutation,
  useDeleteProjectCommentMutation,
  useDeleteProjectRenderMutation,
  useInviteProjectMemberMutation,
  useProjectCommentsQuery,
  useProjectMembersQuery,
  useProjectRendersQuery,
  useProjectSharesQuery,
  useRemoveProjectMemberMutation,
  useRevokeProjectShareMutation,
  useUpdateProjectCommentMutation,
  useUpdateProjectMemberRoleMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function ShareAndEmbedModal({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const { shareModalOpen, setShareModalOpen, setSaveStatus } = useWorkspaceStore();
  const membersQuery = useProjectMembersQuery(projectId, shareModalOpen);
  const sharesQuery = useProjectSharesQuery(projectId, shareModalOpen);
  const inviteMutation = useInviteProjectMemberMutation(projectId);
  const updateRoleMutation = useUpdateProjectMemberRoleMutation(projectId);
  const removeMemberMutation = useRemoveProjectMemberMutation(projectId);
  const createShareMutation = useCreateProjectShareMutation(projectId);
  const revokeShareMutation = useRevokeProjectShareMutation(projectId);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<ProjectRole>("viewer");
  const [shareLabel, setShareLabel] = useState("Client Presentation");
  const [allowDownload, setAllowDownload] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  if (!shareModalOpen) return null;

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const members = membersQuery.data ?? [];
  const shares = sharesQuery.data ?? [];

  const copyText = (id: string, text: string) => {
    void navigator.clipboard?.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1400);
  };

  const handleInvite = async (e: FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    setErrMsg(null);
    try {
      await inviteMutation.mutateAsync({
        email: inviteEmail.trim(),
        role: inviteRole,
      });
      setInviteEmail("");
      setSaveStatus("saved");
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to invite collaborator");
    }
  };

  return (
    <Modal
      open={shareModalOpen}
      onClose={() => setShareModalOpen(false)}
      title={`Share & Permissions — ${projectName}`}
    >
      <div className="space-y-4 font-sans text-xs">
        {errMsg && (
          <div className="rounded-starkSm border border-stark-fault/60 bg-stark-fault/10 px-3 py-1.5 text-stark-fault">
            {errMsg}
          </div>
        )}

        {/* Collaborator Access Control */}
        <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center gap-1.5 font-semibold text-stark-text">
            <Users className="h-3.5 w-3.5 text-stark-accent" />
            <span>Team Access &amp; Roles</span>
          </div>
          <form onSubmit={(e) => void handleInvite(e)} className="flex gap-1.5">
            <input
              type="email"
              required
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              placeholder="teammate@company.com"
              className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-xs text-stark-text focus:border-stark-accent focus:outline-none"
            />
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as ProjectRole)}
              className="rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-xs text-stark-text"
            >
              <option value="viewer">Can View</option>
              <option value="editor">Can Edit</option>
            </select>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={inviteMutation.isPending}
            >
              <UserPlus className="h-3.5 w-3.5" />
              <span>Invite</span>
            </Button>
          </form>

          <div className="max-h-36 space-y-1 overflow-y-auto pt-1">
            {members.map((m) => (
              <div
                key={m.id}
                className="flex items-center justify-between gap-2 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1"
              >
                <div className="min-w-0">
                  <div className="truncate font-medium text-stark-text">
                    {m.displayName}
                  </div>
                  <div className="truncate text-[10px] text-stark-dim">{m.email}</div>
                </div>
                <div className="flex items-center gap-1.5">
                  {m.role === "owner" ? (
                    <Badge tone="accent">Owner</Badge>
                  ) : (
                    <>
                      <select
                        value={m.role}
                        onChange={(e) =>
                          void updateRoleMutation.mutateAsync({
                            memberId: m.id,
                            role: e.target.value as ProjectRole,
                          })
                        }
                        className="rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-[10px] text-stark-text"
                      >
                        <option value="viewer">Viewer</option>
                        <option value="editor">Editor</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => void removeMemberMutation.mutateAsync(m.id)}
                        className="text-stark-dim hover:text-stark-fault"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Public Read-Only Viewer & Embed Links */}
        <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center gap-1.5 font-semibold text-stark-text">
            <Link2 className="h-3.5 w-3.5 text-stark-accent" />
            <span>Shareable Read-Only 3D Viewer &amp; Embed</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={shareLabel}
              onChange={(e) => setShareLabel(e.target.value)}
              placeholder="Share link label"
              className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-xs text-stark-text focus:border-stark-accent focus:outline-none"
            />
            <label className="flex items-center gap-1 text-[11px] text-stark-muted">
              <input
                type="checkbox"
                checked={allowDownload}
                onChange={(e) => setAllowDownload(e.target.checked)}
              />
              <span>Allow Export</span>
            </label>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={createShareMutation.isPending}
              onClick={() =>
                void createShareMutation.mutateAsync({
                  label: shareLabel.trim() || "Read-Only Link",
                  allowEmbed: true,
                  allowDownload,
                })
              }
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Link</span>
            </Button>
          </div>

          <div className="max-h-44 space-y-1.5 overflow-y-auto pt-1">
            {shares.length === 0 ? (
              <div className="py-2 text-center text-[11px] text-stark-dim">
                No active share links yet.
              </div>
            ) : (
              shares.map((s) => {
                const viewerUrl = `${origin}/share/${s.token}`;
                const embedHtml = `<iframe src="${origin}/embed/${s.token}" width="100%" height="520" style="border:0;border-radius:8px;" allowfullscreen></iframe>`;
                return (
                  <div
                    key={s.id}
                    className="space-y-1 rounded-starkSm border border-stark-border bg-stark-surface p-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-stark-text">{s.label}</span>
                      <div className="flex items-center gap-1">
                        <a
                          href={viewerUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 rounded border border-stark-border px-1.5 py-0.5 text-[10px] text-stark-accent hover:border-stark-accent"
                        >
                          <ExternalLink className="h-2.5 w-2.5" />
                          <span>Open</span>
                        </a>
                        <button
                          type="button"
                          onClick={() => copyText(`url-${s.id}`, viewerUrl)}
                          className="inline-flex items-center gap-0.5 rounded border border-stark-border px-1.5 py-0.5 text-[10px] text-stark-text hover:border-stark-accent"
                        >
                          {copiedId === `url-${s.id}` ? (
                            <Check className="h-2.5 w-2.5 text-stark-ok" />
                          ) : (
                            <Copy className="h-2.5 w-2.5" />
                          )}
                          <span>Copy Link</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => copyText(`emb-${s.id}`, embedHtml)}
                          className="inline-flex items-center gap-0.5 rounded border border-stark-border px-1.5 py-0.5 text-[10px] text-stark-text hover:border-stark-accent"
                        >
                          {copiedId === `emb-${s.id}` ? (
                            <Check className="h-2.5 w-2.5 text-stark-ok" />
                          ) : (
                            <Code2 className="h-2.5 w-2.5" />
                          )}
                          <span>Embed</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void revokeShareMutation.mutateAsync(s.id)}
                          title="Revoke share link"
                          className="p-0.5 text-stark-dim hover:text-stark-fault"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

export function PresentationAndRendersModal({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const {
    presentationModalOpen,
    setPresentationModalOpen,
    cameraPoseLive,
    cameraMode,
    viewportAppearance,
    triggerCameraGoto,
    triggerViewportCapture,
    lastCapturedRenderDataUrl,
    setLastCapturedRenderDataUrl,
    setSaveStatus,
  } = useWorkspaceStore();

  const viewsQuery = useCameraViewsQuery(projectId);
  const rendersQuery = useProjectRendersQuery(projectId);
  const createViewMutation = useCreateCameraViewMutation(projectId);
  const deleteViewMutation = useDeleteCameraViewMutation(projectId);
  const createRenderMutation = useCreateProjectRenderMutation(projectId);
  const deleteRenderMutation = useDeleteProjectRenderMutation(projectId);

  const [viewName, setViewName] = useState("");
  const [renderTitle, setRenderTitle] = useState(`${projectName} Render`);
  const [tourIdx, setTourIdx] = useState(0);

  if (!presentationModalOpen) return null;

  const views = viewsQuery.data ?? [];
  const renders = rendersQuery.data ?? [];

  const jumpToView = (v: CameraViewItem, idx: number) => {
    setTourIdx(idx);
    triggerCameraGoto({
      position: v.position,
      target: v.target,
      fov: v.fov,
    });
  };

  return (
    <Modal
      open={presentationModalOpen}
      onClose={() => setPresentationModalOpen(false)}
      title={`Camera Views & Studio Renders — ${projectName}`}
    >
      <div className="space-y-4 font-sans text-xs">
        {/* Named Camera Views & Tour */}
        <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-stark-text">
              <Camera className="h-3.5 w-3.5 text-stark-accent" />
              <span>Named Presentation Views ({views.length})</span>
            </span>
            {views.length > 1 && (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    const prev = (tourIdx - 1 + views.length) % views.length;
                    jumpToView(views[prev], prev);
                  }}
                  className="rounded border border-stark-border bg-stark-surface p-1 hover:border-stark-accent"
                >
                  <ChevronLeft className="h-3 w-3" />
                </button>
                <span className="font-mono text-[10px] text-stark-dim">
                  {tourIdx + 1}/{views.length}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    const next = (tourIdx + 1) % views.length;
                    jumpToView(views[next], next);
                  }}
                  className="rounded border border-stark-border bg-stark-surface p-1 hover:border-stark-accent"
                >
                  <ChevronRight className="h-3 w-3" />
                </button>
              </div>
            )}
          </div>

          <div className="flex gap-1.5">
            <input
              type="text"
              value={viewName}
              onChange={(e) => setViewName(e.target.value)}
              placeholder="View name (e.g. Hero Living Room)..."
              className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-xs text-stark-text focus:border-stark-accent focus:outline-none"
            />
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={!viewName.trim() || createViewMutation.isPending}
              onClick={async () => {
                setSaveStatus("saving");
                await createViewMutation.mutateAsync({
                  name: viewName.trim(),
                  position: cameraPoseLive.position,
                  target: cameraPoseLive.target,
                  fov: cameraPoseLive.fov,
                  cameraMode,
                  renderMode: viewportAppearance,
                });
                setViewName("");
                setSaveStatus("saved");
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Save View</span>
            </Button>
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto pt-1">
            {views.map((v, idx) => (
              <div
                key={v.id}
                className="flex items-center justify-between gap-2 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1"
              >
                <button
                  type="button"
                  onClick={() => jumpToView(v, idx)}
                  className="flex-1 truncate text-left font-medium text-stark-text hover:text-stark-accent"
                >
                  {v.name}
                </button>
                <span className="font-mono text-[10px] text-stark-dim">
                  FOV {Math.round(v.fov)}°
                </span>
                <button
                  type="button"
                  onClick={() => void deleteViewMutation.mutateAsync(v.id)}
                  className="text-stark-dim hover:text-stark-fault"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* High-Quality Studio Render Capture & Gallery */}
        <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-stark-text">
              <ImageIcon className="h-3.5 w-3.5 text-stark-accent" />
              <span>Studio Renders ({renders.length})</span>
            </span>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => triggerViewportCapture()}
            >
              <Camera className="h-3.5 w-3.5" />
              <span>Capture Current Frame</span>
            </Button>
          </div>

          {lastCapturedRenderDataUrl && (
            <div className="space-y-2 rounded-starkSm border border-stark-accent/60 bg-stark-surface p-2">
              <div className="flex items-center justify-between">
                <span className="font-medium text-stark-accent">
                  Captured Studio Preview
                </span>
                <button
                  type="button"
                  onClick={() => setLastCapturedRenderDataUrl(null)}
                  className="text-stark-dim hover:text-stark-text"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={lastCapturedRenderDataUrl}
                alt="Studio capture preview"
                className="max-h-40 w-full rounded border border-stark-border object-contain bg-stark-canvas"
              />
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  type="text"
                  value={renderTitle}
                  onChange={(e) => setRenderTitle(e.target.value)}
                  className="min-w-0 flex-1 rounded border border-stark-border bg-stark-panel px-2 py-1 text-xs text-stark-text"
                />
                <a
                  href={lastCapturedRenderDataUrl}
                  download={`${(renderTitle || "stark-render").replace(/\s+/g, "_")}.png`}
                  className="inline-flex items-center gap-1 rounded border border-stark-border bg-stark-panel px-2 py-1 text-[11px] text-stark-text hover:border-stark-accent"
                >
                  <Download className="h-3 w-3" />
                  <span>PNG</span>
                </a>
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  disabled={createRenderMutation.isPending}
                  onClick={async () => {
                    await createRenderMutation.mutateAsync({
                      title: renderTitle.trim() || "Studio Render",
                      width: 1920,
                      height: 1080,
                      imageDataUrl: lastCapturedRenderDataUrl,
                    });
                    setLastCapturedRenderDataUrl(null);
                  }}
                >
                  <span>Save to Gallery</span>
                </Button>
              </div>
            </div>
          )}

          {renders.length > 0 && (
            <div className="grid max-h-40 grid-cols-2 gap-2 overflow-y-auto pt-1">
              {renders.map((r) => (
                <div
                  key={r.id}
                  className="overflow-hidden rounded border border-stark-border bg-stark-surface"
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={getProjectRenderImageUrl(projectId, r.id)}
                    alt={r.title}
                    className="h-20 w-full object-cover"
                  />
                  <div className="flex items-center justify-between gap-1 px-1.5 py-1 text-[10px]">
                    <span className="truncate font-medium text-stark-text">
                      {r.title}
                    </span>
                    <button
                      type="button"
                      onClick={() => void deleteRenderMutation.mutateAsync(r.id)}
                      className="text-stark-dim hover:text-stark-fault"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

export function CommentsPanel({
  projectId,
  nodes,
}: {
  projectId: string;
  nodes: SceneNode[];
}) {
  const { selectedNodeId, setSelectedNodeId, setSaveStatus } = useWorkspaceStore();
  const commentsQuery = useProjectCommentsQuery(projectId);
  const createCommentMutation = useCreateProjectCommentMutation(projectId);
  const updateCommentMutation = useUpdateProjectCommentMutation(projectId);
  const deleteCommentMutation = useDeleteProjectCommentMutation(projectId);

  const [body, setBody] = useState("");
  const [replyToId, setReplyToId] = useState<string | null>(null);
  const [filter, setFilter] = useState<"open" | "all" | "resolved">("open");

  const comments = commentsQuery.data ?? [];
  const selectedNode = nodes.find((n) => n.id === selectedNodeId) ?? null;
  const visible = comments.filter((c) => {
    if (c.parentCommentId) return false;
    if (filter === "open") return !c.resolved;
    if (filter === "resolved") return c.resolved;
    return true;
  });

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!body.trim()) return;
    setSaveStatus("saving");
    try {
      await createCommentMutation.mutateAsync({
        nodeId: replyToId ? null : selectedNodeId,
        parentCommentId: replyToId,
        body: body.trim(),
      });
      setBody("");
      setReplyToId(null);
      setSaveStatus("saved");
    } catch {
      setSaveStatus("save_failed", "Failed to post comment");
    }
  };

  return (
    <div className="flex h-full flex-col gap-2 font-sans text-xs">
      <div className="flex items-center justify-between gap-1">
        <span className="flex items-center gap-1.5 font-semibold text-stark-text">
          <MessageSquare className="h-3.5 w-3.5 text-stark-accent" />
          <span>Design Comments ({comments.filter((c) => !c.parentCommentId).length})</span>
        </span>
        <div className="flex rounded border border-stark-border bg-stark-panel text-[10px]">
          {(["open", "resolved", "all"] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`px-1.5 py-0.5 capitalize ${
                filter === f
                  ? "bg-stark-accent text-white dark:text-slate-950"
                  : "text-stark-muted hover:text-stark-text"
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="space-y-1.5 rounded-starkMd border border-stark-border bg-stark-panel p-2"
      >
        <div className="flex items-center justify-between text-[10px] text-stark-dim">
          <span>
            {replyToId
              ? "Replying to thread"
              : selectedNode
                ? `Anchored to: ${selectedNode.name}`
                : "Project-wide note (select an object to pin)"}
          </span>
          {replyToId && (
            <button
              type="button"
              onClick={() => setReplyToId(null)}
              className="text-stark-accent"
            >
              Cancel reply
            </button>
          )}
        </div>
        <div className="flex gap-1">
          <input
            type="text"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Add feedback or review note..."
            className="min-w-0 flex-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-xs text-stark-text focus:border-stark-accent focus:outline-none"
          />
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={!body.trim() || createCommentMutation.isPending}
          >
            <Send className="h-3 w-3" />
          </Button>
        </div>
      </form>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-0.5">
        {visible.length === 0 ? (
          <div className="rounded border border-dashed border-stark-border p-4 text-center text-[11px] text-stark-dim">
            No {filter === "all" ? "" : filter} comments yet.
          </div>
        ) : (
          visible.map((c) => {
            const node = c.nodeId ? nodes.find((n) => n.id === c.nodeId) : null;
            const replies = comments.filter((r) => r.parentCommentId === c.id);
            return (
              <div
                key={c.id}
                className={`space-y-1.5 rounded-starkMd border p-2 ${
                  c.resolved
                    ? "border-stark-border bg-stark-panel/50 opacity-75"
                    : "border-stark-border bg-stark-panel"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-semibold text-stark-text">
                    {c.authorName}
                  </span>
                  <div className="flex items-center gap-1">
                    {node && (
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(node.id)}
                        className="rounded border border-stark-accent/40 bg-stark-accent/10 px-1.5 py-0.5 text-[9px] text-stark-accent"
                      >
                        {node.name}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        void updateCommentMutation.mutateAsync({
                          commentId: c.id,
                          input: { resolved: !c.resolved },
                        })
                      }
                      title={c.resolved ? "Reopen" : "Resolve"}
                      className={`rounded border px-1.5 py-0.5 text-[9px] ${
                        c.resolved
                          ? "border-stark-ok/50 text-stark-ok"
                          : "border-stark-border text-stark-muted hover:text-stark-ok"
                      }`}
                    >
                      {c.resolved ? "Resolved" : "Resolve"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteCommentMutation.mutateAsync(c.id)}
                      className="text-stark-dim hover:text-stark-fault"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
                <p className="text-stark-text">{c.body}</p>
                {replies.length > 0 && (
                  <div className="space-y-1 border-l-2 border-stark-border pl-2 pt-1">
                    {replies.map((rep) => (
                      <div key={rep.id} className="text-[11px]">
                        <span className="font-semibold text-stark-text">
                          {rep.authorName}:{" "}
                        </span>
                        <span className="text-stark-muted">{rep.body}</span>
                      </div>
                    ))}
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => setReplyToId(c.id)}
                  className="text-[10px] text-stark-accent hover:underline"
                >
                  Reply
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
