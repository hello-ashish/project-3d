"use client";

import type { SceneNode } from "@stark/scene-schema";
import {
  Boxes,
  Check,
  Edit3,
  Layers,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Unlink,
} from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui";
import {
  useMakeComponentUniqueMutation,
  useMasterComponentDetailQuery,
  useReplaceNodeAssetMutation,
  useResetInstanceToMasterMutation,
  useSwitchVariantMutation,
  useSyncComponentInstancesMutation,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function ComponentInstanceCard({
  projectId,
  node,
  nodes,
}: {
  projectId: string;
  node: SceneNode;
  nodes: SceneNode[];
}) {
  const {
    setSelectedNodeIds,
    setReplaceTargetNodeId,
    setEditingMasterComponent,
    setSaveStatus,
  } = useWorkspaceStore();
  const makeUniqueMutation = useMakeComponentUniqueMutation(projectId);
  const syncInstancesMutation = useSyncComponentInstancesMutation(projectId);
  const replaceAssetMutation = useReplaceNodeAssetMutation(projectId);
  const switchVariantMutation = useSwitchVariantMutation(projectId);
  const resetToMasterMutation = useResetInstanceToMasterMutation(projectId);
  const masterDetailQuery = useMasterComponentDetailQuery(
    projectId,
    node.assetDefinitionId
  );
  const [syncFlash, setSyncFlash] = useState(false);

  if (!node.assetDefinitionId) return null;

  const siblingNodes = nodes.filter(
    (n) => n.assetDefinitionId === node.assetDefinitionId
  );
  const siblingIds = siblingNodes.map((n) => n.id);
  const instProps =
    node.instanceProperties && typeof node.instanceProperties === "object"
      ? (node.instanceProperties as Record<string, unknown>)
      : {};
  const isUniqueCopy = Boolean(instProps.isUniqueCopy);
  const hasMaterialOverride = Boolean(instProps.hasMaterialOverride);
  const activeVariantId =
    typeof instProps.variantId === "string" ? instProps.variantId : "";
  const masterDetail = masterDetailQuery.data;
  const variants = masterDetail?.variants ?? [];
  const provenance = (masterDetail?.provenance ?? {}) as Record<string, unknown>;

  const isPending =
    makeUniqueMutation.isPending ||
    syncInstancesMutation.isPending ||
    replaceAssetMutation.isPending ||
    switchVariantMutation.isPending ||
    resetToMasterMutation.isPending;

  return (
    <div className="space-y-2 rounded-starkMd border border-stark-border bg-stark-panel p-2.5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 font-medium text-stark-text">
          <Boxes className="h-3.5 w-3.5 text-stark-accent" />
          <span>Component Instance</span>
        </span>
        <div className="flex items-center gap-1">
          {masterDetail && (
            <Badge tone="neutral">v{masterDetail.version}</Badge>
          )}
          <Badge tone={isUniqueCopy ? "warn" : "neutral"}>
            {isUniqueCopy
              ? "Unique Def"
              : `${siblingNodes.length} in scene`}
          </Badge>
        </div>
      </div>

      {masterDetail && (
        <div className="flex items-center justify-between gap-2 text-[10px] text-stark-muted">
          <span className="truncate font-medium text-stark-text">
            Master: {masterDetail.name}
          </span>
          {provenance.creatorName ? (
            <span className="truncate text-[9px] text-stark-dim">
              by {String(provenance.creatorName)}
            </span>
          ) : null}
        </div>
      )}

      {/* Primary Master / Reset Actions */}
      <div className="grid grid-cols-2 gap-1.5 text-[11px]">
        <button
          type="button"
          disabled={isPending}
          onClick={() =>
            setEditingMasterComponent({
              assetDefinitionId: node.assetDefinitionId!,
              projectId,
              nodeId: node.id,
            })
          }
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-accent bg-stark-accentMuted px-2 py-1 font-medium text-stark-accent hover:bg-stark-accent/20 disabled:opacity-40"
        >
          <Edit3 className="h-3 w-3" />
          <span>Edit Master</span>
        </button>

        <button
          type="button"
          disabled={node.locked || isPending}
          title="Reset variant, local parameters, and custom material override back to Master while keeping instance position"
          onClick={async () => {
            setSaveStatus("saving");
            try {
              await resetToMasterMutation.mutateAsync(node.id);
              setSaveStatus("saved");
            } catch (err) {
              setSaveStatus(
                "save_failed",
                err instanceof Error ? err.message : "Reset to Master failed"
              );
            }
          }}
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-text hover:border-stark-accent disabled:opacity-40"
        >
          <RotateCcw className="h-3 w-3" />
          <span>Reset to Master</span>
        </button>
      </div>

      {/* Variant Selector */}
      {variants.length > 0 && (
        <label className="block space-y-1 text-[10px]">
          <div className="flex items-center justify-between text-[9px] uppercase tracking-wider text-stark-dim">
            <span>Component Variant</span>
            {hasMaterialOverride && (
              <span className="text-stark-accent">Custom material kept</span>
            )}
          </div>
          <select
            aria-label="Component Variant"
            disabled={node.locked || isPending}
            value={activeVariantId}
            onChange={async (e) => {
              const nextVar = e.target.value;
              if (!nextVar) {
                setSaveStatus("saving");
                try {
                  await resetToMasterMutation.mutateAsync(node.id);
                  setSaveStatus("saved");
                } catch (err) {
                  setSaveStatus(
                    "save_failed",
                    err instanceof Error ? err.message : "Reset failed"
                  );
                }
                return;
              }
              setSaveStatus("saving");
              try {
                await switchVariantMutation.mutateAsync({
                  nodeId: node.id,
                  variantId: nextVar,
                  preserveCustomMaterial: true,
                });
                setSaveStatus("saved");
              } catch (err) {
                setSaveStatus(
                  "save_failed",
                  err instanceof Error ? err.message : "Variant switch failed"
                );
              }
            }}
            className="w-full rounded-starkSm border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
          >
            <option value="">Default (Master)</option>
            {variants.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
      )}

      <div className="grid grid-cols-2 gap-1.5 text-[11px]">
        <button
          type="button"
          disabled={siblingIds.length < 2}
          onClick={() => setSelectedNodeIds(siblingIds)}
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-text hover:border-stark-accent disabled:opacity-40"
        >
          <Layers className="h-3 w-3 text-stark-accent" />
          <span>Select All ({siblingIds.length})</span>
        </button>

        <button
          type="button"
          disabled={node.locked || isPending}
          onClick={async () => {
            setSaveStatus("saving");
            try {
              await makeUniqueMutation.mutateAsync(node.id);
              setSaveStatus("saved");
            } catch (err) {
              setSaveStatus(
                "save_failed",
                err instanceof Error ? err.message : "Make Unique failed"
              );
            }
          }}
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-text hover:border-stark-accent disabled:opacity-40"
        >
          <Unlink className="h-3 w-3" />
          <span>Make Unique</span>
        </button>

        <button
          type="button"
          disabled={node.locked || siblingIds.length < 2 || isPending}
          title="Push parameter and finish updates to siblings while keeping any custom per-instance materials"
          onClick={async () => {
            setSaveStatus("saving");
            try {
              await syncInstancesMutation.mutateAsync({
                nodeId: node.id,
                overridePolicy: "preserve_instance_materials",
              });
              setSaveStatus("saved");
              setSyncFlash(true);
              setTimeout(() => setSyncFlash(false), 1100);
            } catch (err) {
              setSaveStatus(
                "save_failed",
                err instanceof Error ? err.message : "Sync Instances failed"
              );
            }
          }}
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-text hover:border-stark-accent disabled:opacity-40"
        >
          {syncFlash ? (
            <>
              <Check className="h-3 w-3 text-stark-ok" />
              <span>Synced</span>
            </>
          ) : (
            <>
              <Sparkles className="h-3 w-3 text-stark-accent" />
              <span>Apply to All</span>
            </>
          )}
        </button>

        <button
          type="button"
          disabled={node.locked || isPending}
          title="Replace all instances sharing this component definition"
          onClick={() =>
            setReplaceTargetNodeId(node.id, "all", node.assetDefinitionId ?? null)
          }
          className="inline-flex items-center justify-center gap-1 rounded-starkSm border border-stark-border bg-stark-surface px-2 py-1 text-stark-accent hover:border-stark-accent disabled:opacity-40"
        >
          <RefreshCw className="h-3 w-3" />
          <span>Replace All</span>
        </button>
      </div>
    </div>
  );
}
