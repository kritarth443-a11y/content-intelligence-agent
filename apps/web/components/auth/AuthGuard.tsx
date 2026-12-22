"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/components/auth/AuthContext";
import { ButtonLink, Card, CardContent, CardDescription, CardHeader, CardTitle, LoadingState, Notification } from "@/components/ui";
import { sanitizeNextRedirect } from "@/lib/api-client";
import { isPublicAuthRoute } from "@/lib/navigation";

export interface AuthGuardProps {
  children: ReactNode;
}

export function AuthGuard({ children }: AuthGuardProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { status, error } = useAuth();

  const isPublic = isPublicAuthRoute(pathname);
  const safeNext = sanitizeNextRedirect(pathname, "/dashboard");
  const loginHref = `/login?next=${encodeURIComponent(safeNext)}`;

  useEffect(() => {
    if (!isPublic && status === "unauthenticated") {
      router.replace(loginHref);
    }
  }, [isPublic, status, loginHref, router]);

  if (isPublic || status === "authenticated") {
    return <>{children}</>;
  }

  if (status === "loading") {
    return (
      <div className="mx-auto max-w-3xl py-8">
        <LoadingState variant="skeleton" rows={4} label="Checking workspace session..." />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-lg py-10">
      <Card>
        <CardHeader>
          <CardTitle as="h1">Sign in required</CardTitle>
          <CardDescription>
            Sign in to access your workspace videos, AI analysis, clips, and exports.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {error ? (
            <Notification
              variant="warning"
              title="Session check unavailable"
              description={error}
            />
          ) : null}
          <div className="flex flex-wrap gap-3">
            <ButtonLink href={loginHref} variant="primary">
              Sign In
            </ButtonLink>
            <ButtonLink href="/register" variant="secondary">
              Create Account
            </ButtonLink>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
