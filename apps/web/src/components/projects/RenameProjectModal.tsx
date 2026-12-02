"use client";

import { useEffect, useState, type FormEvent } from "react";
import type { Project } from "@stark/shared-types";
import { Pencil } from "lucide-react";

import { Button, Input, Modal, useToast } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { useUpdateProjectMutation } from "@/lib/queries";

interface RenameProjectModalProps {
  project: Project | null;
  onClose: () => void;
}

export function RenameProjectModal({ project, onClose }: RenameProjectModalProps) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const updateMutation = useUpdateProjectMutation(project?.id ?? "");

  useEffect(() => {
    if (project) {
      setName(project.name);
      setErrorMsg(null);
    }
  }, [project]);

  if (!project) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!name.trim()) {
      setErrorMsg("Project name cannot be empty.");
      return;
    }

    try {
      await updateMutation.mutateAsync({ name: name.trim() });
      toast.success("Project renamed", `Updated to "${name.trim()}".`);
      onClose();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Failed to rename project."
      );
    }
  };

  return (
    <Modal
      open={Boolean(project)}
      onClose={onClose}
      title="Rename Project"
      subtitle={`Current name: ${project.name}`}
      icon={<Pencil className="h-4 w-4" />}
      maxWidthClass="max-w-md"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        <Input
          label="New Project Name"
          type="text"
          required
          autoFocus
          maxLength={160}
          value={name}
          error={errorMsg}
          onChange={(e) => setName(e.target.value)}
        />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose} disabled={updateMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={updateMutation.isPending}>
            Save Name
          </Button>
        </div>
      </form>
    </Modal>
  );
}
