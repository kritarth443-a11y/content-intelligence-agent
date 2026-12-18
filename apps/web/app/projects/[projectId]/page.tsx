import { ProjectDetailsView } from "@/components/project-details";

export interface ProjectDetailPageProps {
  params: Promise<{ projectId: string }>;
}

function sanitizeProjectId(rawProjectId: string): string {
  let decoded = rawProjectId;
  try {
    decoded = decodeURIComponent(rawProjectId);
  } catch {
    decoded = rawProjectId;
  }

  const stripped = decoded.replace(/[\u0000-\u001F\u007F]/g, "").trim();
  if (!stripped) {
    return "unknown-project";
  }
  return stripped.slice(0, 64);
}

export default async function ProjectDetailPage({ params }: ProjectDetailPageProps) {
  const { projectId } = await params;
  const safeProjectId = sanitizeProjectId(projectId);

  return <ProjectDetailsView projectId={safeProjectId} />;
}
