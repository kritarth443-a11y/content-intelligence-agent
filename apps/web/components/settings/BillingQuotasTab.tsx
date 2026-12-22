"use client";

import { useCallback, useEffect, useState } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  LoadingState,
  Notification,
} from "@/components/ui";
import {
  ApiClientError,
  createBillingCheckoutSession,
  createBillingPortalSession,
  getWorkspaceUsage,
  listPlans,
  type ApiPlanDefinition,
  type ApiWorkspaceUsage,
} from "@/lib/api-client";

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }
  return `${bytes} B`;
}

function UsageBar({
  label,
  usedLabel,
  limitLabel,
  ratio,
}: {
  label: string;
  usedLabel: string;
  limitLabel: string;
  ratio: number;
}) {
  const clamped = Math.max(0, Math.min(100, Math.round(ratio * 100)));
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-zinc-200">{label}</span>
        <span className="font-mono text-zinc-400">
          {usedLabel} / {limitLabel}
        </span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-zinc-800">
        <div
          className={[
            "h-full transition-all",
            clamped >= 90 ? "bg-rose-500" : clamped >= 75 ? "bg-amber-400" : "bg-sky-500",
          ].join(" ")}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}

export function BillingQuotasTab() {
  const authCtx = useOptionalAuth();
  const workspace = authCtx?.auth?.active_workspace ?? null;
  const canManageBilling = authCtx?.hasPermission("billing:manage") ?? false;

  const [usage, setUsage] = useState<ApiWorkspaceUsage | null>(null);
  const [plans, setPlans] = useState<ApiPlanDefinition[]>([]);
  const [pricingNote, setPricingNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [billingMessage, setBillingMessage] = useState<string | null>(null);
  const [invokingBilling, setInvokingBilling] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspace) {
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    try {
      const [usageRes, plansRes] = await Promise.all([
        getWorkspaceUsage(workspace.id),
        listPlans(),
      ]);
      setUsage(usageRes);
      setPlans(plansRes.items);
      setPricingNote(plansRes.pricing_note);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiClientError ? err.message : "Could not load plan and quota usage.",
      );
    } finally {
      setLoading(false);
    }
  }, [workspace]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (!workspace) {
    return (
      <Notification
        variant="info"
        title="Sign in required"
        description="Sign in and select a workspace to inspect monthly quotas and plan entitlements."
      />
    );
  }

  async function handleCheckout(planCode: string) {
    if (!workspace) {
      return;
    }
    setBillingMessage(null);
    setInvokingBilling(true);
    try {
      await createBillingCheckoutSession(workspace.id, planCode);
      setBillingMessage("Billing checkout session started.");
    } catch (err) {
      setBillingMessage(
        err instanceof ApiClientError
          ? err.message
          : "Billing provider checkout is not configured yet.",
      );
    } finally {
      setInvokingBilling(false);
    }
  }

  async function handlePortal() {
    if (!workspace) {
      return;
    }
    setBillingMessage(null);
    setInvokingBilling(true);
    try {
      await createBillingPortalSession(workspace.id);
      setBillingMessage("Billing portal session opened.");
    } catch (err) {
      setBillingMessage(
        err instanceof ApiClientError
          ? err.message
          : "Billing portal is not configured yet.",
      );
    } finally {
      setInvokingBilling(false);
    }
  }

  if (loading) {
    return <LoadingState variant="skeleton" rows={4} label="Loading quotas and plans..." />;
  }

  return (
    <div className="space-y-6">
      {errorMessage ? (
        <Notification variant="error" title="Quota fetch failed" description={errorMessage} />
      ) : null}

      {billingMessage ? (
        <Notification variant="warning" title="Billing Provider Status" description={billingMessage} />
      ) : null}

      {usage ? (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle as="h2">
                Monthly Usage &amp; Quotas ({usage.period_key})
              </CardTitle>
              <CardDescription>
                Current plan: <span className="font-semibold text-zinc-100">{usage.plan.name}</span>{" "}
                · Status: <span className="font-mono">{usage.subscription_status}</span> · Provider:{" "}
                <span className="font-mono">{usage.billing_provider}</span>
              </CardDescription>
            </div>
            {canManageBilling ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={invokingBilling}
                onClick={() => void handlePortal()}
              >
                Billing Portal
              </Button>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-4">
            {!usage.billing_configured ? (
              <Notification
                variant="info"
                title="Billing Checkout Pending Live Provider"
                description={
                  pricingNote ??
                  "Plan limits are enforced locally via atomic PostgreSQL quotas. Self-serve payments remain disabled until Stripe/Lemon Squeezy webhook secrets are configured."
                }
              />
            ) : null}

            <div className="grid gap-4 md:grid-cols-2">
              <UsageBar
                label="Monthly Video Uploads"
                usedLabel={String(usage.videos_uploaded)}
                limitLabel={String(usage.plan.max_monthly_videos)}
                ratio={
                  usage.plan.max_monthly_videos > 0
                    ? usage.videos_uploaded / usage.plan.max_monthly_videos
                    : 0
                }
              />
              <UsageBar
                label="Monthly Video Exports"
                usedLabel={String(usage.exports_rendered)}
                limitLabel={String(usage.plan.max_monthly_exports)}
                ratio={
                  usage.plan.max_monthly_exports > 0
                    ? usage.exports_rendered / usage.plan.max_monthly_exports
                    : 0
                }
              />
              <UsageBar
                label="Workspace Storage"
                usedLabel={formatBytes(usage.storage_bytes_used)}
                limitLabel={formatBytes(usage.plan.max_storage_bytes)}
                ratio={
                  usage.plan.max_storage_bytes > 0
                    ? usage.storage_bytes_used / usage.plan.max_storage_bytes
                    : 0
                }
              />
              <UsageBar
                label="Monthly AI Spend (USD)"
                usedLabel={`$${Number(usage.llm_cost_usd_used).toFixed(2)}`}
                limitLabel={`$${Number(usage.plan.max_monthly_llm_cost_usd).toFixed(2)}`}
                ratio={
                  Number(usage.plan.max_monthly_llm_cost_usd) > 0
                    ? Number(usage.llm_cost_usd_used) /
                      Number(usage.plan.max_monthly_llm_cost_usd)
                    : 0
                }
              />
            </div>

            <p className="text-xs text-zinc-400">
              Members: {usage.members_count} / {usage.plan.max_members_per_workspace} · Owned
              workspaces: {usage.owned_workspaces_count} / {usage.plan.max_workspaces} · Max video
              duration: {Math.round(usage.plan.max_video_duration_seconds / 60)} min
            </p>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid gap-4 md:grid-cols-3">
        {plans.map((plan) => {
          const isCurrent = usage?.plan.code === plan.code;
          return (
            <Card key={plan.code} className={isCurrent ? "border-sky-500/60" : undefined}>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle as="h3">{plan.name}</CardTitle>
                  {isCurrent ? (
                    <span className="rounded-full bg-sky-500/20 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase text-sky-300">
                      Current
                    </span>
                  ) : null}
                </div>
                <CardDescription>{plan.description}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-1.5 text-xs text-zinc-300">
                <p>
                  Preview Price:{" "}
                  {plan.display_price_monthly_cents === 0
                    ? "$0 / mo"
                    : plan.display_price_monthly_cents
                      ? `$${(plan.display_price_monthly_cents / 100).toFixed(0)} / mo (preview)`
                      : "Custom"}
                </p>
                <p>Videos / month: {plan.max_monthly_videos}</p>
                <p>Exports / month: {plan.max_monthly_exports}</p>
                <p>Storage cap: {formatBytes(plan.max_storage_bytes)}</p>
                <p>Members / workspace: {plan.max_members_per_workspace}</p>
              </CardContent>
              {canManageBilling && !isCurrent && plan.code !== "free" ? (
                <CardFooter>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    className="w-full"
                    loading={invokingBilling}
                    onClick={() => void handleCheckout(plan.code)}
                  >
                    Upgrade to {plan.name}
                  </Button>
                </CardFooter>
              ) : null}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
