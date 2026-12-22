"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Dialog,
  Input,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  createWorkspaceInvitation,
  listWorkspaceAuditLogs,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  removeWorkspaceMember,
  revokeWorkspaceInvitation,
  transferWorkspaceOwnership,
  updateWorkspace,
  updateWorkspaceMemberRole,
  type ApiSecurityAuditLog,
  type ApiWorkspaceInvitation,
  type ApiWorkspaceMember,
  type WorkspaceRole,
} from "@/lib/api-client";

const ASSIGNABLE_ROLES: WorkspaceRole[] = ["admin", "editor", "viewer"];

export function WorkspaceMembersTab() {
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;
  const workspace = auth?.active_workspace ?? null;

  const canManageWorkspace = authCtx?.hasPermission("workspace:write") ?? false;
  const canManageMembers = authCtx?.hasPermission("members:write") ?? false;
  const isOwner = auth?.role === "owner";

  const [workspaceName, setWorkspaceName] = useState(workspace?.name ?? "");
  const [renaming, setRenaming] = useState(false);

  const [members, setMembers] = useState<ApiWorkspaceMember[]>([]);
  const [invitations, setInvitations] = useState<ApiWorkspaceInvitation[]>([]);
  const [auditLogs, setAuditLogs] = useState<ApiSecurityAuditLog[]>([]);
  const [loading, setLoading] = useState(false);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<WorkspaceRole>("editor");
  const [inviting, setInviting] = useState(false);

  const [transferOpen, setTransferOpen] = useState(false);
  const [transferTargetUserId, setTransferTargetUserId] = useState("");
  const [transferPassword, setTransferPassword] = useState("");
  const [transferring, setTransferring] = useState(false);

  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  useEffect(() => {
    setWorkspaceName(workspace?.name ?? "");
  }, [workspace?.name]);

  const loadWorkspaceData = useCallback(async () => {
    if (!workspace) {
      return;
    }
    setLoading(true);
    setActionError(null);
    try {
      const membersRes = await listWorkspaceMembers(workspace.id);
      setMembers(membersRes.items);

      if (canManageMembers) {
        const invitesRes = await listWorkspaceInvitations(workspace.id);
        setInvitations(invitesRes.items);
      } else {
        setInvitations([]);
      }

      if (canManageWorkspace) {
        const logsRes = await listWorkspaceAuditLogs(workspace.id, 25);
        setAuditLogs(logsRes.items);
      } else {
        setAuditLogs([]);
      }
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not load workspace access details.",
      );
    } finally {
      setLoading(false);
    }
  }, [workspace, canManageMembers, canManageWorkspace]);

  useEffect(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  if (!auth || !workspace) {
    return (
      <Notification
        variant="info"
        title="Sign in required"
        message="Sign in and select an active workspace to manage members, roles, and invitations."
      />
    );
  }

  const ownerCount = members.filter((member) => member.role === "owner").length;
  const nonOwnerMembers = members.filter((member) => member.user_id !== auth.user.id);

  async function handleRenameSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || workspaceName.trim().length < 2) {
      setActionError("Workspace name must be at least 2 characters.");
      return;
    }
    setRenaming(true);
    setActionError(null);
    setActionSuccess(null);
    try {
      await updateWorkspace(workspace.id, workspaceName.trim());
      await authCtx?.refreshAuth();
      setActionSuccess("Workspace name updated.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : "Unable to rename workspace.");
    } finally {
      setRenaming(false);
    }
  }

  async function handleRoleChange(userId: string, role: WorkspaceRole) {
    if (!workspace) {
      return;
    }
    setActionError(null);
    setActionSuccess(null);
    try {
      await updateWorkspaceMemberRole(workspace.id, userId, role);
      setActionSuccess("Member role updated.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : "Unable to update member role.");
    }
  }

  async function handleRemoveMember(userId: string) {
    if (!workspace) {
      return;
    }
    setActionError(null);
    setActionSuccess(null);
    try {
      await removeWorkspaceMember(workspace.id, userId);
      setActionSuccess("Member removed from workspace.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Unable to remove workspace member.",
      );
    }
  }

  async function handleInviteSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !inviteEmail.trim()) {
      setActionError("Provide an email address to invite.");
      return;
    }
    setInviting(true);
    setActionError(null);
    setActionSuccess(null);
    try {
      await createWorkspaceInvitation(workspace.id, inviteEmail.trim(), inviteRole);
      setInviteEmail("");
      setActionSuccess("Invitation sent.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : "Unable to create invitation.");
    } finally {
      setInviting(false);
    }
  }

  async function handleRevokeInvite(inviteId: string) {
    if (!workspace) {
      return;
    }
    setActionError(null);
    setActionSuccess(null);
    try {
      await revokeWorkspaceInvitation(workspace.id, inviteId);
      setActionSuccess("Invitation revoked.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(err instanceof ApiClientError ? err.message : "Unable to revoke invitation.");
    }
  }

  async function handleTransferSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !transferTargetUserId || !transferPassword) {
      setActionError("Select a new owner and enter your current password.");
      return;
    }
    setTransferring(true);
    setActionError(null);
    setActionSuccess(null);
    try {
      await transferWorkspaceOwnership(workspace.id, transferTargetUserId, transferPassword);
      setTransferOpen(false);
      setTransferPassword("");
      await authCtx?.refreshAuth();
      setActionSuccess("Workspace ownership transferred.");
      await loadWorkspaceData();
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Unable to transfer workspace ownership.",
      );
    } finally {
      setTransferring(false);
    }
  }

  return (
    <div className="space-y-6">
      {actionSuccess ? (
        <SuccessBanner message={actionSuccess} onDismiss={() => setActionSuccess(null)} />
      ) : null}
      {actionError ? (
        <Notification variant="error" title="Workspace action error" message={actionError} />
      ) : null}

      <form onSubmit={handleRenameSubmit} noValidate>
        <Card>
          <CardHeader>
            <CardTitle as="h2">Workspace Identity</CardTitle>
            <CardDescription>
              Active workspace slug: <span className="font-mono">{workspace.slug}</span> · Your
              role: <span className="font-mono uppercase">{workspace.role}</span>
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Input
              label="Workspace name"
              type="text"
              disabled={!canManageWorkspace}
              value={workspaceName}
              onChange={(event) => setWorkspaceName(event.target.value)}
            />
          </CardContent>
          {canManageWorkspace ? (
            <CardFooter className="flex-wrap justify-between gap-2">
              <Button type="submit" variant="primary" loading={renaming}>
                Save Workspace Name
              </Button>
              {isOwner && nonOwnerMembers.length > 0 ? (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setTransferTargetUserId(nonOwnerMembers[0]?.user_id ?? "");
                    setTransferPassword("");
                    setTransferOpen(true);
                  }}
                >
                  Transfer Ownership
                </Button>
              ) : null}
            </CardFooter>
          ) : null}
        </Card>
      </form>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Workspace Members ({members.length})</CardTitle>
          <CardDescription>
            Server-side RBAC enforces owner, admin, editor, and viewer permissions on every route.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <LoadingState variant="skeleton" rows={3} label="Loading workspace members..." />
          ) : (
            <ul className="divide-y divide-zinc-800 text-sm">
              {members.map((member) => {
                const isLastOwner = member.role === "owner" && ownerCount <= 1;
                return (
                  <li
                    key={member.user_id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-zinc-100">
                        {member.full_name}
                        {member.user_id === auth.user.id ? (
                          <span className="ml-2 text-xs text-sky-300">(You)</span>
                        ) : null}
                      </p>
                      <p className="text-xs text-zinc-400">{member.email}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      {canManageMembers && !isLastOwner && member.role !== "owner" ? (
                        <select
                          aria-label={`Role for ${member.email}`}
                          value={member.role}
                          onChange={(event) =>
                            void handleRoleChange(
                              member.user_id,
                              event.target.value as WorkspaceRole,
                            )
                          }
                          className="h-9 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 text-xs text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                        >
                          {ASSIGNABLE_ROLES.map((roleOpt) => (
                            <option key={roleOpt} value={roleOpt}>
                              {roleOpt}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="rounded bg-zinc-800 px-2 py-1 font-mono text-xs uppercase text-zinc-200">
                          {member.role}
                        </span>
                      )}

                      {canManageMembers && !isLastOwner && member.user_id !== auth.user.id ? (
                        <Button
                          type="button"
                          variant="danger"
                          size="sm"
                          onClick={() => void handleRemoveMember(member.user_id)}
                        >
                          Remove
                        </Button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </CardContent>
      </Card>

      {canManageMembers ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">Invite Team Members</CardTitle>
            <CardDescription>
              Invited users receive a single-use cryptographic link tied to their email address.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <form
              onSubmit={handleInviteSubmit}
              className="grid gap-3 md:grid-cols-[1fr_10rem_auto]"
            >
              <Input
                label="Email address"
                type="email"
                placeholder="teammate@studio.example"
                value={inviteEmail}
                onChange={(event) => setInviteEmail(event.target.value)}
                required
              />
              <div>
                <label
                  className="mb-1.5 block text-sm font-medium text-zinc-200"
                  htmlFor="invite-role"
                >
                  Role
                </label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={(event) => setInviteRole(event.target.value as WorkspaceRole)}
                  className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                >
                  {ASSIGNABLE_ROLES.map((roleOpt) => (
                    <option key={roleOpt} value={roleOpt}>
                      {roleOpt}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-end">
                <Button type="submit" variant="primary" loading={inviting}>
                  Send Invite
                </Button>
              </div>
            </form>

            {invitations.length > 0 ? (
              <ul className="divide-y divide-zinc-800 text-sm">
                {invitations.map((invite) => (
                  <li
                    key={invite.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-2.5"
                  >
                    <div>
                      <p className="font-medium text-zinc-100">{invite.email}</p>
                      <p className="font-mono text-xs text-zinc-400">
                        {invite.role} · {invite.status} · expires{" "}
                        {new Date(invite.expires_at).toLocaleDateString()}
                      </p>
                    </div>
                    {invite.status === "pending" ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => void handleRevokeInvite(invite.id)}
                      >
                        Revoke
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-zinc-400">No active workspace invitations.</p>
            )}
          </CardContent>
        </Card>
      ) : null}

      {canManageWorkspace ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">Security Audit Log</CardTitle>
            <CardDescription>
              Recent authentication, membership, role, and ownership audit events for this
              workspace.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {auditLogs.length === 0 ? (
              <p className="text-xs text-zinc-400">No security audit entries recorded yet.</p>
            ) : (
              <ul className="divide-y divide-zinc-800 text-xs">
                {auditLogs.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                  >
                    <div>
                      <span className="font-mono font-semibold text-sky-300">{entry.action}</span>
                      <span className="ml-2 text-zinc-400">
                        {entry.target_type} ({entry.target_id.slice(0, 8)})
                      </span>
                    </div>
                    <span className="font-mono text-zinc-400">
                      {entry.ip_prefix} · {new Date(entry.created_at).toLocaleString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : null}

      <Dialog
        open={transferOpen}
        onClose={() => setTransferOpen(false)}
        title="Transfer Workspace Ownership"
        description="Assign another workspace member as primary owner. Your role will become admin."
      >
        <form onSubmit={handleTransferSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="transfer-owner-select"
              className="mb-1.5 block text-sm font-medium text-zinc-200"
            >
              New workspace owner
            </label>
            <select
              id="transfer-owner-select"
              value={transferTargetUserId}
              onChange={(event) => setTransferTargetUserId(event.target.value)}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              {nonOwnerMembers.map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  {member.full_name} ({member.email})
                </option>
              ))}
            </select>
          </div>

          <Input
            label="Confirm current password"
            type="password"
            value={transferPassword}
            onChange={(event) => setTransferPassword(event.target.value)}
            required
          />

          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setTransferOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={transferring}>
              Confirm Transfer
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
