"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import type { LengthUnit, ProjectCategory } from "@stark/shared-types";
import { FolderPlus, LayoutTemplate, Plus, Sparkles } from "lucide-react";

import { Button, Input, Modal, Select, useToast } from "@/components/ui";
import { ApiClientError, getTemplateThumbnailUrl } from "@/lib/api";
import { useCreateProjectMutation, useTemplatesQuery } from "@/lib/queries";
import { PROJECT_CATEGORIES, UNIT_SYSTEMS } from "./project-meta";

interface CreateProjectModalProps {
  open: boolean;
  onClose: () => void;
}

export function CreateProjectModal({ open, onClose }: CreateProjectModalProps) {
  const router = useRouter();
  const toast = useToast();
  const createMutation = useCreateProjectMutation();
  const templatesQuery = useTemplatesQuery();

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState<ProjectCategory>("general");
  const [unitSystem, setUnitSystem] = useState<LengthUnit>("meter");
  const [startMode, setStartMode] = useState<"blank" | "template">("blank");
  const [templateCategory, setTemplateCategory] = useState<string>("all");
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(
    null
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const resetForm = () => {
    setName("");
    setDescription("");
    setCategory("general");
    setUnitSystem("meter");
    setStartMode("blank");
    setTemplateCategory("all");
    setSelectedTemplateId(null);
    setErrorMsg(null);
  };

  const handleClose = () => {
    if (createMutation.isPending) return;
    resetForm();
    onClose();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!name.trim()) {
      setErrorMsg("Project name is required.");
      return;
    }

    try {
      const created = await createMutation.mutateAsync({
        name: name.trim(),
        description: description.trim() || null,
        category,
        unitSystem,
        templateId: startMode === "template" ? selectedTemplateId : null,
      });
      toast.success("Workspace ready", `Created "${created.project.name}".`);
      resetForm();
      onClose();
      router.push(`/projects/${created.project.id}`);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Failed to create project."
      );
    }
  };

  const allTemplates = templatesQuery.data?.items ?? [];
  const filteredTemplates =
    templateCategory === "all"
      ? allTemplates
      : allTemplates.filter((t) => t.category === templateCategory);

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title="Create New 3D Workspace"
      subtitle="Start from a blank metric scene or load a pre-built editable 3D template"
      icon={<FolderPlus className="h-4 w-4" />}
      maxWidthClass="max-w-2xl"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        {errorMsg && (
          <div className="rounded-starkSm border border-stark-fault/50 bg-stark-fault/10 px-3 py-2 font-sans text-xs text-stark-fault">
            {errorMsg}
          </div>
        )}

        <Input
          id="project-name-input"
          label="Project Name *"
          type="text"
          required
          maxLength={160}
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Modern Hillside Villa or Living Room Redesign"
        />

        <div className="space-y-1">
          <label
            htmlFor="project-desc-input"
            className="block font-sans text-xs font-medium text-stark-muted"
          >
            Description (Optional)
          </label>
          <textarea
            id="project-desc-input"
            rows={2}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Notes about room layout, measurements, or reconstruction source..."
            className="w-full resize-none rounded-starkSm border border-stark-borderStrong bg-stark-surface px-2.5 py-2 font-sans text-xs text-stark-text placeholder:text-stark-dim focus:border-stark-accent focus:outline-none"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Select
            id="project-category-select"
            label="Project Category"
            value={category}
            onChange={(e) => setCategory(e.target.value as ProjectCategory)}
          >
            {PROJECT_CATEGORIES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>

          <Select
            id="project-unit-select"
            label="Unit System"
            value={unitSystem}
            onChange={(e) => setUnitSystem(e.target.value as LengthUnit)}
          >
            {UNIT_SYSTEMS.map((u) => (
              <option key={u.value} value={u.value}>
                {u.label}
              </option>
            ))}
          </Select>
        </div>

        <div className="space-y-2.5 border-t border-stark-border pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-sans text-xs font-medium text-stark-muted">
              Initial Scene Setup
            </span>
            <div className="inline-flex rounded-starkSm border border-stark-border bg-stark-surface p-0.5">
              <button
                type="button"
                onClick={() => {
                  setStartMode("blank");
                  setSelectedTemplateId(null);
                }}
                className={`rounded px-2.5 py-1 font-sans text-xs font-medium transition-colors ${
                  startMode === "blank"
                    ? "bg-stark-elevated text-stark-text shadow-sm"
                    : "text-stark-muted hover:text-stark-text"
                }`}
              >
                Blank Scene
              </button>
              <button
                type="button"
                onClick={() => setStartMode("template")}
                className={`flex items-center gap-1.5 rounded px-2.5 py-1 font-sans text-xs font-medium transition-colors ${
                  startMode === "template"
                    ? "bg-stark-accentStrong text-white shadow-sm"
                    : "text-stark-muted hover:text-stark-text"
                }`}
              >
                <LayoutTemplate className="h-3.5 w-3.5" />
                <span>Start from Template</span>
              </button>
            </div>
          </div>

          {startMode === "template" && (
            <div className="space-y-2.5 rounded-starkMd border border-stark-border bg-stark-surface p-3">
              <div className="flex flex-wrap gap-1.5">
                {[
                  { id: "all", label: "All" },
                  { id: "architecture", label: "Architecture" },
                  { id: "interior", label: "Interior" },
                  { id: "construction", label: "Construction" },
                  { id: "outdoor", label: "Outdoor" },
                  { id: "mechanical", label: "Mechanical" },
                ].map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setTemplateCategory(c.id)}
                    className={`rounded border px-2 py-0.5 font-sans text-[11px] transition-colors ${
                      templateCategory === c.id
                        ? "border-stark-accent/60 bg-stark-accentMuted/40 text-stark-accent"
                        : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                    }`}
                  >
                    {c.label}
                  </button>
                ))}
              </div>

              <div className="grid max-h-52 grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3">
                {filteredTemplates.map((tpl) => {
                  const isPicked = selectedTemplateId === tpl.id;
                  return (
                    <button
                      key={tpl.id}
                      type="button"
                      onClick={() => {
                        setSelectedTemplateId(tpl.id);
                        if (!name.trim()) setName(`${tpl.name} Project`);
                      }}
                      className={`flex flex-col overflow-hidden rounded-starkSm border text-left transition-colors ${
                        isPicked
                          ? "border-stark-accent bg-stark-accentMuted/20"
                          : "border-stark-border bg-stark-panel hover:border-stark-borderStrong"
                      }`}
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={getTemplateThumbnailUrl(tpl.id)}
                        alt={tpl.name}
                        className="h-16 w-full object-cover"
                      />
                      <div className="p-2">
                        <div className="flex items-center justify-between gap-1 font-sans text-[11px] font-semibold text-stark-text">
                          <span className="truncate">{tpl.name}</span>
                          {isPicked && (
                            <Sparkles className="h-3 w-3 shrink-0 text-stark-accent" />
                          )}
                        </div>
                        <div className="mt-0.5 font-mono text-[10px] text-stark-dim stark-tabular">
                          {tpl.objectCount} objs · {tpl.dimensions?.width ?? "-"}×
                          {tpl.dimensions?.length ?? "-"}m
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-stark-border pt-3">
          <Button
            type="button"
            variant="ghost"
            size="md"
            onClick={handleClose}
            disabled={createMutation.isPending}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="md"
            loading={createMutation.isPending}
          >
            <Plus className="h-4 w-4" />
            <span>Create Project</span>
          </Button>
        </div>
      </form>
    </Modal>
  );
}
