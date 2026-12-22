import { Suspense } from "react";
import { RegisterForm } from "@/components/auth";
import { LoadingState } from "@/components/ui";

export default function RegisterPage() {
  return (
    <Suspense
      fallback={<LoadingState variant="skeleton" rows={3} label="Loading registration..." />}
    >
      <RegisterForm />
    </Suspense>
  );
}
