"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth/AuthContext";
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
} from "@/components/ui";
import { ApiClientError, sanitizeNextRedirect } from "@/lib/api-client";

export function RegisterForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { register } = useAuth();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const nextTarget = sanitizeNextRedirect(searchParams.get("next"), "/dashboard");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);

    if (!fullName.trim() || !email.trim()) {
      setErrorMessage("Full name and email address are required.");
      return;
    }
    if (password.length < 10) {
      setErrorMessage("Password must be at least 10 characters with mixed character types.");
      return;
    }

    setSubmitting(true);
    try {
      await register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        workspace_name: workspaceName.trim() || null,
      });
      router.replace(nextTarget);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage(
          "Unable to create account right now. Verify backend connectivity and try again.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="mx-auto w-full max-w-md">
      <CardHeader>
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Content Intelligence
        </p>
        <CardTitle as="h1">Create your account</CardTitle>
        <CardDescription>
          Includes a personal Free-tier workspace isolated to your projects and team.
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit} noValidate>
        <CardContent className="space-y-4">
          {errorMessage ? (
            <Notification variant="error" title="Registration failed" description={errorMessage} />
          ) : null}

          <Input
            label="Full name"
            type="text"
            autoComplete="name"
            placeholder="Alex Rivera"
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            required
          />

          <Input
            label="Email address"
            type="email"
            autoComplete="email"
            placeholder="alex@studio.example"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />

          <Input
            label="Password"
            type="password"
            autoComplete="new-password"
            placeholder="Minimum 10 characters"
            hint="Use at least 10 characters including upper/lowercase, numbers, or symbols."
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />

          <Input
            label="Workspace name (optional)"
            type="text"
            placeholder="e.g. Creator Studio"
            hint="Defaults to a personal workspace if left blank."
            value={workspaceName}
            onChange={(event) => setWorkspaceName(event.target.value)}
          />

          <p className="text-xs text-zinc-400">
            Already have an account?{" "}
            <Link
              href={`/login${nextTarget !== "/dashboard" ? `?next=${encodeURIComponent(nextTarget)}` : ""}`}
              className="font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              Sign in
            </Link>
          </p>
        </CardContent>
        <CardFooter>
          <Button type="submit" variant="primary" className="w-full" loading={submitting}>
            Create Account
          </Button>
        </CardFooter>
      </form>
    </Card>
  );
}
