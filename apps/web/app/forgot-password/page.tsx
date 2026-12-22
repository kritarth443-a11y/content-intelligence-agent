"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import { ApiClientError, forgotPassword } from "@/lib/api-client";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!email.trim()) {
      setErrorMessage("Enter your account email address.");
      return;
    }

    setSubmitting(true);
    try {
      const response = await forgotPassword(email.trim());
      setSuccessMessage(response.message);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiClientError
          ? err.message
          : "Unable to process password reset request right now.",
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
        <CardTitle as="h1">Forgot your password?</CardTitle>
        <CardDescription>
          Enter your email address and we will send reset instructions if an account matches.
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit} noValidate>
        <CardContent className="space-y-4">
          {successMessage ? <SuccessBanner message={successMessage} /> : null}
          {errorMessage ? (
            <Notification variant="error" title="Request failed" description={errorMessage} />
          ) : null}

          <Input
            label="Email address"
            type="email"
            autoComplete="email"
            placeholder="you@studio.example"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />

          <p className="text-xs text-zinc-400">
            Remembered your password?{" "}
            <Link
              href="/login"
              className="font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              Back to Sign In
            </Link>
          </p>
        </CardContent>
        <CardFooter>
          <Button type="submit" variant="primary" className="w-full" loading={submitting}>
            Send Reset Instructions
          </Button>
        </CardFooter>
      </form>
    </Card>
  );
}
