"use client";

import { useEffect, useState, type FormEvent } from "react";
import type { Project, ProjectCategory } from "@stark/shared-types";
import { Tag } from "lucide-react";

import { Button, Modal, Select, useToast } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { useUpdateProjectMutation } from "@/lib/queries";
import { PROJECT_CATEGORIES } from "./project-meta";

export function ChangeCategoryModal({
  project,
  onClose,
}: {
  project: Project | null;
  onClose: () => void;
}) {
  const toast = useToast();
  const [category, setCategory] = useState<ProjectCategory>("general");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const updateMutation = useUpdateProjectMutation(project?.id ?? "");

  useEffect(() => {
    if (project) {
      setCategory(project.category);
      setErrorMsg(null);
    }
  }, [project]);

  if (!project) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      await updateMutation.mutateAsync({ category });
      toast.success("Category updated", `${project.name} moved cleanly.`);
      onClose();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Failed to update category."
      );
    }
  };

  return (
    <Modal
      open={Boolean(project)}
      onClose={onClose}
      title="Change Project Category"
      subtitle={project.name}
      icon={<Tag className="h-4 w-4" />}
      maxWidthClass="max-w-md"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        <Select
          label="Category"
          value={category}
          error={errorMsg}
          onChange={(e) => setCategory(e.target.value as ProjectCategory)}
        >
          {PROJECT_CATEGORIES.map((cat) => (
            <option key={cat.value} value={cat.value}>
              {cat.label}
            </option>
          ))}
        </Select>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={updateMutation.isPending}>
            Save Category
          </Button>
        </div>
      </form>
    </Modal>
  );
}
