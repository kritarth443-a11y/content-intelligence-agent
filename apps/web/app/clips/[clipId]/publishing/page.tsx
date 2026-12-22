import { PublishingView } from "@/components/publishing";

interface ClipPublishingPageProps {
  params: Promise<{ clipId: string }>;
  searchParams?: Promise<{ project?: string; video?: string }>;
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

export default async function ClipPublishingPage({
  params,
  searchParams,
}: ClipPublishingPageProps) {
  const { clipId } = await params;
  const resolvedSearch = searchParams ? await searchParams : undefined;
  return (
    <PublishingView
      initialClipId={sanitizeToken(clipId)}
      initialProjectId={sanitizeToken(resolvedSearch?.project) || undefined}
      initialVideoId={sanitizeToken(resolvedSearch?.video) || undefined}
    />
  );
}
