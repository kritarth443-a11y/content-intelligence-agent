"use client";

import { useRouter } from "next/navigation";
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
  changePassword,
  deleteMyAccount,
  listAuthSessions,
  logoutAllSessions,
  requestEmailVerification,
  revokeAuthSession,
  updateUserProfile,
  type ApiAuthSession,
} from "@/lib/api-client";

interface OwnedWorkspaceConflict {
  id: string;
  name: string;
}

export function ProfileSecurityTab() {
  const router = useRouter();
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;

  const [fullName, setFullName] = useState(auth?.user.full_name ?? "");
  const [timezone, setTimezone] = useState(auth?.user.timezone ?? "UTC");
  const [avatarUrl, setAvatarUrl] = useState(auth?.user.avatar_url ?? "");
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [verifyingEmail, setVerifyingEmail] = useState(false);
  const [verifyMsg, setVerifyMsg] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordSuccess, setPasswordSuccess] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const [sessions, setSessions] = useState<ApiAuthSession[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deletePhrase, setDeletePhrase] = useState("");
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [blockingWorkspaces, setBlockingWorkspaces] = useState<OwnedWorkspaceConflict[]>([]);

  useEffect(() => {
    if (auth?.user) {
      setFullName(auth.user.full_name);
      setTimezone(auth.user.timezone);
      setAvatarUrl(auth.user.avatar_url ?? "");
    }
  }, [auth?.user]);

  const loadSessions = useCallback(async () => {
    if (!auth) {
      return;
    }
    setSessionsLoading(true);
    setSessionsError(null);
    try {
      const response = await listAuthSessions();
      setSessions(response.items);
    } catch (err) {
      setSessionsError(
        err instanceof ApiClientError ? err.message : "Could not load active sessions.",
      );
    } finally {
      setSessionsLoading(false);
    }
  }, [auth]);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  if (!auth || !authCtx) {
    return (
      <Notification
        variant="info"
        title="Sign in required"
        description="Sign in with an active session to manage profile details, passwords, and active devices."
      />
    );
  }

  async function handleProfileSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setProfileError(null);
    setProfileSuccess(null);

    if (!fullName.trim()) {
      setProfileError("Full name is required.");
      return;
    }

    setProfileSaving(true);
    try {
      await updateUserProfile({
        full_name: fullName.trim(),
        timezone: timezone.trim() || "UTC",
        avatar_url: avatarUrl.trim() || null,
      });
      await authCtx?.refreshAuth();
      setProfileSuccess("Profile updated.");
    } catch (err) {
      setProfileError(
        err instanceof ApiClientError ? err.message : "Unable to update profile.",
      );
    } finally {
      setProfileSaving(false);
    }
  }

  async function handleResendVerification() {
    setVerifyMsg(null);
    setProfileError(null);
    setVerifyingEmail(true);
    try {
      const res = await requestEmailVerification();
      setVerifyMsg(res.message);
    } catch (err) {
      setProfileError(
        err instanceof ApiClientError ? err.message : "Unable to request verification email.",
      );
    } finally {
      setVerifyingEmail(false);
    }
  }

  async function handleChangePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordError(null);
    setPasswordSuccess(null);

    if (!currentPassword || newPassword.length < 10) {
      setPasswordError("Provide your current password and a new password (min 10 characters).");
      return;
    }

    setPasswordSaving(true);
    try {
      const res = await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setPasswordSuccess(res.message);
      await loadSessions();
    } catch (err) {
      setPasswordError(
        err instanceof ApiClientError ? err.message : "Unable to change password.",
      );
    } finally {
      setPasswordSaving(false);
    }
  }

  async function handleRevokeSession(sessionId: string) {
    setRevokingId(sessionId);
    setSessionsError(null);
    try {
      await revokeAuthSession(sessionId);
      await loadSessions();
    } catch (err) {
      setSessionsError(
        err instanceof ApiClientError ? err.message : "Unable to revoke session.",
      );
    } finally {
      setRevokingId(null);
    }
  }

  async function handleLogoutAll() {
    setSessionsError(null);
    try {
      await logoutAllSessions();
      await authCtx?.refreshAuth();
      router.replace("/login");
    } catch (err) {
      setSessionsError(
        err instanceof ApiClientError ? err.message : "Unable to sign out all sessions.",
      );
    }
  }

  async function handleDeleteAccountSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setDeleteError(null);
    setBlockingWorkspaces([]);

    if (deletePhrase.trim() !== "DELETE") {
      setDeleteError('Type "DELETE" exactly to confirm permanent account removal.');
      return;
    }

    setDeletingAccount(true);
    try {
      await deleteMyAccount({
        current_password: deletePassword,
        confirmation_phrase: deletePhrase.trim(),
      });
      setDeleteOpen(false);
      await authCtx?.refreshAuth();
      router.replace("/login");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setDeleteError(err.message);
        const maybeWorkspaces = err.details?.workspaces;
        if (Array.isArray(maybeWorkspaces)) {
          setBlockingWorkspaces(
            maybeWorkspaces.filter(
              (item): item is OwnedWorkspaceConflict =>
                typeof item === "object" &&
                item !== null &&
                typeof (item as OwnedWorkspaceConflict).id === "string" &&
                typeof (item as OwnedWorkspaceConflict).name === "string",
            ),
          );
        }
      } else {
        setDeleteError("Unable to delete account.");
      }
    } finally {
      setDeletingAccount(false);
    }
  }

  return (
    <div className="space-y-6">
      {!auth.user.is_email_verified ? (
        <Notification
          variant="warning"
          title="Email address not verified"
          description="Verify your email address to secure account recovery and team invitations."
          action={
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loading={verifyingEmail}
              onClick={handleResendVerification}
            >
              Resend Verification Email
            </Button>
          }
        />
      ) : null}

      {verifyMsg ? <SuccessBanner message={verifyMsg} onDismiss={() => setVerifyMsg(null)} /> : null}

      <form onSubmit={handleProfileSubmit} noValidate>
        <Card>
          <CardHeader>
            <CardTitle as="h2">Profile Details</CardTitle>
            <CardDescription>
              Manage your personal identity across workspaces ({auth.user.email}).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {profileSuccess ? (
              <SuccessBanner message={profileSuccess} onDismiss={() => setProfileSuccess(null)} />
            ) : null}
            {profileError ? (
              <Notification variant="error" title="Profile update failed" description={profileError} />
            ) : null}

            <div className="grid gap-4 md:grid-cols-2">
              <Input
                label="Full name"
                type="text"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                required
              />
              <Input
                label="Timezone"
                type="text"
                placeholder="UTC"
                value={timezone}
                onChange={(event) => setTimezone(event.target.value)}
              />
            </div>

            <Input
              label="Avatar URL (https:// only)"
              type="url"
              placeholder="https://example.com/avatar.png"
              value={avatarUrl}
              onChange={(event) => setAvatarUrl(event.target.value)}
            />
          </CardContent>
          <CardFooter>
            <Button type="submit" variant="primary" loading={profileSaving}>
              Save Profile
            </Button>
          </CardFooter>
        </Card>
      </form>

      <form onSubmit={handleChangePasswordSubmit} noValidate>
        <Card>
          <CardHeader>
            <CardTitle as="h2">Change Password</CardTitle>
            <CardDescription>
              Updating your password revokes other active sessions automatically.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {passwordSuccess ? (
              <SuccessBanner
                message={passwordSuccess}
                onDismiss={() => setPasswordSuccess(null)}
              />
            ) : null}
            {passwordError ? (
              <Notification
                variant="error"
                title="Password update failed"
                description={passwordError}
              />
            ) : null}

            <div className="grid gap-4 md:grid-cols-2">
              <Input
                label="Current password"
                type="password"
                autoComplete="current-password"
                value={currentPassword}
                onChange={(event) => setCurrentPassword(event.target.value)}
                required
              />
              <Input
                label="New password"
                type="password"
                autoComplete="new-password"
                hint="Minimum 10 characters with mixed character types."
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                required
              />
            </div>
          </CardContent>
          <CardFooter>
            <Button type="submit" variant="primary" loading={passwordSaving}>
              Update Password
            </Button>
          </CardFooter>
        </Card>
      </form>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle as="h2">Active Sessions</CardTitle>
            <CardDescription>
              Review devices signed in with your account and revoke unused sessions.
            </CardDescription>
          </div>
          <Button type="button" variant="danger" size="sm" onClick={handleLogoutAll}>
            Sign Out All Sessions
          </Button>
        </CardHeader>
        <CardContent>
          {sessionsError ? (
            <Notification variant="error" title="Session error" description={sessionsError} />
          ) : null}
          {sessionsLoading ? (
            <LoadingState variant="skeleton" rows={3} label="Loading active sessions..." />
          ) : sessions.length === 0 ? (
            <p className="text-sm text-zinc-400">No active sessions returned.</p>
          ) : (
            <ul className="divide-y divide-zinc-800 text-sm">
              {sessions.map((sessionItem) => (
                <li
                  key={sessionItem.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-zinc-100">
                      {sessionItem.user_agent || "Browser session"}
                      {sessionItem.is_current ? (
                        <span className="ml-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
                          Current
                        </span>
                      ) : null}
                    </p>
                    <p className="mt-0.5 font-mono text-xs text-zinc-400">
                      IP prefix: {sessionItem.ip_prefix} · Last seen:{" "}
                      {new Date(sessionItem.last_seen_at).toLocaleString()}
                    </p>
                  </div>
                  {!sessionItem.is_current ? (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      loading={revokingId === sessionItem.id}
                      onClick={() => handleRevokeSession(sessionItem.id)}
                    >
                      Revoke
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card className="border-rose-900/60">
        <CardHeader>
          <CardTitle as="h2" className="text-rose-300">
            Danger Zone — Delete Account
          </CardTitle>
          <CardDescription>
            Permanently deactivate your user account and revoke all sessions. Workspaces with
            collaborators must have ownership transferred before account deletion.
          </CardDescription>
        </CardHeader>
        <CardFooter>
          <Button
            type="button"
            variant="danger"
            onClick={() => {
              setDeleteError(null);
              setBlockingWorkspaces([]);
              setDeletePassword("");
              setDeletePhrase("");
              setDeleteOpen(true);
            }}
          >
            Delete Account
          </Button>
        </CardFooter>
      </Card>

      <Dialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        title="Delete Account"
        description="This action permanently revokes your sessions and cannot be undone."
      >
        <form onSubmit={handleDeleteAccountSubmit} className="space-y-4">
          {deleteError ? (
            <Notification variant="error" title="Cannot delete account" description={deleteError} />
          ) : null}

          {blockingWorkspaces.length > 0 ? (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
              <p className="font-semibold">
                Transfer ownership of these workspaces first (Members &amp; Access tab):
              </p>
              <ul className="mt-1 list-disc pl-4">
                {blockingWorkspaces.map((ws) => (
                  <li key={ws.id}>{ws.name}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <Input
            label="Current password"
            type="password"
            value={deletePassword}
            onChange={(event) => setDeletePassword(event.target.value)}
            required
          />

          <Input
            label='Confirmation phrase (type "DELETE")'
            type="text"
            placeholder="DELETE"
            value={deletePhrase}
            onChange={(event) => setDeletePhrase(event.target.value)}
            required
          />

          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" loading={deletingAccount}>
              Permanently Delete
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
