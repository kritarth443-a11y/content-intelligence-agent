"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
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
import { ApiClientError, resetPassword } from "@/lib/api-client";

function ResetPasswordInner() {
  const searchParams = useSearchParams();
  const initialToken = searchParams.get("token") ?? "";

  const [token, setToken] = useState(initialToken);
  const [newPassword, setNewPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!token.trim()) {
      setErrorMessage("A password reset token is required.");
      return;
    }
    if (newPassword.length < 10) {
      setErrorMessage("New password must be at least 10 characters.");
      return;
    }

    setSubmitting(true);
    try {
      const response = await resetPassword(token.trim(), newPassword);
      setSuccessMessage(response.message);
      setNewPassword("");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiClientError
          ? err.message
          : "Unable to reset password right now.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="mx-auto w-full max-w-md">
      <CardHeader>
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Account Recovery
        </p>
        <CardTitle as="h1">Set a new password</CardTitle>
        <CardDescription>
          Confirm your one-time reset token and choose a new password. Existing sessions will be
          revoked.
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit} noValidate>
        <CardContent className="space-y-4">
          {successMessage ? (
            <div className="space-y-3">
              <SuccessBanner message={successMessage} />
              <ButtonLink href="/login" variant="primary" className="w-full">
                Continue to Sign In
              </ButtonLink>
            </div>
          ) : (
            <>
              {errorMessage ? (
                <Notification variant="error" title="Reset failed" description={errorMessage} />
              ) : null}

              {!initialToken ? (
                <Input
                  label="Reset token"
                  type="text"
                  placeholder="Paste your one-time reset token"
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                  required
                />
              ) : null}

              <Input
                label="New password"
                type="password"
                autoComplete="new-password"
                placeholder="Minimum 10 characters"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                required
              />
            </>
          )}

          <p className="text-xs text-zinc-400">
            <Link
              href="/login"
              className="text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              Return to Sign In
            </Link>
          </p>
        </CardContent>
        {!successMessage ? (
          <CardFooter>
            <Button type="submit" variant="primary" className="w-full" loading={submitting}>
              Update Password
            </Button>
          </CardFooter>
        ) : null}
      </form>
    </Card>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<LoadingState variant="skeleton" rows={3} label="Loading reset form..." />}>
      <ResetPasswordInner />
    </Suspense>
  );
}
