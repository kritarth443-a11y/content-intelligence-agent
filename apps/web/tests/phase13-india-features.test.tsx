import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  CreatorModeSelect,
  CurrencyDisplayToggle,
  IndiaLanguageScriptPicker,
  IndicSubtitleStudioBar,
  LowBandwidthUploadNotice,
} from "../components/shared/Phase13Controls";
import { formatEstimatedCost } from "../lib/phase13-india";

describe("Phase 13 India-first UI controls", () => {
  it("renders CreatorModeSelect and switches to education mode", () => {
    const onChange = vi.fn();
    render(<CreatorModeSelect value="general" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Creator Mode"), { target: { value: "education" } });
    expect(onChange).toHaveBeenCalledWith("education");
  });

  it("renders IndiaLanguageScriptPicker with honest pending note for regional languages", () => {
    const onLang = vi.fn();
    const onScript = vi.fn();
    render(
      <IndiaLanguageScriptPicker
        languageMode="tamil"
        scriptStyle="native"
        onLanguageChange={onLang}
        onScriptChange={onScript}
      />,
    );
    expect(screen.getByText("Live benchmark pending")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Script Style"), { target: { value: "romanized" } });
    expect(onScript).toHaveBeenCalledWith("romanized");
  });

  it("switches subtitle script and font in IndicSubtitleStudioBar", () => {
    const onScript = vi.fn();
    const onFont = vi.fn();
    const onPreset = vi.fn();
    render(
      <IndicSubtitleStudioBar
        scriptStyle="native"
        fontFamily="Noto Sans Devanagari"
        onScriptChange={onScript}
        onFontChange={onFont}
        onPresetSelect={onPreset}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Romanized Hinglish" }));
    expect(onScript).toHaveBeenCalledWith("romanized");
    fireEvent.click(screen.getByRole("button", { name: "Hinglish Bold Reels (9:16)" }));
    expect(onPreset).toHaveBeenCalledWith("00000000-0000-4000-9000-000000000005");
  });

  it("formats INR and USD estimates transparently", () => {
    expect(formatEstimatedCost(1.5, "INR", 84)).toBe("₹126.00 est.");
    const onToggle = vi.fn();
    render(
      <CurrencyDisplayToggle amountUsd={1.5} currency="INR" fxRateInrPerUsd={84} onToggle={onToggle} />,
    );
    expect(screen.getByText("₹126.00 est.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "USD ($)" }));
    expect(onToggle).toHaveBeenCalledWith("USD");
  });

  it("shows low-bandwidth retry notice for fallback uploads", () => {
    render(<LowBandwidthUploadNotice mode="api_stream" retrying />);
    expect(screen.getByText(/Low-Bandwidth Retry \/ Resume active/i)).toBeInTheDocument();
  });
});
