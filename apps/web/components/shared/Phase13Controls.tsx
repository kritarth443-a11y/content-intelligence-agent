"use client";

import React from "react";
import {
  CREATOR_MODE_OPTIONS,
  INDIC_FONT_OPTIONS,
  INDIA_SYSTEM_PRESETS,
  LANGUAGE_MODE_OPTIONS,
  SCRIPT_STYLE_OPTIONS,
  formatEstimatedCost,
  type CreatorMode,
  type DisplayCurrency,
  type LanguageMode,
  type ScriptStyle,
} from "../../lib/phase13-india";

export function CreatorModeSelect({
  value,
  onChange,
}: {
  value: CreatorMode;
  onChange: (next: CreatorMode) => void;
}) {
  const selected = CREATOR_MODE_OPTIONS.find((opt) => opt.value === value);
  return (
    <div className="space-y-1">
      <label htmlFor="creator-mode-select" className="block text-sm font-medium text-zinc-200">
        Creator Mode
      </label>
      <select
        id="creator-mode-select"
        value={value}
        onChange={(e) => onChange(e.target.value as CreatorMode)}
        className="w-full rounded-md border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100"
      >
        {CREATOR_MODE_OPTIONS.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
      {selected ? <p className="text-xs text-zinc-400">{selected.hint}</p> : null}
    </div>
  );
}

export function IndiaLanguageScriptPicker({
  languageMode,
  scriptStyle,
  onLanguageChange,
  onScriptChange,
}: {
  languageMode: LanguageMode;
  scriptStyle: ScriptStyle;
  onLanguageChange: (next: LanguageMode) => void;
  onScriptChange: (next: ScriptStyle) => void;
}) {
  const selectedLang = LANGUAGE_MODE_OPTIONS.find((l) => l.value === languageMode);
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="space-y-1">
        <label htmlFor="language-mode-select" className="block text-xs font-medium text-zinc-300">
          Language Mode
        </label>
        <select
          id="language-mode-select"
          value={languageMode}
          onChange={(e) => onLanguageChange(e.target.value as LanguageMode)}
          className="w-full rounded-md border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-sm text-zinc-100"
        >
          {LANGUAGE_MODE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        {selectedLang?.note ? (
          <p className="text-[11px] text-amber-300">{selectedLang.note}</p>
        ) : null}
      </div>
      <div className="space-y-1">
        <label htmlFor="script-style-select" className="block text-xs font-medium text-zinc-300">
          Script Style
        </label>
        <select
          id="script-style-select"
          value={scriptStyle}
          onChange={(e) => onScriptChange(e.target.value as ScriptStyle)}
          className="w-full rounded-md border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-sm text-zinc-100"
        >
          {SCRIPT_STYLE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

export function IndicSubtitleStudioBar({
  scriptStyle,
  fontFamily,
  onScriptChange,
  onFontChange,
  onPresetSelect,
}: {
  scriptStyle: ScriptStyle;
  fontFamily: string;
  onScriptChange: (next: ScriptStyle) => void;
  onFontChange: (nextFont: string) => void;
  onPresetSelect?: (presetId: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-zinc-800 bg-zinc-900/60 p-3">
      <div className="flex items-center gap-1" role="group" aria-label="Subtitle script switcher">
        {SCRIPT_STYLE_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            type="button"
            aria-pressed={scriptStyle === opt.value}
            onClick={() => onScriptChange(opt.value)}
            className={`rounded px-2.5 py-1 text-xs font-medium ${
              scriptStyle === opt.value
                ? "bg-indigo-600 text-white"
                : "bg-zinc-800 text-zinc-300 hover:bg-zinc-700"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>
      <label className="flex items-center gap-2 text-xs text-zinc-300">
        Font
        <select
          aria-label="Indic font family"
          value={fontFamily}
          onChange={(e) => onFontChange(e.target.value)}
          className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-zinc-100"
        >
          {INDIC_FONT_OPTIONS.map((font) => (
            <option key={font} value={font}>
              {font}
            </option>
          ))}
        </select>
      </label>
      {onPresetSelect
        ? INDIA_SYSTEM_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              onClick={() => onPresetSelect(preset.id)}
              className="rounded border border-zinc-700 px-2 py-1 text-xs text-zinc-200 hover:bg-zinc-800"
            >
              {preset.name}
            </button>
          ))
        : null}
    </div>
  );
}

export function CurrencyDisplayToggle({
  amountUsd,
  currency,
  fxRateInrPerUsd,
  onToggle,
}: {
  amountUsd: number;
  currency: DisplayCurrency;
  fxRateInrPerUsd: number;
  onToggle: (next: DisplayCurrency) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-zinc-800 bg-zinc-950 px-3 py-2">
      <div>
        <p className="text-sm font-semibold text-zinc-100">
          {formatEstimatedCost(amountUsd, currency, fxRateInrPerUsd)}
        </p>
        <p className="text-[11px] text-zinc-400">
          Configurable estimate ({fxRateInrPerUsd.toFixed(2)} INR/USD) — not a live forex quote.
        </p>
      </div>
      <div className="flex gap-1" role="group" aria-label="Currency display toggle">
        {(["INR", "USD"] as const).map((code) => (
          <button
            key={code}
            type="button"
            aria-pressed={currency === code}
            onClick={() => onToggle(code)}
            className={`rounded px-2 py-1 text-xs font-medium ${
              currency === code ? "bg-indigo-600 text-white" : "bg-zinc-800 text-zinc-300"
            }`}
          >
            {code === "INR" ? "INR (₹)" : "USD ($)"}
          </button>
        ))}
      </div>
    </div>
  );
}

export function LowBandwidthUploadNotice({
  mode,
  retrying,
}: {
  mode: "direct_r2_presigned" | "api_stream";
  retrying?: boolean;
}) {
  return (
    <p className="rounded border border-zinc-800 bg-zinc-900/70 px-3 py-1.5 text-xs text-zinc-300">
      {mode === "direct_r2_presigned"
        ? "Direct-to-R2 low-bandwidth upload enabled."
        : "Using resumable API stream upload fallback."}
      {retrying ? " Low-Bandwidth Retry / Resume active…" : ""}
    </p>
  );
}
