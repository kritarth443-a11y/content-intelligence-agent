"use client";

import { useId, useState, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
import { BillingQuotasTab } from "@/components/settings/BillingQuotasTab";
import { CostManagementPanel } from "@/components/settings/CostManagementPanel";
import { ProfileSecurityTab } from "@/components/settings/ProfileSecurityTab";
import { WorkspaceMembersTab } from "@/components/settings/WorkspaceMembersTab";
import { OpsHealthPanel } from "@/components/ops/OpsHealthPanel";
import { useDevPreview } from "@/components/shell";
import { HealthStatusCard } from "@/components/HealthStatusCard";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  SuccessBanner,
} from "@/components/ui";
import {
  DEV_FIXTURE_DEFAULT_SETTINGS,
  DEV_FIXTURE_WORKSPACE_PROFILE,
} from "@/lib/dev-fixtures";
import type {
  AspectRatioOption,
  SubtitlePosition,
  SubtitleStylePreset,
  WorkspaceSettings,
} from "@/lib/types/domain";

interface SettingsValidationErrors {
  minSecError?: string;
  maxSecError?: string;
}

type SettingsTabId = "defaults" | "profile" | "members" | "billing" | "costs" | "ops";

const SETTINGS_TABS: readonly { id: SettingsTabId; label: string; requiredPerm?: string }[] = [
  { id: "defaults", label: "Workspace & Clip Defaults" },
  { id: "profile", label: "Profile & Security" },
  { id: "members", label: "Members & Access" },
  { id: "billing", label: "Plan & Quotas" },
  { id: "costs", label: "Cost & Caps", requiredPerm: "usage.read" },
  { id: "ops", label: "Operations & DLQ", requiredPerm: "audit.read" },
];

const ASPECT_RATIO_OPTIONS: { value: AspectRatioOption; label: string }[] = [
  { value: "9:16", label: "9:16 Vertical (Shorts / Reels / TikTok)" },
  { value: "1:1", label: "1:1 Square" },
  { value: "16:9", label: "16:9 Landscape" },
];

const SUBTITLE_STYLE_OPTIONS: { value: SubtitleStylePreset; label: string }[] = [
  { value: "clean_sans", label: "Clean Minimal" },
  { value: "bold_creator", label: "Bold Keyword Highlight" },
  { value: "minimal_caption", label: "Subtle Caption Bar" },
];

const SUBTITLE_POSITION_OPTIONS: { value: SubtitlePosition; label: string }[] = [
  { value: "bottom", label: "Bottom Safe Zone" },
  { value: "middle", label: "Lower Center" },
];

function validateClipLengthBounds(
  minRaw: string,
  maxRaw: string,
): { minSec: number | null; maxSec: number | null; errors: SettingsValidationErrors } {
  const minParsed = Number.parseInt(minRaw, 10);
  const maxParsed = Number.parseInt(maxRaw, 10);
  const errors: SettingsValidationErrors = {};

  if (!Number.isFinite(minParsed) || minParsed < 5 || minParsed > 299) {
    errors.minSecError = "Minimum clip length must be between 5 and 299 seconds.";
  }

  if (!Number.isFinite(maxParsed) || maxParsed < 10 || maxParsed > 300) {
    errors.maxSecError = "Maximum clip length must be between 10 and 300 seconds.";
  }

  if (
    !errors.minSecError &&
    !errors.maxSecError &&
    Number.isFinite(minParsed) &&
    Number.isFinite(maxParsed) &&
    minParsed >= maxParsed
  ) {
    errors.maxSecError = "Maximum clip length must be greater than minimum clip length.";
  }

  return {
    minSec: errors.minSecError ? null : minParsed,
    maxSec: errors.maxSecError ? null : maxParsed,
    errors,
  };
}

