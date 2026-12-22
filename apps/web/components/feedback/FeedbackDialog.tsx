"use client";

import { useState, type FormEvent } from "react";
import { Button, Dialog, Input, Notification } from "@/components/ui";
import {
  ApiClientError,
  submitFeedback,
  type FeedbackCategory,
  type FeedbackSeverity,
} from "@/lib/api-client";

export interface FeedbackDialogProps {
  open: boolean;
  onClose: () => void;
  pageRoute: string;
}

export function FeedbackDialog({ open, onClose, pageRoute }: FeedbackDialogProps) {
  const [category, setCategory] = useState<FeedbackCategory>("bug");
  const [severity, setSeverity] = useState<FeedbackSeverity>("medium");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submittedId, setSubmittedId] = useState<string | null>(null);

  function resetForm() {
    setTitle("");
    setDescription("");
    setErrorMessage(null);
    setSubmittedId(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);

    if (title.trim().length < 3) {
      setErrorMessage("Please enter a concise summary title (at least 3 characters).");
      return;
    }
    if (description.trim().length < 5) {
      setErrorMessage("Please describe what happened or what you expected.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await submitFeedback({
        category,
        severity,
        title: title.trim(),
        description: description.trim(),
        page_route: pageRoute,
        browser_info: typeof navigator !== "undefined" ? navigator.userAgent.slice(0, 200) : null,
      });
      setSubmittedId(created.id);
      setTitle("");
      setDescription("");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiClientError
          ? err.message
          : "Unable to submit feedback right now. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={() => {
        resetForm();
        onClose();
      }}
      title="Send Feedback or Report Issue"
      description={`Attached context route: ${pageRoute}. Reports include request correlation IDs for rapid triage.`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {submittedId ? (
          <Notification
            variant="success"
            title="Feedback submitted"
            message={`Logged reference ${submittedId.slice(0, 8)} for operational triage.`}
          />
        ) : null}

        {errorMessage ? (
          <Notification variant="error" title="Could not send feedback" message={errorMessage} />
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="feedback-category"
              className="mb-1 block text-xs font-medium text-zinc-300"
            >
              Category
            </label>
            <select
              id="feedback-category"
              value={category}
              onChange={(e) => setCategory(e.target.value as FeedbackCategory)}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              <option value="bug">Bug / Error</option>
              <option value="quality_issue">Clip / Transcript Quality</option>
              <option value="feature_request">Feature Request</option>
              <option value="billing_question">Billing / Quotas</option>
              <option value="other">Other</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="feedback-severity"
              className="mb-1 block text-xs font-medium text-zinc-300"
            >
              Severity
            </label>
            <select
              id="feedback-severity"
              value={severity}
              onChange={(e) => setSeverity(e.target.value as FeedbackSeverity)}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical (Blocking)</option>
            </select>
          </div>
        </div>

        <Input
          label="Summary"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="e.g., Export subtitles clipped on 9:16 preset"
          required
        />

        <div>
          <label
            htmlFor="feedback-description"
            className="mb-1.5 block text-sm font-medium text-zinc-200"
          >
            Details
          </label>
          <textarea
            id="feedback-description"
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Steps to reproduce, expected outcome, or helpful quality notes..."
            className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          />
        </div>

        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              resetForm();
              onClose();
            }}
          >
            Close
          </Button>
          <Button type="submit" variant="primary" loading={submitting}>
            Submit Feedback
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
