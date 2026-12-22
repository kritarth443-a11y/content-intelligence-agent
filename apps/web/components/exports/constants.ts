import type {
  ApiCaptionStyle,
  ApiExportAspectRatio,
  ApiExportBackgroundStyle,
  ApiExportJobStatus,
  ApiExportLogoPlacement,
  ApiExportOutputFormat,
  ApiExportQualityPreset,
  ApiExportResolution,
} from "@/lib/api-client";

export const EXPORT_POLL_INTERVAL_MS = 2000;

export const ACTIVE_EXPORT_STATUSES = new Set<ApiExportJobStatus>([
  "queued",
  "processing",
  "verifying",
  "retrying",
]);

export const ALLOWLISTED_FONTS = [
  "DejaVu Sans",
  "Liberation Sans",
  "Noto Sans",
  "Arial",
  "Inter",
] as const;

export const ASPECT_RATIO_OPTIONS: ReadonlyArray<{
  value: ApiExportAspectRatio;
  label: string;
  hint: string;
}> = [
  { value: "9:16", label: "9:16 Vertical", hint: "Shorts, Reels, TikTok" },
  { value: "16:9", label: "16:9 Widescreen", hint: "YouTube & LinkedIn" },
  { value: "1:1", label: "1:1 Square", hint: "Social feed card" },
];

export const RESOLUTION_OPTIONS: ReadonlyArray<{
  value: ApiExportResolution;
  label: string;
}> = [
  { value: "720p", label: "720p HD" },
  { value: "1080p", label: "1080p Full HD" },
  { value: "2160p", label: "2160p 4K" },
];

export const OUTPUT_FORMAT_OPTIONS: ReadonlyArray<{
  value: ApiExportOutputFormat;
  label: string;
}> = [
  { value: "mp4", label: "MP4 (H.264 / AAC)" },
  { value: "mov", label: "MOV (QuickTime H.264)" },
  { value: "webm", label: "WebM (VP9 / Opus)" },
];

export const QUALITY_PRESET_OPTIONS: ReadonlyArray<{
  value: ApiExportQualityPreset;
  label: string;
  hint: string;
}> = [
  { value: "draft", label: "Draft", hint: "Fast preview encode" },
  { value: "standard", label: "Standard", hint: "Balanced size & clarity" },
  { value: "high", label: "High", hint: "Max crispness" },
];

export const BACKGROUND_STYLE_OPTIONS: ReadonlyArray<{
  value: ApiExportBackgroundStyle;
  label: string;
}> = [
  { value: "crop_fill", label: "Crop & Fill Frame" },
  { value: "fit_blur", label: "Fit + Blurred Background" },
  { value: "fit_solid", label: "Fit + Solid Canvas" },
];

export const LOGO_PLACEMENT_OPTIONS: ReadonlyArray<{
  value: ApiExportLogoPlacement;
  label: string;
}> = [
  { value: "none", label: "No Logo Overlay" },
  { value: "top_left", label: "Top Left" },
  { value: "top_right", label: "Top Right" },
  { value: "bottom_left", label: "Bottom Left" },
  { value: "bottom_right", label: "Bottom Right" },
];

export const SUBTITLE_ALIGNMENT_OPTIONS: ReadonlyArray<{
  value: ApiCaptionStyle["alignment"];
  label: string;
}> = [
  { value: "bottom", label: "Bottom" },
  { value: "middle", label: "Middle" },
  { value: "top", label: "Top" },
];

export const DEFAULT_CAPTION_STYLE: ApiCaptionStyle = {
  font_family: "DejaVu Sans",
  font_size: 52,
  bold: true,
  uppercase: false,
  primary_color: "#FFFFFF",
  outline_color: "#000000",
  back_color: "#09090B",
  outline_width: 3,
  shadow: 1,
  alignment: "bottom",
  margin_v: 160,
  max_chars_per_line: 26,
  max_lines: 2,
};

export const EXPORT_STATUS_CLASSES: Record<ApiExportJobStatus, string> = {
  queued: "border-zinc-700 bg-zinc-800/80 text-zinc-200",
  processing: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  verifying: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  retrying: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  completed: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  failed: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  cancelled: "border-zinc-700 bg-zinc-900 text-zinc-400",
};

export const QUALITY_CHECK_LABELS: Record<string, string> = {
  file_integrity: "File Integrity & Non-Zero Output",
  timestamps_and_duration: "Timestamps & Duration Consistency",
  av_sync: "Audio/Video Stream Sync",
  subtitle_timing: "Subtitle Cue Bounds & Non-Overlap",
  aspect_ratio_and_dimensions: "Even Dimensions & Aspect Ratio",
  encoding_quality: "Codec & Pixel Format Compatibility",
};
