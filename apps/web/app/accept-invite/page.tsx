"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth";
import {
  Button,
  ButtonLink,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import { acceptWorkspaceInvitation, ApiClientError } from "@/lib/api-client";

function AcceptInviteInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { status, auth, refreshAuth } = useAuth();

  const initialToken = searchParams.get("token") ?? "";
  const [token, setToken] = useState(initialToken);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const nextUrl = token.trim()
    ? `/accept-invite?token=${encodeURIComponent(token.trim())}`
    : "/accept-invite";

  async function handleAccept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!token.trim()) {
      setErrorMessage("Paste the invitation token from your invite link.");
      return;
    }

    setSubmitting(true);
    try {
      const me = await acceptWorkspaceInvitation(token.trim());
      await refreshAuth();
      setSuccessMessage(
        `Joined workspace ${me.active_workspace?.name ?? "successfully"}. Redirecting...`,
      );
      router.replace("/dashboard");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiClientError
          ? err.message
          : "Unable to accept workspace invitation.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="mx-auto w-full max-w-md">
      <CardHeader>
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Workspace Invitation
        </p>
        <CardTitle as="h1">Accept workspace invite</CardTitle>
        <CardDescription>
          Join a shared team workspace using the email address associated with the invitation.
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleAccept} noValidate>
        <CardContent className="space-y-4">
          {successMessage ? <SuccessBanner message={successMessage} /> : null}
          {errorMessage ? (
            <Notification variant="error" title="Invitation failed" description={errorMessage} />
          ) : null}

          {status === "loading" ? (
            <LoadingState variant="skeleton" rows={2} label="Checking active session..." />
          ) : null}

          {status === "unauthenticated" ? (
            <div className="space-y-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-4 text-sm text-zinc-300">
              <p>
                Sign in with the invited email address (or create a matching account) before
                accepting this workspace invitation.
              </p>
              <div className="flex flex-wrap gap-2">
                <ButtonLink
                  href={`/login?next=${encodeURIComponent(nextUrl)}`}
                  variant="primary"
                >
                  Sign In to Accept
                </ButtonLink>
                <ButtonLink
                  href={`/register?next=${encodeURIComponent(nextUrl)}`}
                  variant="secondary"
                >
                  Create Account
                </ButtonLink>
              </div>
            </div>
          ) : null}

          {status === "authenticated" && auth ? (
            <p className="rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2 text-xs text-zinc-300">
              Signed in as <span className="font-semibold text-zinc-100">{auth.user.email}</span>
            </p>
          ) : null}

          <Input
            label="Invitation token"
            type="text"
            placeholder="Paste invitation token"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            required
          />
        </CardContent>
        {status === "authenticated" ? (
          <CardFooter>
            <Button type="submit" variant="primary" className="w-full" loading={submitting}>
              Join Workspace
            </Button>
          </CardFooter>
        ) : null}
      </form>
    </Card>
  );
}

export default function AcceptInvitePage() {
  return (
    <Suspense fallback={<LoadingState variant="skeleton" rows={3} label="Loading invite..." />}>
      <AcceptInviteInner />
    </Suspense>
  );
}
