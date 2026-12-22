"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useState, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
import { FeedbackDialog } from "@/components/feedback/FeedbackDialog";
import { BackendHealthIndicator } from "@/components/shell/BackendHealthIndicator";
import {
  Button,
  ButtonLink,
  Dialog,
  Dropdown,
  Input,
  Notification,
  type DropdownItem,
} from "@/components/ui";
import { ApiClientError, createWorkspace } from "@/lib/api-client";
import { getRouteHeaderMeta } from "@/lib/navigation";

export interface TopBarProps {
  onOpenMobileMenu: () => void;
}

function getInitials(
  fullName: string | null | undefined,
  email: string | null | undefined,
): string {
  const source = (fullName ?? "").trim();
  if (source.length > 0) {
    const parts = source.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0]?.[0] ?? ""}${parts[1]?.[0] ?? ""}`.toUpperCase();
    }
    return source.slice(0, 2).toUpperCase();
  }
  const fallback = (email ?? "U").trim();
  return fallback.slice(0, 2).toUpperCase() || "U";
}

export function TopBar({ onOpenMobileMenu }: TopBarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const authCtx = useOptionalAuth();
  const headerMeta = getRouteHeaderMeta(pathname);

  const [createOpen, setCreateOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const [workspaceActionError, setWorkspaceActionError] = useState<string | null>(null);

  const auth = authCtx?.auth ?? null;
  const activeWorkspace = auth?.active_workspace ?? null;
  const canUpload = !auth || authCtx?.hasPermission("projects:write");

  const workspaceItems: DropdownItem[] = [
    ...(auth?.workspaces.map((ws) => ({
      id: `ws-${ws.id}`,
      label: ws.id === activeWorkspace?.id ? `${ws.name} (Active)` : ws.name,
      description: `${ws.role.toUpperCase()} · ${ws.plan_code.toUpperCase()}`,
      onSelect: () => {
        if (ws.id === activeWorkspace?.id || !authCtx) {
          return;
        }
        setWorkspaceActionError(null);
        void authCtx
          .switchWorkspace(ws.id)
          .then(() => {
            router.refresh();
          })
          .catch((err) => {
            setWorkspaceActionError(
              err instanceof ApiClientError ? err.message : "Failed to switch workspace.",
            );
          });
      },
    })) ?? []),
    {
      id: "create-workspace",
      label: "+ Create Workspace",
      description: "Start a separate multi-tenant workspace",
      onSelect: () => {
        setWorkspaceActionError(null);
        setNewWorkspaceName("");
        setCreateOpen(true);
      },
    },
  ];

  const profileMenuItems: DropdownItem[] = auth
    ? [
        {
          id: "dashboard",
          label: "Workspace Dashboard",
          description: "Overview and live backend readiness",
          href: "/dashboard",
        },
        {
          id: "settings",
          label: "Account & Workspace Settings",
          description: "Security, team members, quotas, and defaults",
          href: "/settings",
        },
        {
          id: "sign-out",
          label: "Sign Out",
          description: "Revoke this session cookie",
          danger: true,
          onSelect: () => {
            if (!authCtx) {
              return;
            }
            void authCtx.logout().then(() => {
              router.replace("/login");
            });
          },
        },
      ]
    : [
        {
          id: "sign-in",
          label: "Sign In",
          description: "Authenticate to access workspaces",
          href: "/login",
        },
        {
          id: "register",
          label: "Create Account",
          description: "Register a creator account",
          href: "/register",
        },
      ];

  async function handleCreateWorkspaceSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWorkspaceActionError(null);
    if (newWorkspaceName.trim().length < 2) {
      setWorkspaceActionError("Workspace name must be at least 2 characters.");
      return;
    }

    setCreatingWorkspace(true);
    try {
      const created = await createWorkspace(newWorkspaceName.trim());
      if (authCtx) {
        await authCtx.switchWorkspace(created.id);
      }
      setCreateOpen(false);
      setNewWorkspaceName("");
      router.refresh();
    } catch (err) {
      setWorkspaceActionError(
        err instanceof ApiClientError ? err.message : "Could not create workspace.",
      );
    } finally {
      setCreatingWorkspace(false);
    }
  }

  return (
    <>
      <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-zinc-800 bg-zinc-950/90 px-4 backdrop-blur sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-200 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 lg:hidden"
          >
            <svg
              aria-hidden="true"
              className="h-5 w-5"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5"
              />
            </svg>
          </button>

          <div className="min-w-0">
            <nav
              aria-label="Breadcrumb"
              className="hidden items-center gap-1.5 text-xs text-zinc-400 sm:flex"
            >
              {headerMeta.breadcrumbs.map((crumb, index) => (
                <Fragment key={`${crumb.label}-${index}`}>
                  {index > 0 ? (
                    <span aria-hidden="true" className="text-zinc-600">
                      /
                    </span>
                  ) : null}
                  {crumb.href ? (
                    <Link
                      href={crumb.href}
                      className="transition-colors hover:text-zinc-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <span
                      className={index === headerMeta.breadcrumbs.length - 1 ? "text-zinc-200" : ""}
                    >
                      {crumb.label}
                    </span>
                  )}
                </Fragment>
              ))}
            </nav>
            <p className="truncate text-sm font-semibold text-zinc-100 sm:text-base">
              {headerMeta.title}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2 sm:gap-2.5">
          {auth && !auth.user.is_email_verified ? (
            <Link
              href="/settings?tab=profile"
              className="hidden rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-200 transition-colors hover:bg-amber-500/20 xl:inline-flex"
            >
              Verify Email
            </Link>
          ) : null}

          <BackendHealthIndicator />

          {auth ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setFeedbackOpen(true)}
              aria-label="Send Feedback"
            >
              Feedback
            </Button>
          ) : null}

          {auth ? (
            <Dropdown
              align="right"
              items={workspaceItems}
              header={
                <div>
                  <p className="text-xs font-semibold text-zinc-100">Workspaces</p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Switch tenant context or create a workspace
                  </p>
                </div>
              }
              renderTrigger={({ open, triggerProps }) => (
                <button
                  {...triggerProps}
                  aria-label="Workspace Switcher"
                  className="inline-flex h-9 max-w-[11rem] items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
                >
                  <span className="truncate">{activeWorkspace?.name ?? "Select Workspace"}</span>
                  {activeWorkspace ? (
                    <span className="hidden rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-sky-300 md:inline">
                      {activeWorkspace.role}
                    </span>
                  ) : null}
                  <svg
                    aria-hidden="true"
                    className={[
                      "h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform",
                      open ? "rotate-180" : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                    viewBox="0 0 20 20"
                    fill="currentColor"
                  >
                    <path
                      fillRule="evenodd"
                      d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                      clipRule="evenodd"
                    />
                  </svg>
                </button>
              )}
            />
          ) : null}

          {canUpload ? (
            <ButtonLink
              href="/upload"
              variant="primary"
              size="sm"
              className="hidden sm:inline-flex"
            >
              Upload Video
            </ButtonLink>
          ) : null}

          <Dropdown
            align="right"
            items={profileMenuItems}
            header={
              auth ? (
                <div>
                  <p className="text-xs font-semibold text-zinc-100">{auth.user.full_name}</p>
                  <p className="mt-0.5 truncate text-xs text-zinc-400">{auth.user.email}</p>
                  {activeWorkspace ? (
                    <p className="mt-1 font-mono text-[11px] text-sky-300">
                      {activeWorkspace.name} · {activeWorkspace.role}
                    </p>
                  ) : null}
                </div>
              ) : (
                <div>
                  <p className="text-xs font-semibold text-zinc-100">Not signed in</p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Sign in to access multi-tenant workspaces
                  </p>
                </div>
              )
            }
            renderTrigger={({ open, triggerProps }) => (
              <button
                {...triggerProps}
                aria-label="User Profile"
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
              >
                <span
                  aria-hidden="true"
                  className="flex h-5 w-5 items-center justify-center rounded-full bg-sky-500/20 text-[10px] font-semibold text-sky-300"
                >
                  {getInitials(auth?.user.full_name, auth?.user.email)}
                </span>
                <span className="hidden max-w-[8rem] truncate md:inline">
                  {auth?.user.full_name ?? "Account"}
                </span>
                <svg
                  aria-hidden="true"
                  className={[
                    "h-3.5 w-3.5 text-zinc-400 transition-transform",
                    open ? "rotate-180" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  viewBox="0 0 20 20"
                  fill="currentColor"
                >
                  <path
                    fillRule="evenodd"
                    d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                    clipRule="evenodd"
                  />
                </svg>
              </button>
            )}
          />
        </div>
      </header>

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Workspace"
        description="Create an isolated tenant workspace with its own projects, quotas, and team members."
      >
        <form onSubmit={handleCreateWorkspaceSubmit} className="space-y-4">
          {workspaceActionError ? (
            <Notification
              variant="error"
              title="Workspace action failed"
              message={workspaceActionError}
            />
          ) : null}

          <Input
            label="Workspace name"
            type="text"
            placeholder="e.g. Studio Clips Team"
            value={newWorkspaceName}
            onChange={(event) => setNewWorkspaceName(event.target.value)}
            required
          />

          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={creatingWorkspace}>
              Create &amp; Switch
            </Button>
          </div>
        </form>
      </Dialog>

      <FeedbackDialog
        open={feedbackOpen}
        onClose={() => setFeedbackOpen(false)}
        pageRoute={pathname}
      />
    </>
  );
}
