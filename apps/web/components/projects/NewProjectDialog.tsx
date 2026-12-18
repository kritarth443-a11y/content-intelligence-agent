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
  readonly onCreateProject: (input: CreateProjectInput) => Promise<void> | void;
}

export function NewProjectDialog({ open, onClose, onCreateProject }: NewProjectDialogProps) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [titleError, setTitleError] = useState<string | undefined>(undefined);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  function resetFields() {
    setTitle("");
    setDescription("");
    setTitleError(undefined);
    setSubmitError(null);
  }

  function handleClose() {
    if (isSubmitting) {
      return;
    }
    resetFields();
    onClose();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedTitle = title.trim();
    if (trimmedTitle.length === 0) {
      setTitleError("Project title is required.");
      return;
    }

    setSubmitError(null);
    setIsSubmitting(true);
    try {
      await onCreateProject({
        title: trimmedTitle,
        description: description.trim(),
      });
      resetFields();
      onClose();
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Unable to create project on the backend API.";
      setSubmitError(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      title="New Project"
      description="Create a persisted workspace project backed by PostgreSQL."
    >
      <form onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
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

        {submitError ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-950/35 px-3 py-2 text-xs text-rose-200"
          >
            {submitError}
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          <Button variant="ghost" size="md" disabled={isSubmitting} onClick={handleClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="md" disabled={isSubmitting}>
            {isSubmitting ? "Creating..." : "Create Project"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
