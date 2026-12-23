export type CreatorMode = "general" | "education" | "podcast" | "local_business";

export type LanguageMode =
  | "auto"
  | "english"
  | "hindi"
  | "hinglish"
  | "tamil"
  | "telugu"
  | "bengali"
  | "marathi"
  | "kannada"
  | "malayalam"
  | "gujarati";

export type ScriptStyle = "native" | "romanized" | "bilingual";

export type DisplayCurrency = "USD" | "INR";

export const DEFAULT_INR_PER_USD = 84;

export const CREATOR_MODE_OPTIONS: ReadonlyArray<{
  value: CreatorMode;
  label: string;
  hint: string;
}> = [
  { value: "general", label: "General", hint: "Balanced short-form clips across any topic." },
  {
    value: "education",
    label: "Education / Coaching",
    hint: "Preserves formulas, derivations, and complete teaching steps.",
  },
  { value: "podcast", label: "Podcast / Interview", hint: "Long bilingual discussion context." },
  {
    value: "local_business",
    label: "Local Business",
    hint: "Clean brand-safe clips and offer/FAQ CTAs.",
  },
];

export const LANGUAGE_MODE_OPTIONS: ReadonlyArray<{
  value: LanguageMode;
  label: string;
  note?: string;
}> = [
  { value: "auto", label: "Auto Detect" },
  { value: "english", label: "English (India)" },
  { value: "hindi", label: "Hindi" },
  { value: "hinglish", label: "Hinglish (Code-Switched)" },
  { value: "tamil", label: "Tamil", note: "Live benchmark pending" },
  { value: "telugu", label: "Telugu", note: "Live benchmark pending" },
  { value: "bengali", label: "Bengali", note: "Live benchmark pending" },
  { value: "marathi", label: "Marathi", note: "Live benchmark pending" },
  { value: "kannada", label: "Kannada", note: "Live benchmark pending" },
  { value: "malayalam", label: "Malayalam", note: "Live benchmark pending" },
  { value: "gujarati", label: "Gujarati", note: "Live benchmark pending" },
];

export const SCRIPT_STYLE_OPTIONS: ReadonlyArray<{ value: ScriptStyle; label: string }> = [
  { value: "native", label: "Native Script" },
  { value: "romanized", label: "Romanized Hinglish" },
];

export const INDIC_FONT_OPTIONS: readonly string[] = [
  "Noto Sans Devanagari",
  "Noto Sans Tamil",
  "Noto Sans Telugu",
  "Noto Sans Bengali",
  "Noto Sans Gujarati",
  "Noto Sans Kannada",
  "Noto Sans Malayalam",
];

export const INDIA_SYSTEM_PRESETS: ReadonlyArray<{ id: string; name: string; aspect: string }> = [
  { id: "00000000-0000-4000-9000-000000000005", name: "Hinglish Bold Reels (9:16)", aspect: "9:16" },
  {
    id: "00000000-0000-4000-9000-000000000006",
    name: "EdTech Clean Explainer (16:9)",
    aspect: "16:9",
  },
];

export function formatEstimatedCost(
  amountUsd: number,
  currency: DisplayCurrency,
  fxRateInrPerUsd: number = DEFAULT_INR_PER_USD,
): string {
  const safeUsd = Number.isFinite(amountUsd) ? Math.max(0, amountUsd) : 0;
  if (currency === "INR") {
    const safeFx = Number.isFinite(fxRateInrPerUsd) && fxRateInrPerUsd > 0 ? fxRateInrPerUsd : DEFAULT_INR_PER_USD;
    return `₹${(safeUsd * safeFx).toFixed(2)} est.`;
  }
  return `$${safeUsd.toFixed(4)} est.`;
}
