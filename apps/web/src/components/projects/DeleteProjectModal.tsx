"use client";

import { useState } from "react";
import type { Project } from "@stark/shared-types";

import { ConfirmationDialog, useToast } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { useDeleteProjectMutation } from "@/lib/queries";

interface DeleteProjectModalProps {
  project: Project | null;
  onClose: () => void;
}

export function DeleteProjectModal({ project, onClose }: DeleteProjectModalProps) {
  const toast = useToast();
  const deleteMutation = useDeleteProjectMutation();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!project) return null;

  const handleConfirmDelete = async () => {
    setErrorMsg(null);
    try {
      await deleteMutation.mutateAsync(project.id);
      toast.success("Project deleted", `"${project.name}" has been removed.`);
      onClose();
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Failed to delete project.";
      setErrorMsg(msg);
      toast.error("Delete failed", msg);
    }
  };

  return (
    <ConfirmationDialog
      open={Boolean(project)}
      onClose={onClose}
      onConfirm={() => void handleConfirmDelete()}
      title="Delete Project"
      description={
        errorMsg
          ? errorMsg
          : `Are you sure you want to delete "${project.name}"? Its workspace and scene graph will be archived and removed from your dashboard.`
      }
      confirmLabel="Delete Project"
      danger
      loading={deleteMutation.isPending}
    />
  );
}
