"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FolderPlus,
  Layers,
  Plus,
  ShieldCheck,
  X,
} from "lucide-react";

import { Badge, Button, Spinner } from "@/components/ui";
import { getTemplateThumbnailUrl } from "@/lib/api";
import {
  useCreateProjectFromTemplateMutation,
  useInsertTemplateMutation,
  useTemplateDetailQuery,
  useTemplatePreflightQuery,
} from "@/lib/queries";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function TemplatePreviewModal({ projectId }: { projectId: string }) {
  const router = useRouter();
  const { previewTemplateId, setPreviewTemplateId, setSaveStatus } =
    useWorkspaceStore();

  const [originX, setOriginX] = useState<string>("0");
  const [originY, setOriginY] = useState<string>("0");
  const [originZ, setOriginZ] = useState<string>("0");
  const [wrapInGroup, setWrapInGroup] = useState<boolean>(true);
  const [newProjectName, setNewProjectName] = useState<string>("");

  const originObj = {
    x: Number(originX) || 0,
    y: Number(originY) || 0,
    z: Number(originZ) || 0,
  };

  const detailQuery = useTemplateDetailQuery(previewTemplateId);
  const preflightQuery = useTemplatePreflightQuery(
    previewTemplateId,
    projectId,
    originObj
  );
  const insertMutation = useInsertTemplateMutation(projectId);
  const createProjMutation = useCreateProjectFromTemplateMutation();

  const tpl = detailQuery.data;
  const preflight = preflightQuery.data;

  useEffect(() => {
    if (tpl && !newProjectName) {
      setNewProjectName(`${tpl.name} Project`);
    }
  }, [tpl, newProjectName]);

  useEffect(() => {
    if (preflight && !preflight.sceneIsEmpty && preflight.overlapDetected) {
      // keep user-editable, offer one-click apply
    }
  }, [preflight]);

  if (!previewTemplateId) return null;

  const handleUseSuggestedOrigin = () => {
    if (!preflight) return;
    setOriginX(String(preflight.suggestedOrigin.x));
    setOriginY(String(preflight.suggestedOrigin.y));
    setOriginZ(String(preflight.suggestedOrigin.z));
  };

  const handleInsertIntoCurrent = async () => {
    if (!tpl) return;
    setSaveStatus("saving");
    try {
      await insertMutation.mutateAsync({
        templateId: tpl.id,
        placementOrigin: originObj,
        wrapInGroup: preflight?.sceneIsEmpty ? false : wrapInGroup,
      });
      setSaveStatus("saved");
      setPreviewTemplateId(null);
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to insert template"
      );
    }
  };

  const handleCreateNewProject = async () => {
    if (!tpl) return;
    const res = await createProjMutation.mutateAsync({
      templateId: tpl.id,
      name: (newProjectName || `${tpl.name} Project`).trim(),
    });
    setPreviewTemplateId(null);
    router.push(`/projects/${res.project.id}`);
  };

  const dims = tpl?.dimensions ?? {};

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden border border-stark-borderStrong bg-stark-surface shadow-2xl">
        <header className="flex items-center justify-between border-b border-stark-border px-4 py-3 font-mono text-xs uppercase tracking-wider text-stark-text">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-stark-accent" />
            <span>Template Blueprint &amp; Compatibility Check</span>
            {tpl && <Badge tone="neutral">{tpl.category}</Badge>}
          </div>
          <button
            type="button"
            onClick={() => setPreviewTemplateId(null)}
            aria-label="Close template preview"
            className="border border-stark-border p-1 text-stark-muted hover:border-stark-accent hover:text-stark-text"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto md:grid-cols-2">
          {/* Left Column: Blueprint SVG Preview & Included Objects */}
          <div className="space-y-3 border-b border-stark-border p-4 md:border-b-0 md:border-r">
            {tpl ? (
              <>
                <div className="border border-stark-border bg-stark-canvas">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={getTemplateThumbnailUrl(tpl.id)}
                    alt={tpl.name}
                    className="h-48 w-full object-contain"
                  />
                </div>

                <div>
                  <h3 className="font-mono text-sm font-semibold text-stark-text">
                    {tpl.name}
                  </h3>
                  <p className="mt-1 font-mono text-[11px] leading-relaxed text-stark-muted">
                    {tpl.description}
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-2 border border-stark-border bg-stark-panel p-2.5 font-mono text-[10px]">
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Dimensions
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {dims.width ?? "-"}×{dims.length ?? "-"}×
                      {dims.height ?? "-"}m
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Editable Nodes
                    </div>
                    <div className="mt-0.5 text-stark-text">
                      {tpl.objectCount} objects
                    </div>
                  </div>
                  <div>
                    <div className="text-[9px] uppercase text-stark-dim">
                      Complexity
                    </div>
                    <div className="mt-0.5 uppercase text-stark-accent">
                      {tpl.estimatedComplexity}
                    </div>
                  </div>
                </div>

                <div className="space-y-1">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-stark-dim">
                    Included Editable Objects
                  </div>
                  <div className="max-h-36 overflow-y-auto border border-stark-border bg-stark-panel p-2 font-mono text-[10px]">
                    <div className="grid grid-cols-2 gap-1">
                      {tpl.includedObjects.map((obj) => (
                        <div
                          key={obj.label}
                          className="flex items-center justify-between gap-1 border border-stark-border/60 bg-stark-canvas px-1.5 py-0.5"
                        >
                          <span className="truncate text-stark-text">
                            {obj.label}
                          </span>
                          <span className="text-stark-accent">
                            ×{obj.count}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </>
            ) : (
              <div className="flex h-48 items-center justify-center font-mono text-xs text-stark-dim">
                <Spinner size="sm" />
              </div>
            )}
          </div>

          {/* Right Column: Safety Checks, Placement Origin & Dual Apply Actions */}
          <div className="flex flex-col justify-between gap-4 p-4 font-mono text-xs">
            <div className="space-y-3">
              {/* Safety Preflight Panel */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-stark-text">
                  <ShieldCheck className="h-3.5 w-3.5 text-stark-accent" />
                  <span>Pre-Insertion Safety Checks</span>
                </div>

                {preflight ? (
                  <div className="space-y-1.5 text-[10px]">
                    <div className="flex items-center justify-between">
                      <span className="text-stark-muted">Coordinate Frame</span>
                      <span className="flex items-center gap-1 text-stark-ok">
                        <CheckCircle2 className="h-3 w-3" />
                        <span>
                          {preflight.coordinateCompatible
                            ? "+Y Up Compatible"
                            : "Mismatch"}
                        </span>
                      </span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-stark-muted">Unit System</span>
                      <span
                        className={
                          preflight.unitCompatible
                            ? "text-stark-ok"
                            : "text-stark-warn"
                        }
                      >
                        {preflight.templateUnitSystem} →{" "}
                        {preflight.projectUnitSystem}
                      </span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-stark-muted">Asset Registry</span>
                      <span
                        className={
                          preflight.assetsAvailable
                            ? "text-stark-ok"
                            : "text-stark-fault"
                        }
                      >
                        {preflight.assetsAvailable
                          ? "All Assets Verified"
                          : `Missing (${preflight.missingAssets.length})`}
                      </span>
                    </div>

                    {preflight.warnings.map((w, i) => (
                      <div
                        key={i}
                        className="flex items-start gap-1.5 border border-stark-warn/50 bg-stark-warn/10 p-1.5 text-[10px] text-stark-warn"
                      >
                        <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                        <span>{w}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[10px] text-stark-dim">
                    Running compatibility checks...
                  </div>
                )}
              </div>

              {/* Placement Origin Controls */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-stark-dim">
                  <span>Placement Origin (m)</span>
                  {preflight && !preflight.sceneIsEmpty && (
                    <button
                      type="button"
                      onClick={handleUseSuggestedOrigin}
                      className="text-[9px] text-stark-accent hover:underline"
                    >
                      Use Safe Non-Overlapping Origin (
                      {preflight.suggestedOrigin.x}, 0,{" "}
                      {preflight.suggestedOrigin.z})
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-3 gap-1.5">
                  {[
                    { label: "X", val: originX, set: setOriginX },
                    { label: "Y", val: originY, set: setOriginY },
                    { label: "Z", val: originZ, set: setOriginZ },
                  ].map((ax) => (
                    <label
                      key={ax.label}
                      className="flex items-center justify-between border border-stark-border bg-stark-canvas px-2 py-1 text-[10px]"
                    >
                      <span className="text-stark-dim">{ax.label}</span>
                      <input
                        type="number"
                        step={0.5}
                        value={ax.val}
                        onChange={(e) => ax.set(e.target.value)}
                        className="w-14 bg-transparent text-right text-stark-text focus:outline-none"
                      />
                    </label>
                  ))}
                </div>

                {!preflight?.sceneIsEmpty && (
                  <label className="flex items-center gap-2 pt-1 text-[10px] text-stark-muted">
                    <input
                      type="checkbox"
                      checked={wrapInGroup}
                      onChange={(e) => setWrapInGroup(e.target.checked)}
                      className="accent-stark-accent"
                    />
                    <span>
                      Organize inserted objects into a collapsible template
                      group (keeps existing objects untouched)
                    </span>
                  </label>
                )}

                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  disabled={
                    !tpl ||
                    !preflight?.safeToInsert ||
                    insertMutation.isPending
                  }
                  onClick={() => void handleInsertIntoCurrent()}
                  className="mt-1 w-full"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Insert into Current Scene</span>
                </Button>
              </div>

              {/* Option B: Create Brand-New Project from this Template */}
              <div className="space-y-2 border border-stark-border bg-stark-panel p-3">
                <div className="text-[10px] uppercase tracking-wider text-stark-dim">
                  Or Start a New Project from Template
                </div>
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={newProjectName}
                    onChange={(e) => setNewProjectName(e.target.value)}
                    placeholder="New project name..."
                    className="flex-1 border border-stark-border bg-stark-canvas px-2 py-1 text-[11px] text-stark-text focus:border-stark-accent focus:outline-none"
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={
                      !tpl ||
                      !newProjectName.trim() ||
                      createProjMutation.isPending
                    }
                    onClick={() => void handleCreateNewProject()}
                  >
                    <FolderPlus className="h-3.5 w-3.5" />
                    <span>Create Project</span>
                  </Button>
                </div>
              </div>
            </div>

            <div className="flex justify-end border-t border-stark-border pt-3">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setPreviewTemplateId(null)}
              >
                Close
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
