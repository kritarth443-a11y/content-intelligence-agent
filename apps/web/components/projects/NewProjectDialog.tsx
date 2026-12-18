"use client";

import { useState, type FormEvent } from "react";
import { Button, Dialog, Input } from "@/components/ui";

export interface CreateProjectInput {
  readonly title: string;
  readonly description: string;
}

export interface NewProjectDialogProps {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly onCreateProject: (input: CreateProjectInput) => void;
}

export function NewProjectDialog({ open, onClose, onCreateProject }: NewProjectDialogProps) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [titleError, setTitleError] = useState<string | undefined>(undefined);

  function resetFields() {
    setTitle("");
    setDescription("");
    setTitleError(undefined);
  }

  function handleClose() {
    resetFields();
    onClose();
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedTitle = title.trim();
    if (trimmedTitle.length === 0) {
      setTitleError("Project title is required.");
      return;
    }

    onCreateProject({
      title: trimmedTitle,
      description: description.trim(),
    });
    resetFields();
    onClose();
  }

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      title="New Project"
      description="Create a local draft project in Phase 2 preview state (persisted backend projects arrive in Phase 3)."
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <Input
          label="Project Title"
          required
          value={title}
          onChange={(event) => {
            setTitle(event.target.value);
            if (titleError) {
              setTitleError(undefined);
            }
          }}
          error={titleError}
          placeholder="e.g., Creator Studio Session 12"
        />

        <Input
          label="Description"
          hint="Optional summary of the long-form recording or episode."
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="e.g., Breakdown of camera framing and audio workflow"
        />

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          <Button variant="ghost" size="md" onClick={handleClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="md">
            Create Project
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
