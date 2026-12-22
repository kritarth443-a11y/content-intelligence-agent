import { Suspense } from "react";
import { LoginForm } from "@/components/auth";
import { LoadingState } from "@/components/ui";

export default function LoginPage() {
  return (
    <Suspense fallback={<LoadingState variant="skeleton" rows={3} label="Loading sign in..." />}>
      <LoginForm />
    </Suspense>
  );
}
