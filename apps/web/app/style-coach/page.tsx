"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { StyleCoachView } from "@/components/style-coach";
import { LoadingState } from "@/components/ui";

function StyleCoachRouteInner() {
  const searchParams = useSearchParams();
  const projectId = searchParams.get("project") ?? undefined;
  const videoId = searchParams.get("video") ?? undefined;
  const tabParam = searchParams.get("tab");
  const initialTab =
    tabParam === "blueprints" || tabParam === "coaching" ? tabParam : undefined;

  return (
    <StyleCoachView
      initialProjectId={projectId}
      initialVideoId={videoId}
      initialTab={initialTab}
    />
  );
}

export default function StyleCoachPage() {
  return (
    <Suspense
      fallback={<LoadingState variant="skeleton" rows={4} label="Loading Style Coach..." />}
    >
      <StyleCoachRouteInner />
    </Suspense>
  );
}
