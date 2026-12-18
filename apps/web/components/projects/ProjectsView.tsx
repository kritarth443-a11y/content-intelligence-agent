"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useDevPreview } from "@/components/shell/DevPreviewContext";
import {
  Button,
  ButtonLink,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  SuccessBanner,
} from "@/components/ui";
import { DEV_FIXTURE_PROJECTS } from "@/lib/dev-fixtures";
import type { JobStatus, Project } from "@/lib/types/domain";
import { NewProjectDialog, type CreateProjectInput } from "./NewProjectDialog";

type ProjectStatusFilter = "all" | "completed" | "processing" | "failed";

const STATUS_FILTERS: ReadonlyArray<{
  readonly value: ProjectStatusFilter;
  readonly label: string;
}> = [
  { value: "all", label: "All" },
  { value: "completed", label: "Completed" },
  { value: "processing", label: "Processing" },
  { value: "failed", label: "Failed" },
];

function matchesStatusFilter(status: JobStatus | undefined, filter: ProjectStatusFilter): boolean {
  switch (filter) {
    case "all":
      return true;
    case "completed":
      return status === "COMPLETED";
    case "processing":
      return status === "PENDING" || status === "VALIDATING" || status === "PROCESSING";
    case "failed":
      return status === "FAILED" || status === "CANCELLED";
  }
}

function getStatusBadgeClass(status: JobStatus | undefined): string {
  switch (status) {
    case "COMPLETED":
      return "border-emerald-500/30 bg-emerald-500/15 text-emerald-300";
    case "PROCESSING":
    case "VALIDATING":
    case "PENDING":
      return "border-sky-500/30 bg-sky-500/15 text-sky-300";
    case "FAILED":
    case "CANCELLED":
      return "border-rose-500/30 bg-rose-500/15 text-rose-300";
    default:
      return "border-zinc-700 bg-zinc-800/80 text-zinc-300";
  }
}

function formatUtcDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function ProjectsView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const [projects, setProjects] = useState<ReadonlyArray<Project>>(() => [...DEV_FIXTURE_PROJECTS]);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<ProjectStatusFilter>("all");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [createdBannerMessage, setCreatedBannerMessage] = useState<string | null>(null);

  const filteredProjects = useMemo(() => {
    const normalizedQuery = searchQuery.trim().toLowerCase();
    return projects.filter((project) => {
      if (!matchesStatusFilter(project.activeJobStatus, statusFilter)) {
        return false;
      }
      if (normalizedQuery.length === 0) {
        return true;
      }
      return (
        project.title.toLowerCase().includes(normalizedQuery) ||
        project.description.toLowerCase().includes(normalizedQuery)
      );
    });
  }, [projects, searchQuery, statusFilter]);

  function handleCreateProject(input: CreateProjectInput) {
    const nowIso = new Date().toISOString();
    const newId = `proj-draft-${projects.length + 1}`;
    const newProject: Project = {
      id: newId,
      title: input.title,
      description:
        input.description ||
        "Draft workspace project created in Phase 2 preview (upload a video to start processing).",
      createdAt: nowIso,
      updatedAt: nowIso,
      assetCount: 0,
      activeJobStatus: undefined,
    };

    setProjects((prev) => [newProject, ...prev]);
    setStatusFilter("all");
    setSearchQuery("");
    setCreatedBannerMessage(
      `Created draft project "${newProject.title}" (Phase 2 preview — persisted creation connects in Phase 3).`,
    );
  }

  function handleClearFilters() {
    setSearchQuery("");
    setStatusFilter("all");
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Workspace Library
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">Projects</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Organize uploaded source videos, background processing jobs, and short-form clip
            reviews.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="secondary" size="sm" onClick={() => setDialogOpen(true)}>
            New Project
          </Button>
          <ButtonLink href="/upload" variant="primary" size="sm">
            Upload Video
          </ButtonLink>
        </div>
      </div>

      {createdBannerMessage ? (
        <SuccessBanner
          title="Project Created (Preview)"
          message={createdBannerMessage}
          onDismiss={() => setCreatedBannerMessage(null)}
        />
      ) : null}

      {previewState === "loading" ? (
        <LoadingState variant="skeleton" rows={5} label="Loading workspace projects..." />
      ) : null}

      {previewState === "error" ? (
        <ErrorState
          title="Unable to load projects"
          message="Simulated preview error while fetching project fixtures. Retry to restore the project catalog."
          onRetry={resetPreviewState}
          retryLabel="Restore Projects"
        />
      ) : null}

      {previewState === "empty" ? (
        <EmptyState
          title="No projects in this workspace yet"
          description="Create a new draft project or upload a recording to begin generating transcripts and clip candidates."
          action={
            <>
              <Button variant="primary" size="md" onClick={() => setDialogOpen(true)}>
                New Project
              </Button>
              <ButtonLink href="/upload" variant="secondary" size="md">
                Upload Video
              </ButtonLink>
            </>
          }
        />
      ) : null}

      {previewState === "populated" ? (
        <div className="space-y-5">
          <Card padding="sm">
            <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
              <Input
                label="Search projects"
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search by title or description..."
                wrapperClassName="w-full md:max-w-sm"
              />

              <div className="space-y-1.5">
                <p className="text-xs font-medium text-zinc-400">Filter by status</p>
                <div
                  role="group"
                  aria-label="Project status filter"
                  className="inline-flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-950 p-1"
                >
                  {STATUS_FILTERS.map((filter) => {
                    const isSelected = statusFilter === filter.value;
                    return (
                      <button
                        key={filter.value}
                        type="button"
                        aria-pressed={isSelected}
                        onClick={() => setStatusFilter(filter.value)}
                        className={[
                          "rounded-md px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-1 focus-visible:ring-offset-zinc-950",
                          isSelected
                            ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                            : "text-zinc-400 hover:bg-zinc-800/80 hover:text-zinc-200",
                        ].join(" ")}
                      >
                        {filter.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          </Card>

          {filteredProjects.length === 0 ? (
            <EmptyState
              title="No matching projects"
              description="No projects match the current search query or status filter."
              action={
                <Button variant="secondary" size="md" onClick={handleClearFilters}>
                  Clear filters
                </Button>
              }
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {filteredProjects.map((project) => {
                const statusBadge = project.activeJobStatus ?? "DRAFT";
                const isCompleted = project.activeJobStatus === "COMPLETED";

                return (
                  <Card key={project.id} interactive className="flex flex-col justify-between">
                    <div>
                      <CardHeader>
                        <div className="flex items-start justify-between gap-3">
                          <CardTitle as="h2" className="text-base">
                            <Link
                              href={`/projects/${project.id}`}
                              className="transition-colors hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded"
                            >
                              {project.title}
                            </Link>
                          </CardTitle>
                          <span
                            className={`inline-flex shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${getStatusBadgeClass(project.activeJobStatus)}`}
                          >
                            {statusBadge}
                          </span>
                        </div>
                        <CardDescription>{project.description}</CardDescription>
                      </CardHeader>

                      <CardContent>
                        <dl className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-zinc-400">
                          <div>
                            <dt className="inline text-zinc-500">Videos: </dt>
                            <dd className="inline font-medium text-zinc-200">
                              {project.assetCount}
                            </dd>
                          </div>
                          <div>
                            <dt className="inline text-zinc-500">Updated: </dt>
                            <dd className="inline font-medium text-zinc-200">
                              {formatUtcDate(project.updatedAt)}
                            </dd>
                          </div>
                        </dl>
                      </CardContent>
                    </div>

                    <CardFooter className="flex-wrap">
                      <ButtonLink href={`/projects/${project.id}`} variant="secondary" size="sm">
                        Open Details
                      </ButtonLink>
                      {isCompleted ? (
                        <div className="flex flex-wrap items-center gap-2">
                          <ButtonLink
                            href={`/analysis?project=${project.id}`}
                            variant="ghost"
                            size="sm"
                          >
                            Analysis
                          </ButtonLink>
                          <ButtonLink
                            href={`/clips?project=${project.id}`}
                            variant="primary"
                            size="sm"
                          >
                            Review Clips
                          </ButtonLink>
                        </div>
                      ) : null}
                    </CardFooter>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      <NewProjectDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        onCreateProject={handleCreateProject}
      />
    </div>
  );
}
