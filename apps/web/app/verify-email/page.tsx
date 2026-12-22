"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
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
import { ApiClientError, confirmEmailVerification } from "@/lib/api-client";

function VerifyEmailInner() {
  const searchParams = useSearchParams();
  const authCtx = useOptionalAuth();
  const queryToken = searchParams.get("token") ?? "";
  const autoAttemptedRef = useRef(false);

  const [token, setToken] = useState(queryToken);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const runVerification = useCallback(
    async (rawToken: string) => {
      if (!rawToken.trim()) {
        setErrorMessage("A verification token is required.");
        return;
      }
      setSubmitting(true);
      setErrorMessage(null);
      try {
        const res = await confirmEmailVerification(rawToken.trim());
        setSuccessMessage(res.message);
        if (authCtx?.status === "authenticated") {
          await authCtx.refreshAuth();
        }
      } catch (err) {
        setErrorMessage(
          err instanceof ApiClientError
            ? err.message
            : "Verification failed. The link may have expired.",
        );
      } finally {
        setSubmitting(false);
      }
    },
    [authCtx],
  );

  useEffect(() => {
    if (queryToken && !autoAttemptedRef.current) {
      autoAttemptedRef.current = true;
      void runVerification(queryToken);
    }
  }, [queryToken, runVerification]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void runVerification(token);
  }

  return (
    <Card className="mx-auto w-full max-w-md">
      <CardHeader>
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Email Verification
        </p>
        <CardTitle as="h1">Verify your email address</CardTitle>
        <CardDescription>
          Confirm your email ownership to remove account verification warnings.
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit} noValidate>
        <CardContent className="space-y-4">
          {successMessage ? (
            <div className="space-y-3">
              <SuccessBanner message={successMessage} />
              <div className="flex flex-wrap gap-2">
                <ButtonLink href="/dashboard" variant="primary">
                  Open Dashboard
                </ButtonLink>
                <ButtonLink href="/login" variant="secondary">
                  Sign In
                </ButtonLink>
              </div>
            </div>
          ) : (
            <>
              {errorMessage ? (
                <Notification
                  variant="error"
                  title="Verification error"
                  description={errorMessage}
                />
              ) : null}
              <Input
                label="Verification token"
                type="text"
                placeholder="Paste your email verification token"
                value={token}
                onChange={(event) => setToken(event.target.value)}
                required
              />
            </>
          )}
        </CardContent>
        {!successMessage ? (
          <CardFooter>
            <Button type="submit" variant="primary" className="w-full" loading={submitting}>
              Verify Email
            </Button>
          </CardFooter>
        ) : null}
      </form>
    </Card>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<LoadingState variant="skeleton" rows={3} label="Verifying email..." />}>
      <VerifyEmailInner />
    </Suspense>
  );
}