export function SettingsView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;

  const [activeTab, setActiveTab] = useState<SettingsTabId>("defaults");
  const aspectRatioId = useId();
  const subtitleStyleId = useId();
  const subtitlePositionId = useId();
  const speakerLabelsId = useId();

  const [settings, setSettings] = useState<WorkspaceSettings>({
    defaultAspectRatio: DEV_FIXTURE_DEFAULT_SETTINGS.defaultAspectRatio,
    targetClipMinSec: DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMinSec,
    targetClipMaxSec: DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMaxSec,
    subtitleStyle: DEV_FIXTURE_DEFAULT_SETTINGS.subtitleStyle,
    subtitlePosition: DEV_FIXTURE_DEFAULT_SETTINGS.subtitlePosition,
    includeSpeakerLabels: DEV_FIXTURE_DEFAULT_SETTINGS.includeSpeakerLabels,
  });
  const [minSecInput, setMinSecInput] = useState<string>(
    String(DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMinSec),
  );
  const [maxSecInput, setMaxSecInput] = useState<string>(
    String(DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMaxSec),
  );
  const [errors, setErrors] = useState<SettingsValidationErrors>({});
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const validation = validateClipLengthBounds(minSecInput, maxSecInput);
    setErrors(validation.errors);

    if (
      validation.errors.minSecError ||
      validation.errors.maxSecError ||
      validation.minSec === null ||
      validation.maxSec === null
    ) {
      setBannerMessage(null);
      return;
    }

    setSettings((prev) => ({
      ...prev,
      targetClipMinSec: validation.minSec ?? prev.targetClipMinSec,
      targetClipMaxSec: validation.maxSec ?? prev.targetClipMaxSec,
    }));
    setBannerMessage("Workspace preferences saved locally (Phase 2 preview)");
  }

  function handleResetDefaults() {
    setSettings({
      defaultAspectRatio: DEV_FIXTURE_DEFAULT_SETTINGS.defaultAspectRatio,
      targetClipMinSec: DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMinSec,
      targetClipMaxSec: DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMaxSec,
      subtitleStyle: DEV_FIXTURE_DEFAULT_SETTINGS.subtitleStyle,
      subtitlePosition: DEV_FIXTURE_DEFAULT_SETTINGS.subtitlePosition,
      includeSpeakerLabels: DEV_FIXTURE_DEFAULT_SETTINGS.includeSpeakerLabels,
    });
    setMinSecInput(String(DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMinSec));
    setMaxSecInput(String(DEV_FIXTURE_DEFAULT_SETTINGS.targetClipMaxSec));
    setErrors({});
    setBannerMessage("Workspace preferences reset to Phase 2 defaults.");
  }

  const headerBlock = (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Configuration
        </p>
        <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px] font-medium text-zinc-300">
          {auth ? "Multi-Tenant Workspace" : "Controlled Dev Fixture"}
        </span>
      </div>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
        Workspace Settings
      </h1>
      <p className="mt-1 text-sm text-zinc-400">
        Manage your profile, security sessions, workspace team access, plan quotas, and default
        clip formatting presets.
      </p>
    </div>
  );

  return (
    <div className="space-y-6">
      {headerBlock}

      <div
        role="tablist"
        aria-label="Settings sections"
        className="flex flex-wrap gap-2 border-b border-zinc-800 pb-3"
      >
        {SETTINGS_TABS.filter((tab) => {
          if (!tab.requiredPerm) {
            return true;
          }
          return authCtx?.hasPermission(tab.requiredPerm) ?? false;
        }).map((tab) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveTab(tab.id)}
              className={[
                "rounded-lg px-3 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
                selected
                  ? "border border-sky-500/40 bg-sky-500/15 text-sky-300"
                  : "border border-zinc-800 bg-zinc-900 text-zinc-300 hover:bg-zinc-800 hover:text-zinc-100",
              ].join(" ")}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "profile" ? <ProfileSecurityTab /> : null}
      {activeTab === "members" ? <WorkspaceMembersTab /> : null}
      {activeTab === "billing" ? <BillingQuotasTab /> : null}
      {activeTab === "costs" ? <CostManagementPanel /> : null}
      {activeTab === "ops" ? <OpsHealthPanel /> : null}

      {activeTab === "defaults" ? (
        <>
          {previewState === "loading" ? (
            <LoadingState variant="skeleton" rows={5} label="Loading workspace settings..." />
          ) : null}

          {previewState === "error" ? (
            <ErrorState
              title="Unable to load workspace settings"
              message="Simulated Phase 2 error state. Retry to restore local preference controls."
              onRetry={resetPreviewState}
              retryLabel="Restore Preview"
            />
          ) : null}

          {previewState === "empty" ? (
            <EmptyState
              title="No custom preferences stored in empty preview mode"
              description="Switch preview mode back to Populated to edit local aspect ratio, duration, and subtitle defaults."
              action={
                <Button type="button" variant="secondary" onClick={resetPreviewState}>
                  Restore Fixture Defaults
                </Button>
              }
            />
          ) : null}

          {previewState === "populated" ? (
            <>
              {bannerMessage ? (
                <SuccessBanner message={bannerMessage} onDismiss={() => setBannerMessage(null)} />
              ) : null}

              <form onSubmit={handleSubmit} noValidate>
                <Card>
                  <CardHeader>
                    <CardTitle as="h2">Clip &amp; Subtitle Defaults</CardTitle>
                    <CardDescription>
                      Local client-side preview preferences for short-form framing and captions.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-5">
                    <div className="grid gap-5 md:grid-cols-2">
                      <div>
                        <label
                          htmlFor={aspectRatioId}
                          className="mb-1.5 block text-sm font-medium text-zinc-200"
                        >
                          Default Aspect Ratio
                        </label>
                        <select
                          id={aspectRatioId}
                          value={settings.defaultAspectRatio}
                          onChange={(event) => {
                            setSettings((prev) => ({
                              ...prev,
                              defaultAspectRatio: event.target.value as AspectRatioOption,
                            }));
                            setBannerMessage(null);
                          }}
                          className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
                        >
                          {ASPECT_RATIO_OPTIONS.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </select>
                        <p className="mt-1.5 text-xs text-zinc-400">
                          Applied as the default export target when phase 9 rendering connects.
                        </p>
                      </div>

                      <div className="grid gap-4 sm:grid-cols-2">
                        <Input
                          label="Minimum Clip Length (sec)"
                          type="number"
                          min={5}
                          max={299}
                          value={minSecInput}
                          error={errors.minSecError}
                          onChange={(event) => {
                            setMinSecInput(event.target.value);
                            setErrors({});
                            setBannerMessage(null);
                          }}
                        />
                        <Input
                          label="Maximum Clip Length (sec)"
                          type="number"
                          min={10}
                          max={300}
                          value={maxSecInput}
                          error={errors.maxSecError}
                          onChange={(event) => {
                            setMaxSecInput(event.target.value);
                            setErrors({});
                            setBannerMessage(null);
                          }}
                        />
                      </div>
                    </div>

                    <div className="grid gap-5 md:grid-cols-2">
                      <div>
                        <label
                          htmlFor={subtitleStyleId}
                          className="mb-1.5 block text-sm font-medium text-zinc-200"
                        >
                          Subtitle Styling Preset
                        </label>
                        <select
                          id={subtitleStyleId}
                          value={settings.subtitleStyle}
                          onChange={(event) => {
                            setSettings((prev) => ({
                              ...prev,
                              subtitleStyle: event.target.value as SubtitleStylePreset,
                            }));
                            setBannerMessage(null);
                          }}
                          className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
                        >
                          {SUBTITLE_STYLE_OPTIONS.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor={subtitlePositionId}
                          className="mb-1.5 block text-sm font-medium text-zinc-200"
                        >
                          Subtitle Position
                        </label>
                        <select
                          id={subtitlePositionId}
                          value={settings.subtitlePosition}
                          onChange={(event) => {
                            setSettings((prev) => ({
                              ...prev,
                              subtitlePosition: event.target.value as SubtitlePosition,
                            }));
                            setBannerMessage(null);
                          }}
                          className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
                        >
                          {SUBTITLE_POSITION_OPTIONS.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 px-3.5 py-3">
                      <input
                        id={speakerLabelsId}
                        type="checkbox"
                        checked={settings.includeSpeakerLabels}
                        onChange={(event) => {
                          setSettings((prev) => ({
                            ...prev,
                            includeSpeakerLabels: event.target.checked,
                          }));
                          setBannerMessage(null);
                        }}
                        className="h-4 w-4 rounded border-zinc-600 bg-zinc-950 text-sky-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                      />
                      <label htmlFor={speakerLabelsId} className="text-sm text-zinc-200">
                        Include speaker labels in burned-in subtitle previews
                      </label>
                    </div>
                  </CardContent>
                  <CardFooter className="flex-wrap">
                    <Button type="button" variant="secondary" onClick={handleResetDefaults}>
                      Reset Defaults
                    </Button>
                    <Button type="submit" variant="primary">
                      Save Preferences
                    </Button>
                  </CardFooter>
                </Card>
              </form>

              <Card>
                <CardHeader>
                  <CardTitle as="h2">Platform &amp; Workspace Provider Status</CardTitle>
                  <CardDescription>
                    Configured pipeline engines and multi-tenant isolation seams.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="grid gap-4 md:grid-cols-3">
                    <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-zinc-100">
                          Transcription Provider
                        </h3>
                        <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
                          Phase 5
                        </span>
                      </div>
                      <p className="mt-2 font-mono text-xs text-zinc-300">faster-whisper (local)</p>
                      <p className="mt-1.5 text-xs text-zinc-400">
                        Model selection and timestamped transcript extraction via worker tasks.
                      </p>
                    </div>

                    <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-zinc-100">LLM Provider</h3>
                        <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
                          Phase 6
                        </span>
                      </div>
                      <p className="mt-2 font-mono text-xs text-zinc-300">
                        Vendor-neutral LLMProvider
                      </p>
                      <p className="mt-1.5 text-xs text-zinc-400">
                        Structured content analysis, clip scoring, and caption generation.
                      </p>
                    </div>

                    <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-zinc-100">
                          Workspace Billing &amp; Auth
                        </h3>
                        <span className="rounded-full border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-sky-300">
                          Phase 10
                        </span>
                      </div>
                      <p className="mt-2 font-mono text-xs text-zinc-300">
                        {auth ? "Multi-tenant RBAC active" : "Strict cookie auth ready"}
                      </p>
                      <p className="mt-1.5 text-xs text-zinc-400">
                        HttpOnly session cookies, CSRF checks, team roles, and quota enforcement.
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </>
          ) : null}

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle as="h2">Workspace Profile</CardTitle>
                <CardDescription>
                  Active tenant context, authenticated operator, and role permissions.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="divide-y divide-zinc-800 text-sm">
                  <div className="flex items-center justify-between py-2.5">
                    <dt className="text-zinc-400">Workspace</dt>
                    <dd className="font-medium text-zinc-100">
                      {auth?.active_workspace?.name ?? DEV_FIXTURE_WORKSPACE_PROFILE.workspaceLabel}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between py-2.5">
                    <dt className="text-zinc-400">Operator</dt>
                    <dd className="font-medium text-zinc-100">
                      {auth?.user.full_name ?? DEV_FIXTURE_WORKSPACE_PROFILE.displayName}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between py-2.5">
                    <dt className="text-zinc-400">Role</dt>
                    <dd className="font-mono text-xs uppercase text-zinc-100">
                      {auth?.role ?? DEV_FIXTURE_WORKSPACE_PROFILE.roleLabel}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between py-2.5">
                    <dt className="text-zinc-400">Authentication</dt>
                    <dd className="font-mono text-xs text-emerald-300">
                      {auth
                        ? `Authenticated (${auth.user.email})`
                        : "Multi-user cookie + CSRF (Phase 10)"}
                    </dd>
                  </div>
                </dl>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle as="h2">System Readiness</CardTitle>
                <CardDescription>
                  Direct Phase 1 readiness probe for FastAPI, PostgreSQL, and Redis services.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <HealthStatusCard />
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}
