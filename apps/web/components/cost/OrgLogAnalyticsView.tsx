"use client";

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { AlertTriangle, Database, Info, Layers, PiggyBank, RefreshCw, ShieldAlert } from "lucide-react";

import { api, type OrgLaWorkspace, type OrgLogAnalytics } from "@/lib/api";

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

function gb(value: number | null | undefined) {
  const v = Number(value || 0);
  if (v >= 1000) return `${(v / 1000).toFixed(1)} TB`;
  return `${v.toFixed(1)} GB`;
}

/**
 * Org-wide Log Analytics / Sentinel optimization. Workspaces are centrally
 * owned (security team) and separately billed, so this is the single place we
 * surface them - retention, pricing-tier and noisy-table savings across every
 * subscription that hosts a workspace.
 */
export default function OrgLogAnalyticsView() {
  const [data, setData] = useState<OrgLogAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = (refresh = false) => {
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    api
      .getOrgLogAnalytics(refresh)
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load Log Analytics optimization."))
      .finally(() => {
        setLoading(false);
        setRefreshing(false);
      });
  };

  useEffect(() => {
    load(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center">
        <div className="flex items-center gap-3 text-sm text-slate-400">
          <RefreshCw className="h-5 w-5 animate-spin text-[#8bd80b]" />
          Querying Log Analytics workspaces and ingestion volume across the tenant…
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex h-64 items-center justify-center px-6">
        <div className="max-w-md rounded-2xl border border-red-500/20 bg-red-500/5 p-6 text-center">
          <ShieldAlert className="mx-auto h-9 w-9 text-red-300" />
          <p className="mt-3 text-sm text-red-200">{error}</p>
        </div>
      </div>
    );
  }

  if (!data || data.workspace_count === 0) {
    return (
      <div className="flex h-64 items-center justify-center px-6">
        <div className="max-w-md rounded-2xl border border-white/10 bg-white/[0.04] p-8 text-center">
          <Database className="mx-auto h-10 w-10 text-slate-500" />
          <h3 className="mt-4 text-lg font-semibold text-white">No Log Analytics workspaces found</h3>
          <p className="mt-2 text-sm text-slate-400">
            No Log Analytics / Sentinel workspaces were discovered in any synced subscription. If the security
            subscription hasn&apos;t been synced yet, run a topology sync on it and refresh.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Scope note */}
      <div className="flex items-start gap-3 rounded-2xl border border-[#8bd80b]/20 bg-[#8bd80b]/[0.05] p-4">
        <Info className="mt-0.5 h-5 w-5 shrink-0 text-[#8bd80b]" />
        <div className="text-sm leading-6 text-slate-300">
          <p className="font-semibold text-[#d9ff9a]">Centralized Log Analytics &amp; Sentinel</p>
          <p className="mt-1">
            Log Analytics / Sentinel is a separately-billed, centrally-owned service (typically the security team). This
            is the single org-wide view of every workspace across{" "}
            <strong>
              {data.subscription_count} subscription{data.subscription_count === 1 ? "" : "s"}
            </strong>
            , with config-based optimization — retention, pricing-tier sizing and the noisiest ingesting tables — plus
            the monthly saving available from acting on them.
          </p>
        </div>
      </div>

      {/* Hero */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <HeroCard icon={<Database className="h-4 w-4" />} label="Workspace spend / mo" value={money(data.total_monthly_cost)} tone="white" />
        <HeroCard icon={<PiggyBank className="h-4 w-4" />} label="Addressable savings / mo" value={money(data.total_potential_saving)} tone="lime" />
        <HeroCard icon={<Layers className="h-4 w-4" />} label="Workspaces" value={String(data.workspace_count)} tone="white" />
        <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
          <p className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
            Data
            <button
              className="flex items-center gap-1 rounded-lg border border-transparent bg-[#8bd80b] px-2 py-1 text-[10px] font-semibold text-[#11130c] hover:bg-[#a8f133] disabled:opacity-50"
              disabled={refreshing}
              onClick={() => load(true)}
              type="button"
            >
              <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </p>
          <p className="mt-2 text-xs text-slate-400">
            {data.data_source === "cache" ? "Cached" : "Live"} · {new Date(data.fetched_at).toLocaleTimeString()}
          </p>
        </div>
      </div>

      {!data.ingestion_access ? (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-400/30 bg-amber-400/[0.06] p-4">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
          <div className="text-sm text-amber-100/90">
            <p className="font-semibold text-amber-200">Ingestion data unavailable</p>
            <p className="mt-1 leading-6">
              The service principal can read workspace config but not ingestion data, so volume-based tier sizing and
              noisy-table signals are hidden. Grant it the <strong>Log Analytics Reader</strong> role on the
              workspace(s) to unlock them. Retention and config-based signals are still shown below.
            </p>
          </div>
        </div>
      ) : null}

      {data.workspaces.map((ws) => (
        <WorkspaceCard key={ws.id} ws={ws} />
      ))}

      {data.errors.length ? (
        <div className="rounded-2xl border border-amber-400/20 bg-amber-400/[0.04] p-4 text-xs text-amber-100/80">
          <p className="font-semibold text-amber-200">Some subscriptions could not be analyzed:</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {data.errors.map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="px-1 text-[11px] leading-5 text-slate-500">
        Pricing figures use configurable list-price assumptions (PAYG per-GB and commitment tiers) and may differ from
        your negotiated rates — verify before acting.
      </p>
    </div>
  );
}

function HeroCard({ icon, label, value, tone }: { icon: ReactNode; label: string; value: string; tone: "white" | "lime" }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
      <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
        {icon}
        {label}
      </p>
      <p className={`mt-2 text-2xl font-bold ${tone === "lime" ? "text-[#a8f133]" : "text-white"}`}>{value}</p>
    </div>
  );
}

function WorkspaceCard({ ws }: { ws: OrgLaWorkspace }) {
  const tierName = ws.sku?.includes("capacityreservation") ? "Commitment" : "Pay-as-you-go";
  const maxTableGb = ws.noisy_tables.reduce((m, t) => Math.max(m, t.gb), 0) || 1;

  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 truncate text-base font-semibold text-white">
            <Database className="h-4 w-4 text-[#8bd80b]" />
            {ws.name}
          </h3>
          <p className="mt-1 text-xs text-slate-400">
            <span className="rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[10px] font-semibold text-slate-300">
              {ws.subscription_name}
            </span>{" "}
            · {ws.location || "—"} · {tierName} · Retention {ws.retention_days ?? "—"}d
            {ws.daily_cap_gb && ws.daily_cap_gb > 0 ? ` · Daily cap ${ws.daily_cap_gb} GB` : " · No daily cap"}
          </p>
        </div>
        <div className="flex items-center gap-4 text-right">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Spend/mo</p>
            <p className="text-sm font-bold text-white">{money(ws.monthly_cost)}</p>
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Ingest/mo</p>
            <p className="text-sm font-bold text-white">{ws.ingestion_access ? gb(ws.monthly_gb) : "n/a"}</p>
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Savings/mo</p>
            <p className="text-sm font-bold text-[#a8f133]">{money(ws.potential_saving)}</p>
          </div>
        </div>
      </div>

      <div className="mt-5 grid grid-cols-1 gap-3 md:grid-cols-2">
        <SignalCard title="Pricing tier" flagged={ws.pricing.should_switch} okText="On the cheapest tier for current volume.">
          <div className="space-y-1 text-xs text-slate-300">
            <Row label="Current" value={`${ws.pricing.current_tier} · ${money(ws.pricing.current_monthly_cost)}/mo`} />
            <Row
              label="Recommended"
              value={`${ws.pricing.recommended_tier} · ${money(ws.pricing.recommended_monthly_cost)}/mo`}
              highlight={ws.pricing.should_switch}
            />
            {ws.pricing.should_switch ? (
              <p className="pt-1 text-[#a8f133]">Switch to save {money(ws.pricing.monthly_saving)}/mo.</p>
            ) : null}
          </div>
        </SignalCard>

        <SignalCard title="Retention" flagged={ws.retention.flagged} okText={`Retention (${ws.retention.retention_days ?? "—"}d) is within policy.`}>
          <div className="space-y-1 text-xs text-slate-300">
            <Row label="Current" value={`${ws.retention.retention_days ?? "—"} days`} />
            {ws.retention.flagged ? (
              <>
                <Row label="Suggested" value={`${ws.retention.suggested_retention_days} days`} highlight />
                <p className="pt-1 text-[#a8f133]">Trim to save ~{money(ws.retention.monthly_saving)}/mo.</p>
                {ws.retention.capped ? (
                  <p className="pt-0.5 text-[10px] text-slate-500">
                    Capped to the non-ingestion portion of the actual bill (upper-bound estimate).
                  </p>
                ) : null}
              </>
            ) : null}
          </div>
        </SignalCard>
      </div>

      {ws.ingestion_access && ws.noisy_tables.length > 0 ? (
        <div className="mt-4">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">Top ingesting tables</p>
          <div className="space-y-1.5">
            {ws.noisy_tables.map((t) => (
              <div key={t.data_type} className="flex items-center gap-3">
                <span className="w-48 shrink-0 truncate text-xs text-slate-300" title={t.data_type}>
                  {t.data_type}
                </span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                  <div className="h-full rounded-full bg-[#8bd80b]/70" style={{ width: `${Math.max(3, (t.gb / maxTableGb) * 100)}%` }} />
                </div>
                <span className="w-20 shrink-0 text-right text-xs font-semibold text-slate-200">{gb(t.gb)}</span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SignalCard({ title, flagged, okText, children }: { title: string; flagged: boolean; okText: string; children: ReactNode }) {
  return (
    <div className={`rounded-2xl border p-4 ${flagged ? "border-amber-400/30 bg-amber-400/[0.05]" : "border-white/10 bg-white/[0.03]"}`}>
      <p className="mb-2 flex items-center justify-between text-xs font-semibold text-white">
        {title}
        {flagged ? (
          <span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-[10px] font-bold text-amber-200">Opportunity</span>
        ) : (
          <span className="rounded-full bg-emerald-400/15 px-2 py-0.5 text-[10px] font-bold text-emerald-300">OK</span>
        )}
      </p>
      {flagged ? children : <p className="text-xs text-slate-400">{okText}</p>}
    </div>
  );
}

function Row({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-slate-500">{label}</span>
      <span className={highlight ? "font-semibold text-[#a8f133]" : "text-slate-200"}>{value}</span>
    </div>
  );
}
