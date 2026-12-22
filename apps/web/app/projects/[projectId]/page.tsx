import { ProjectDetailsView } from "@/components/project-details";

export interface ProjectDetailPageProps {
  params: Promise<{ projectId: string }>;
  searchParams?: Promise<{ job?: string }>;
}

function sanitizeToken(rawValue: string | undefined): string {
  if (!rawValue) {
    return "";
  }
  let decoded = rawValue;
  try {
    decoded = decodeURIComponent(rawValue);
  } catch {
    decoded = rawValue;
  }

  return decoded
    .replace(/[\u0000-\u001F\u007F]/g, "")
    .trim()
    .slice(0, 64);
}

export default async function ProjectDetailPage({ params, searchParams }: ProjectDetailPageProps) {
  const { projectId } = await params;
  const resolvedSearch = searchParams ? await searchParams : undefined;
  const safeProjectId = sanitizeToken(projectId) || "unknown-project";
  const safeJobId = sanitizeToken(resolvedSearch?.job) || undefined;

  return <ProjectDetailsView projectId={safeProjectId} initialJobId={safeJobId} />;
}
