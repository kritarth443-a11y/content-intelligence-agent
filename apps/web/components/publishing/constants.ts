import type {
  ApiCTAOption,
  ApiCaptionSet,
  ApiDescriptionDraft,
  ApiHashtagSet,
  ApiHookOption,
  ApiPublishingApprovalStatus,
  ApiPublishingPlatform,
  ApiPublishingTone,
  ApiPublishingVideoPurpose,
  ApiTitleOption,
} from "@/lib/api-client";

export interface PlatformMeta {
  id: ApiPublishingPlatform;
  label: string;
  shortLabel: string;
  softTitleLimit: number;
  softCaptionLimit: number;
  maxHashtags: number;
}

export const PUBLISHING_PLATFORMS: readonly PlatformMeta[] = [
  {
    id: "youtube_shorts",
    label: "YouTube Shorts",
    shortLabel: "YT Shorts",
    softTitleLimit: 100,
    softCaptionLimit: 1000,
    maxHashtags: 5,
  },
  {
    id: "instagram_reels",
    label: "Instagram Reels",
    shortLabel: "IG Reels",
    softTitleLimit: 120,
    softCaptionLimit: 2200,
    maxHashtags: 8,
  },
  {
    id: "tiktok",
    label: "TikTok",
    shortLabel: "TikTok",
    softTitleLimit: 150,
    softCaptionLimit: 2200,
    maxHashtags: 6,
  },
  {
    id: "linkedin",
    label: "LinkedIn",
    shortLabel: "LinkedIn",
    softTitleLimit: 150,
    softCaptionLimit: 3000,
    maxHashtags: 5,
  },
  {
    id: "youtube_long",
    label: "YouTube Video",
    shortLabel: "YT Long",
    softTitleLimit: 100,
    softCaptionLimit: 5000,
    maxHashtags: 5,
  },
  {
    id: "x_twitter",
    label: "X (Twitter)",
    shortLabel: "X",
    softTitleLimit: 280,
    softCaptionLimit: 280,
    maxHashtags: 3,
  },
] as const;

export const PLATFORM_META_BY_ID: Record<string, PlatformMeta> = Object.fromEntries(
  PUBLISHING_PLATFORMS.map((item) => [item.id, item]),
);

export const VIDEO_PURPOSE_OPTIONS: readonly {
  value: ApiPublishingVideoPurpose;
  label: string;
}[] = [
  { value: "educational", label: "Educational" },
  { value: "tutorial", label: "Tutorial / Walkthrough" },
  { value: "product_demo", label: "Product Demo" },
  { value: "podcast_interview", label: "Podcast / Interview" },
  { value: "commentary", label: "Commentary" },
  { value: "storytelling", label: "Storytelling" },
  { value: "news_analysis", label: "News Analysis" },
  { value: "general", label: "General" },
] as const;

export const TONE_OPTIONS: readonly {
  value: ApiPublishingTone;
  label: string;
}[] = [
  { value: "informative", label: "Informative" },
  { value: "conversational", label: "Conversational" },
  { value: "direct", label: "Direct" },
  { value: "neutral", label: "Neutral" },
] as const;

export const APPROVAL_BADGE_CLASSES: Record<ApiPublishingApprovalStatus, string> = {
  draft: "border-zinc-700 bg-zinc-800/80 text-zinc-200",
  approved: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  needs_revision: "border-amber-500/40 bg-amber-500/15 text-amber-300",
};

export const APPROVAL_LABELS: Record<ApiPublishingApprovalStatus, string> = {
  draft: "Draft",
  approved: "Approved",
  needs_revision: "Needs Revision",
};

export const CLIENT_SPAM_HASHTAGS = new Set<string>([
  "#viral",
  "#fyp",
  "#foryou",
  "#foryoupage",
  "#trending",
  "#explore",
  "#explorepage",
  "#follow4follow",
  "#like4like",
  "#sub4sub",
  "#blowthisup",
  "#viraltiktok",
  "#reelsviral",
  "#viralvideo",
  "#f4f",
  "#l4l",
  "#followme",
  "#trendingnow",
]);

export function computeLiveLimitStatus(
  text: string,
  softLimit: number,
): { charCount: number; status: "within_limit" | "near_limit" | "over_limit" } {
  const charCount = text.trim().length;
  if (charCount > softLimit) {
    return { charCount, status: "over_limit" };
  }
  const nearThreshold = Math.max(1, Math.floor(softLimit * 0.85));
  if (charCount > nearThreshold) {
    return { charCount, status: "near_limit" };
  }
  return { charCount, status: "within_limit" };
}

export function limitBadgeClass(status: "within_limit" | "near_limit" | "over_limit"): string {
  if (status === "over_limit") {
    return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  }
  if (status === "near_limit") {
    return "border-amber-500/40 bg-amber-500/15 text-amber-300";
  }
  return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below
    }
  }
  if (typeof document === "undefined") {
    return false;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    document.body.removeChild(area);
  }
}

export function triggerBlobDownload(
  content: string,
  filename: string,
  mediaType: string,
): void {
  if (typeof document === "undefined" || typeof URL === "undefined") {
    return;
  }
  const blob = new Blob([content], { type: mediaType });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(objectUrl);
}

export function buildFullBundleCopyText(params: {
  clipTitle: string;
  hooks: ApiHookOption[];
  titles: ApiTitleOption[];
  captions: ApiCaptionSet | null;
  description: ApiDescriptionDraft | null;
  hashtags: ApiHashtagSet | null;
  ctas: ApiCTAOption[];
}): string {
  const lines: string[] = [
    `CLIP: ${params.clipTitle || "Approved Clip"}`,
    "",
    "HOOKS:",
    ...params.hooks.map((h, idx) => `${idx + 1}. [${h.style}] ${h.text}`),
    "",
    "TITLES:",
    ...params.titles.map((t) => `- (${t.platform}) ${t.text}`),
    "",
  ];
  if (params.captions) {
    lines.push(
      "CAPTIONS:",
      `[Short] ${params.captions.short.text}`,
      `[Long] ${params.captions.long.text}`,
      `[Informative] ${params.captions.informative.text}`,
      `[Conversational] ${params.captions.conversational.text}`,
      "",
    );
  }
  if (params.description) {
    lines.push("DESCRIPTION:", params.description.text, "");
  }
  if (params.hashtags) {
    lines.push(
      "HASHTAGS:",
      params.hashtags.tags.map((item) => item.tag).join(" "),
      "",
    );
  }
  lines.push(
    "CTAS:",
    ...params.ctas.map((c) => `- [${c.cta_type}] ${c.text}`),
  );
  return lines.join("\n").trim();
}
