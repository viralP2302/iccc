"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  PlayCircle,
  PowerOff,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserCog,
  Users,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineLoading, Spinner } from "@/components/ui/spinner";
import { downloadXlsx, type XlsxSheet } from "@/lib/xlsx-export";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { DonutStat, DONUT_COLORS } from "@/components/app-review/donut-stat";
import { UserPicker } from "@/components/app-review/user-picker";
import { cn } from "@/lib/utils";
import {
  api,
  formatDateTime,
  type AppReviewAppDetail,
  type AppReviewAppSummary,
  type AppReviewCampaignDetail,
  type AppReviewDecisionValue,
  type AppReviewGroupMember,
  type AppReviewItem,
  type AppReviewMemberDecisionResponse,
  type AppReviewMemberDecisionValue,
  type AppReviewPermissionsResponse,
  type AppReviewRoleCapability,
  type AppReviewRoleSection,
  type AppReviewUserActivityResponse,
} from "@/lib/api";

type Approver = { email: string; name: string };

const RISK_FLAG_LABELS: Record<string, string> = {
  no_owner: "No owner",
  disabled_with_access: "Disabled w/ access",
  direct_users_on_sso: "Direct users on SSO",
  privileged_role: "Privileged role",
};

const RISK_FLAG_ORDER = ["privileged_role", "disabled_with_access", "direct_users_on_sso", "no_owner"] as const;
const SSO_ORDER: Array<{ key: string; label: string }> = [
  { key: "saml", label: "SAML" },
  { key: "oidc", label: "OIDC" },
  { key: "password", label: "Password" },
  { key: "none", label: "No SSO" },
];
const SOURCE_META: Record<string, { label: string; hint: string }> = {
  internal: { label: "Registered in tenant", hint: "Your own app registrations" },
  third_party: { label: "Third-party (SaaS)", hint: "External apps, service principal only" },
  microsoft: { label: "Microsoft", hint: "Built-in first-party apps" },
};
const SOURCE_ORDER = ["internal", "third_party", "microsoft"] as const;
const PAGE_SIZE = 24;

function sourceLabel(source: string | null): string {
  if (!source) return "Registered in tenant";
  return SOURCE_META[source]?.label ?? source;
}

function riskRank(level: string): number {
  return level === "high" ? 0 : level === "medium" ? 1 : 2;
}

function sortByRisk(a: AppReviewAppSummary, b: AppReviewAppSummary): number {
  const diff = riskRank(a.risk_level) - riskRank(b.risk_level);
  if (diff !== 0) return diff;
  return a.display_name.localeCompare(b.display_name);
}

function ssoLabel(ssoType: string | null): string {
  if (!ssoType || ssoType === "none") return "No SSO";
  return ssoType.toUpperCase();
}

function formatSsoBreakdown(breakdown: Record<string, number> | undefined): string {
  if (!breakdown) return "";
  const order: Array<[string, string]> = [
    ["saml", "SAML"],
    ["oidc", "OIDC"],
    ["password", "Password"],
  ];
  return order
    .filter(([key]) => (breakdown[key] ?? 0) > 0)
    .map(([key, label]) => `${label} ${breakdown[key]}`)
    .join(" / ");
}

function decisionBadge(decision: string | null): { variant: "green" | "red" | "blue" | "gray"; label: string } {
  if (decision === "approve") return { variant: "green", label: "Approved" };
  if (decision === "reject") return { variant: "red", label: "Rejected" };
  if (decision === "move_group") return { variant: "blue", label: "Move to group" };
  return { variant: "gray", label: "Pending" };
}

export default function AppReviewCampaignPage({ params }: { params: { campaignId: string } }) {
  const campaignId = params.campaignId;
  const [campaign, setCampaign] = useState<AppReviewCampaignDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState<"all" | "high" | "medium" | "clean">("all");
  const [flagFilter, setFlagFilter] = useState<string | null>(null);
  const [ssoFilter, setSsoFilter] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [showDisabled, setShowDisabled] = useState(false);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const loadCampaign = useCallback(async () => {
    setError(null);
    try {
      setCampaign(await api.getAppReviewCampaign(campaignId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load campaign.");
    } finally {
      setLoading(false);
    }
  }, [campaignId]);

  useEffect(() => {
    void loadCampaign();
  }, [loadCampaign]);

  // Poll while the snapshot is still building.
  const building = campaign?.status === "building";
  useEffect(() => {
    if (!building) return;
    const timer = setInterval(() => void loadCampaign(), 4000);
    return () => clearInterval(timer);
  }, [building, loadCampaign]);

  const donuts = useMemo(() => {
    if (!campaign) return null;
    const reviewedApps = campaign.reviewed_app_count;
    const pendingApps = campaign.pending_app_count;
    const flagged = campaign.flagged_app_count;
    const clean = Math.max(0, campaign.app_count - flagged);
    const resolved = campaign.resolved_count;
    const pendingRemediation = campaign.pending_remediation_count;
    return {
      applications: {
        centerValue: campaign.app_count,
        centerCaption: "apps",
        segments: [
          { label: "Enabled", value: campaign.enabled_app_count, color: DONUT_COLORS.primary },
          { label: "Disabled", value: campaign.disabled_app_count, color: DONUT_COLORS.slate },
        ],
      },
      reviewed: {
        centerValue: `${campaign.app_count ? Math.round((reviewedApps / campaign.app_count) * 100) : 0}%`,
        centerCaption: "reviewed",
        segments: [
          { label: "Reviewed", value: reviewedApps, color: DONUT_COLORS.emerald },
          { label: "Pending", value: pendingApps, color: DONUT_COLORS.amber },
        ],
      },
      risky: {
        centerValue: flagged,
        centerCaption: "flagged",
        segments: [
          { label: "Flagged", value: flagged, color: DONUT_COLORS.rose },
          { label: "Clean", value: clean, color: DONUT_COLORS.primary },
        ],
      },
      resolved: {
        centerValue: resolved,
        centerCaption: "resolved",
        segments: [
          { label: "Resolved", value: resolved, color: DONUT_COLORS.emerald },
          { label: "Pending", value: pendingRemediation, color: DONUT_COLORS.amber },
        ],
      },
    };
  }, [campaign]);

  const analytics = useMemo(() => {
    const apps = campaign?.apps ?? [];
    const flagCounts: Record<string, number> = {};
    const ssoCounts: Record<string, number> = {};
    const sourceCounts: Record<string, number> = {};
    let high = 0;
    let medium = 0;
    let clean = 0;
    let orphaned = 0;
    let disabledWithAccess = 0;
    for (const app of apps) {
      for (const flag of app.risk_flags) flagCounts[flag] = (flagCounts[flag] ?? 0) + 1;
      const sso = app.sso_type || "none";
      ssoCounts[sso] = (ssoCounts[sso] ?? 0) + 1;
      const source = app.app_source || "internal";
      sourceCounts[source] = (sourceCounts[source] ?? 0) + 1;
      if (app.risk_level === "high") high += 1;
      else if (app.risk_level === "medium") medium += 1;
      else clean += 1;
      if (!app.owner_resolved) orphaned += 1;
      if (app.account_enabled === false && (app.direct_user_count > 0 || app.group_count > 0)) disabledWithAccess += 1;
    }
    return { total: apps.length, flagCounts, ssoCounts, sourceCounts, high, medium, clean, orphaned, disabledWithAccess };
  }, [campaign]);

  const filteredApps = useMemo(() => {
    let apps = campaign?.apps ?? [];
    if (sourceFilter !== "all") apps = apps.filter((a) => (a.app_source || "internal") === sourceFilter);
    if (!showDisabled) apps = apps.filter((a) => a.account_enabled !== false);
    if (riskFilter === "high") apps = apps.filter((a) => a.risk_level === "high");
    else if (riskFilter === "medium") apps = apps.filter((a) => a.risk_level === "medium");
    else if (riskFilter === "clean") apps = apps.filter((a) => a.risk_level === "none");
    if (flagFilter) apps = apps.filter((a) => a.risk_flags.includes(flagFilter));
    if (ssoFilter) apps = apps.filter((a) => (a.sso_type || "none") === ssoFilter);
    const q = search.trim().toLowerCase();
    if (q) apps = apps.filter((a) => a.display_name.toLowerCase().includes(q));
    return [...apps].sort(sortByRisk);
  }, [campaign, sourceFilter, showDisabled, riskFilter, flagFilter, ssoFilter, search]);

  // Reset pagination whenever the active filters change.
  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [sourceFilter, showDisabled, riskFilter, flagFilter, ssoFilter, search]);

  const filtersActive =
    sourceFilter !== "all" || riskFilter !== "all" || flagFilter !== null || ssoFilter !== null || search.trim() !== "" || showDisabled;
  const clearFilters = () => {
    setSourceFilter("all");
    setRiskFilter("all");
    setFlagFilter(null);
    setSsoFilter(null);
    setSearch("");
    setShowDisabled(false);
  };

  const executeRemediations = async () => {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await api.executeAppReviewRemediations(campaignId);
      setCampaign(result.campaign);
      setMessage(
        result.created_cases.length
          ? `Created ${result.created_cases.length} remediation case(s): ${result.created_cases.join(", ")}`
          : "No new remediation cases were needed.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create remediation cases.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex justify-center rounded-xl border border-dashed border-slate-200 p-10">
        <InlineLoading label="Loading campaign…" />
      </div>
    );
  }

  if (!campaign) {
    return (
      <div className="space-y-4">
        <BackLink />
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error ?? "Campaign not found."}</div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <BackLink />

      <section className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-semibold text-slate-950">{campaign.name}</h2>
            <Badge variant="outline">{campaign.app_scope === "sso_enabled" ? "SSO-enabled apps" : "All applications"}</Badge>
            <Badge variant={campaign.status === "completed" ? "green" : campaign.status === "failed" ? "red" : "indigo"}>{campaign.status}</Badge>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-slate-400">
            <span>Due {formatDateTime(campaign.due_date)}</span>
            <span>by {campaign.created_by_name}</span>
            <span className="inline-flex items-center gap-1">
              <RefreshCw className="h-3 w-3" />
              Synced {campaign.snapshot_completed_at ? formatDateTime(campaign.snapshot_completed_at) : "—"} · {campaign.app_count} apps
            </span>
            {formatSsoBreakdown(campaign.sso_type_breakdown) ? <span>{formatSsoBreakdown(campaign.sso_type_breakdown)}</span> : null}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => void loadCampaign()}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={() => void exportCampaignWorkbook(campaign)}>
            <Download className="mr-1.5 h-3.5 w-3.5" />
            Export
          </Button>
          <Button size="sm" disabled={busy || campaign.pending_remediation_count === 0} onClick={() => void executeRemediations()}>
            <PlayCircle className="mr-1.5 h-3.5 w-3.5" />
            {busy ? "Working..." : `Remediation cases (${campaign.pending_remediation_count})`}
          </Button>
        </div>
      </section>

      {message ? <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</div> : null}
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}
      {campaign.status === "failed" && campaign.snapshot_error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">Snapshot failed: {campaign.snapshot_error}</div>
      ) : null}

      {building ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/20 backdrop-blur-sm">
          <div className="mx-4 flex max-w-sm flex-col items-center gap-4 rounded-2xl border border-gray-200 bg-white/95 px-10 py-9 text-center shadow-2xl">
            <span className="flex h-14 w-14 items-center justify-center rounded-full bg-[#eef7dc]">
              <RefreshCw className="h-7 w-7 animate-spin text-[#5f9200]" />
            </span>
            <div>
              <p className="text-base font-semibold text-slate-900">Building snapshot…</p>
              <p className="mt-1.5 text-sm text-slate-500">
                Pulling apps, owners, and assignments from Microsoft Graph. This runs in the background and refreshes automatically.
              </p>
              <p className="mt-3 text-xs font-medium text-slate-400">
                {campaign.apps.length > 0 ? `${campaign.apps.length} apps captured so far…` : "Starting up…"}
              </p>
            </div>
            <Link
              href="/app-review"
              className="inline-flex h-9 items-center justify-center rounded-lg border border-gray-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-gray-50"
            >
              Leave it running
            </Link>
          </div>
        </div>
      ) : null}

      {donuts ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <DonutStat
            title="Applications"
            centerValue={donuts.applications.centerValue}
            centerCaption={donuts.applications.centerCaption}
            segments={donuts.applications.segments}
          />
          <DonutStat
            title="Reviewed"
            centerValue={donuts.reviewed.centerValue}
            centerCaption={donuts.reviewed.centerCaption}
            segments={donuts.reviewed.segments}
          />
          <DonutStat
            title="Risky / Flagged"
            centerValue={donuts.risky.centerValue}
            centerCaption={donuts.risky.centerCaption}
            segments={donuts.risky.segments}
          />
          <DonutStat
            title="Moved / Resolved"
            centerValue={donuts.resolved.centerValue}
            centerCaption={donuts.resolved.centerCaption}
            segments={donuts.resolved.segments}
            footnote={campaign.move_count ? `${campaign.move_count} moved to another group` : undefined}
          />
        </div>
      ) : null}

      {campaign.apps.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center text-sm text-slate-500">
            {building ? "Apps will appear as the snapshot completes." : "No applications captured in this campaign."}
          </CardContent>
        </Card>
      ) : (
        <>
          <SourceTabs
            counts={analytics.sourceCounts}
            total={analytics.total}
            active={sourceFilter}
            onChange={setSourceFilter}
          />

          <ClassificationPanel
            analytics={analytics}
            riskFilter={riskFilter}
            onRisk={(v) => setRiskFilter(v)}
            flagFilter={flagFilter}
            onFlag={(v) => setFlagFilter((prev) => (prev === v ? null : v))}
            ssoFilter={ssoFilter}
            onSso={(v) => setSsoFilter((prev) => (prev === v ? null : v))}
          />

          <Card>
            <CardHeader className="flex-col gap-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <CardTitle>Review worklist</CardTitle>
                  <Badge variant="outline">{filteredApps.length}</Badge>
                  {filtersActive ? (
                    <button type="button" onClick={clearFilters} className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800">
                      <X className="h-3 w-3" /> Clear filters
                    </button>
                  ) : null}
                </div>
                <div className="flex items-center gap-3">
                  <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-500">
                    <input type="checkbox" checked={showDisabled} onChange={(e) => setShowDisabled(e.target.checked)} className="h-3.5 w-3.5 rounded border-slate-300" />
                    Include disabled ({campaign.disabled_app_count})
                  </label>
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder="Search apps…"
                      className="h-9 w-48 rounded-lg border border-gray-200 bg-white pl-8 pr-3 text-sm outline-none focus:border-[#a9d466] focus:ring-1 focus:ring-[#d4ec9d]"
                    />
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <SegChip active={riskFilter === "all"} onClick={() => setRiskFilter("all")}>All risk</SegChip>
                <SegChip active={riskFilter === "high"} tone="rose" onClick={() => setRiskFilter("high")}>High {analytics.high}</SegChip>
                <SegChip active={riskFilter === "medium"} tone="amber" onClick={() => setRiskFilter("medium")}>Medium {analytics.medium}</SegChip>
                <SegChip active={riskFilter === "clean"} tone="emerald" onClick={() => setRiskFilter("clean")}>Clean {analytics.clean}</SegChip>
              </div>
            </CardHeader>
            <CardContent>
              {filteredApps.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
                  No applications match these filters.
                </div>
              ) : (
                <>
                  <div className="grid gap-3 lg:grid-cols-2">
                    {filteredApps.slice(0, visibleCount).map((app) => (
                      <AppCard key={app.id} app={app} onOpen={() => setSelectedAppId(app.id)} />
                    ))}
                  </div>
                  {filteredApps.length > visibleCount ? (
                    <div className="mt-4 flex justify-center">
                      <Button variant="outline" onClick={() => setVisibleCount((v) => v + PAGE_SIZE)}>
                        Show more ({filteredApps.length - visibleCount} remaining)
                      </Button>
                    </div>
                  ) : (
                    <p className="mt-4 text-center text-xs text-slate-400">Showing all {filteredApps.length} matching apps</p>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {selectedAppId ? (
        <AppDrawer
          campaignId={campaignId}
          appId={selectedAppId}
          onClose={() => setSelectedAppId(null)}
          onChanged={() => void loadCampaign()}
        />
      ) : null}
    </div>
  );
}

function BackLink() {
  return (
    <Link href="/app-review" className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 hover:text-slate-800">
      <ArrowLeft className="h-4 w-4" />
      All application reviews
    </Link>
  );
}

type Analytics = {
  total: number;
  flagCounts: Record<string, number>;
  ssoCounts: Record<string, number>;
  sourceCounts: Record<string, number>;
  high: number;
  medium: number;
  clean: number;
  orphaned: number;
  disabledWithAccess: number;
};

function SegChip({
  active,
  tone = "slate",
  onClick,
  children,
}: {
  active: boolean;
  tone?: "slate" | "rose" | "amber" | "emerald";
  onClick: () => void;
  children: ReactNode;
}) {
  const toneActive: Record<string, string> = {
    slate: "bg-slate-900 text-white border-slate-900",
    rose: "bg-rose-600 text-white border-rose-600",
    amber: "bg-amber-500 text-white border-amber-500",
    emerald: "bg-emerald-600 text-white border-emerald-600",
  };
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "rounded-full border px-3 py-1 text-xs font-medium transition",
        active ? toneActive[tone] : "border-gray-200 bg-white text-slate-600 hover:bg-gray-50",
      )}
    >
      {children}
    </button>
  );
}

function SourceTabs({
  counts,
  total,
  active,
  onChange,
}: {
  counts: Record<string, number>;
  total: number;
  active: string;
  onChange: (v: string) => void;
}) {
  const tabs: Array<{ key: string; label: string; hint?: string; count: number }> = [
    { key: "all", label: "All apps", count: total },
    ...SOURCE_ORDER.map((key) => ({ key, label: SOURCE_META[key].label, hint: SOURCE_META[key].hint, count: counts[key] ?? 0 })),
  ];
  return (
    <div className="flex flex-wrap gap-2">
      {tabs.map((tab) => {
        const isActive = active === tab.key;
        return (
          <button
            key={tab.key}
            type="button"
            onClick={() => onChange(tab.key)}
            className={cn(
              "flex min-w-[140px] flex-1 flex-col items-start gap-0.5 rounded-xl border px-4 py-3 text-left transition",
              isActive ? "border-[#a9d466] bg-[#f6fbec] shadow-sm" : "border-gray-200 bg-white hover:border-[#d4ec9d]",
            )}
          >
            <span className="flex w-full items-center justify-between gap-2">
              <span className={cn("text-sm font-semibold", isActive ? "text-[#2f4700]" : "text-slate-800")}>{tab.label}</span>
              <span className={cn("text-lg font-bold tabular-nums", isActive ? "text-[#5f9200]" : "text-slate-900")}>{tab.count}</span>
            </span>
            {tab.hint ? <span className="text-[11px] text-slate-400">{tab.hint}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

function ClassificationPanel({
  analytics,
  riskFilter,
  onRisk,
  flagFilter,
  onFlag,
  ssoFilter,
  onSso,
}: {
  analytics: Analytics;
  riskFilter: string;
  onRisk: (v: "all" | "high" | "medium" | "clean") => void;
  flagFilter: string | null;
  onFlag: (v: string) => void;
  ssoFilter: string | null;
  onSso: (v: string) => void;
}) {
  const maxFlag = Math.max(1, ...RISK_FLAG_ORDER.map((f) => analytics.flagCounts[f] ?? 0));
  const ssoTotal = Math.max(1, ...SSO_ORDER.map((s) => analytics.ssoCounts[s.key] ?? 0));
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader className="flex-row items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-rose-500" />
          <CardTitle>Where the risk is</CardTitle>
          <span className="text-xs text-slate-400">click a signal to filter the worklist</span>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {RISK_FLAG_ORDER.map((flag) => {
            const count = analytics.flagCounts[flag] ?? 0;
            const active = flagFilter === flag;
            return (
              <button
                key={flag}
                type="button"
                onClick={() => onFlag(flag)}
                className={cn(
                  "group flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left transition",
                  active ? "border-rose-300 bg-rose-50" : "border-transparent hover:bg-gray-50",
                )}
              >
                <span className="w-36 shrink-0 text-sm font-medium text-slate-700">{RISK_FLAG_LABELS[flag]}</span>
                <span className="relative h-2.5 flex-1 overflow-hidden rounded-full bg-gray-100">
                  <span
                    className={cn("absolute inset-y-0 left-0 rounded-full", flag === "privileged_role" || flag === "disabled_with_access" ? "bg-rose-500" : "bg-amber-400")}
                    style={{ width: `${(count / maxFlag) * 100}%` }}
                  />
                </span>
                <span className="w-10 shrink-0 text-right text-sm font-semibold tabular-nums text-slate-800">{count}</span>
              </button>
            );
          })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>SSO type</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {SSO_ORDER.map((sso) => {
            const count = analytics.ssoCounts[sso.key] ?? 0;
            const active = ssoFilter === sso.key;
            return (
              <button
                key={sso.key}
                type="button"
                onClick={() => onSso(sso.key)}
                className={cn(
                  "flex w-full items-center gap-3 rounded-lg border px-3 py-1.5 text-left transition",
                  active ? "border-indigo-300 bg-indigo-50" : "border-transparent hover:bg-gray-50",
                )}
              >
                <span className="w-16 shrink-0 text-xs font-medium text-slate-600">{sso.label}</span>
                <span className="relative h-2 flex-1 overflow-hidden rounded-full bg-gray-100">
                  <span className="absolute inset-y-0 left-0 rounded-full bg-indigo-400" style={{ width: `${(count / ssoTotal) * 100}%` }} />
                </span>
                <span className="w-8 shrink-0 text-right text-xs font-semibold tabular-nums text-slate-700">{count}</span>
              </button>
            );
          })}
        </CardContent>
      </Card>
    </div>
  );
}

function ssoBadgeVariant(ssoType: string | null): "blue" | "violet" | "yellow" | "gray" {
  if (ssoType === "saml") return "blue";
  if (ssoType === "oidc") return "violet";
  if (ssoType === "password") return "yellow";
  return "gray";
}

function ClassificationBadge({ classification }: { classification: NonNullable<AppReviewAppSummary["classification"]> }) {
  const map: Record<string, { variant: "green" | "red" | "yellow"; label: string }> = {
    safe: { variant: "green", label: "Safe" },
    flag: { variant: "red", label: "Flag" },
    manual: { variant: "yellow", label: "Needs manual review" },
  };
  const meta = map[classification] ?? map.manual;
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}

function AppCard({ app, onOpen }: { app: AppReviewAppSummary; onOpen: () => void }) {
  const owner = app.owners[0];
  const disabled = app.account_enabled === false;
  const flagged = app.risk_level !== "none";
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "flex flex-col gap-3 rounded-xl border bg-white p-4 text-left transition hover:shadow-sm",
        flagged ? "border-rose-200 hover:border-rose-300" : "border-gray-200 hover:border-[#d4ec9d]",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate font-semibold text-slate-950">{app.display_name}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <Badge variant={ssoBadgeVariant(app.sso_type)}>{ssoLabel(app.sso_type)}</Badge>
            <Badge variant="outline">{sourceLabel(app.app_source)}</Badge>
            {disabled ? (
              <Badge variant="gray">
                <PowerOff className="mr-1 h-3 w-3" />
                Disabled
              </Badge>
            ) : null}
          </div>
        </div>
        <div className="flex flex-col items-end gap-1.5">
          {app.classification ? <ClassificationBadge classification={app.classification} /> : null}
          <Badge variant={app.status === "submitted" ? "green" : app.status === "in_progress" ? "indigo" : "gray"}>{app.status}</Badge>
        </div>
      </div>

      {app.classification_reasons.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {app.classification_reasons.map((reason) => (
            <span
              key={reason.key}
              className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600"
              title={`${reason.outcome} · ${reason.severity}`}
            >
              {reason.label}
            </span>
          ))}
        </div>
      ) : null}

      {app.risk_flags.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {app.risk_flags.map((flag) => (
            <Badge key={flag} variant="red">
              <AlertTriangle className="mr-1 h-3 w-3" />
              {RISK_FLAG_LABELS[flag] ?? flag}
            </Badge>
          ))}
        </div>
      ) : null}

      <p className="text-xs text-slate-500">
        {app.owner_resolved && owner ? (
          <span className="inline-flex items-center gap-1">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" /> Owner: {owner.display_name}
            {app.owners.length > 1 ? ` +${app.owners.length - 1}` : ""}
          </span>
        ) : (
          <span className="text-amber-600">No owner assigned</span>
        )}
      </p>
      <div className="flex items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1">
          <UserCog className="h-3.5 w-3.5 text-slate-400" /> {app.direct_user_count} direct
        </span>
        <span className="inline-flex items-center gap-1">
          <Users className="h-3.5 w-3.5 text-slate-400" /> {app.group_count} groups
        </span>
        <span className="ml-auto inline-flex items-center gap-2">
          <Progress className="w-20" value={app.progress_pct} />
          <span className="w-9 text-right">{app.progress_pct}%</span>
        </span>
      </div>
    </button>
  );
}

const PRIVILEGED_ROLE_TOKENS = ["admin", "owner", "global", "privileged", "root"];
function isPrivilegedRole(role: string | null | undefined): boolean {
  const r = (role ?? "").toLowerCase();
  return PRIVILEGED_ROLE_TOKENS.some((t) => r.includes(t));
}

function formatLastUsed(iso: string | undefined | null): { label: string; tone: "fresh" | "stale" | "never" } {
  if (!iso) return { label: "No sign-in (30d)", tone: "never" };
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  const tone: "fresh" | "stale" = days > 90 ? "stale" : "fresh";
  if (days <= 0) return { label: "Today", tone };
  if (days === 1) return { label: "Yesterday", tone };
  if (days < 30) return { label: `${days}d ago`, tone };
  if (days < 365) return { label: `${Math.floor(days / 30)}mo ago`, tone };
  return { label: `${Math.floor(days / 365)}y ago`, tone };
}

async function exportCampaignWorkbook(campaign: AppReviewCampaignDetail) {
  const summarySheet: XlsxSheet = {
    name: "Summary",
    title: `Application review — ${campaign.name}`,
    columns: [
      { header: "Field", key: "field", width: 28 },
      { header: "Value", key: "value", width: 60 },
    ],
    rows: [
      { field: "Campaign", value: campaign.name },
      { field: "Scope", value: campaign.app_scope === "sso_enabled" ? "SSO-enabled apps" : "All applications" },
      { field: "Status", value: campaign.status },
      { field: "Created by", value: campaign.created_by_name },
      { field: "Due date", value: campaign.due_date ? formatDateTime(campaign.due_date) : "—" },
      { field: "Last synced", value: campaign.snapshot_completed_at ? formatDateTime(campaign.snapshot_completed_at) : "—" },
      { field: "Total apps", value: campaign.app_count },
      { field: "Flagged apps", value: campaign.flagged_app_count ?? "" },
      { field: "Pending remediation", value: campaign.pending_remediation_count },
    ],
  };

  const appsSheet: XlsxSheet = {
    name: "Applications",
    title: "Applications",
    columns: [
      { header: "Application", key: "app", width: 34 },
      { header: "SSO type", key: "sso", width: 16 },
      { header: "Source", key: "source", width: 20 },
      { header: "Owner", key: "owner", width: 30 },
      { header: "Risk level", key: "risk", width: 12 },
      { header: "Risk flags", key: "flags", width: 34 },
      { header: "Direct users", key: "direct", width: 12 },
      { header: "Groups", key: "groups", width: 10 },
      { header: "Status", key: "status", width: 14 },
      { header: "Removal case", key: "removal", width: 16 },
    ],
    rows: campaign.apps.map((app) => ({
      app: app.display_name,
      sso: app.sso_type ?? "none",
      source: sourceLabel(app.app_source),
      owner: app.owner_resolved ? app.owners.map((o) => o.display_name).join("; ") : "No owner",
      risk: app.risk_level,
      flags: app.risk_flags.map((f) => RISK_FLAG_LABELS[f] ?? f).join(", "),
      direct: app.direct_user_count,
      groups: app.group_count,
      status: app.status,
      removal: app.removal_case_number ?? "",
    })),
  };

  const safeName = campaign.name.replace(/[^a-z0-9]+/gi, "_");
  await downloadXlsx(`${safeName}_app_inventory`, [summarySheet, appsSheet]);
}

function AppDrawer({
  campaignId,
  appId,
  onClose,
  onChanged,
}: {
  campaignId: string;
  appId: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [app, setApp] = useState<AppReviewAppDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [usage, setUsage] = useState<Record<string, string>>({});
  const [usageStatus, setUsageStatus] = useState<"loading" | "ok" | "unavailable">("loading");
  const [usageError, setUsageError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busyAction, setBusyAction] = useState(false);
  const [tierFilter, setTierFilter] = useState<"all" | "privileged" | "standard" | "default_access">("all");
  const [perms, setPerms] = useState<AppReviewPermissionsResponse | null>(null);
  const [permsStatus, setPermsStatus] = useState<"loading" | "ok" | "unavailable">("loading");
  const [exporting, setExporting] = useState(false);
  const [detailUser, setDetailUser] = useState<{ id: string; name: string; email: string | null } | null>(null);
  const [moveItem, setMoveItem] = useState<AppReviewItem | null>(null);
  const [rejectItem, setRejectItem] = useState<AppReviewItem | null>(null);
  const [bulkReject, setBulkReject] = useState(false);
  const [confirmRemoveApp, setConfirmRemoveApp] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setApp(await api.getAppReviewApp(campaignId, appId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load application.");
    } finally {
      setLoading(false);
    }
  }, [campaignId, appId]);

  const loadUsage = useCallback(async () => {
    setUsageStatus("loading");
    try {
      const res = await api.getAppReviewAppUsage(campaignId, appId);
      setUsage(res.last_by_user || {});
      setUsageStatus(res.status === "ok" ? "ok" : "unavailable");
      setUsageError(res.status === "ok" ? null : res.error ?? null);
    } catch (err) {
      setUsageStatus("unavailable");
      setUsageError(err instanceof Error ? err.message : null);
    }
  }, [campaignId, appId]);

  const loadPerms = useCallback(async () => {
    setPermsStatus("loading");
    try {
      const res = await api.getAppReviewAppPermissions(campaignId, appId);
      setPerms(res);
      setPermsStatus(res.status === "ok" ? "ok" : "unavailable");
    } catch {
      setPermsStatus("unavailable");
    }
  }, [campaignId, appId]);

  useEffect(() => {
    void load();
    void loadUsage();
    void loadPerms();
  }, [load, loadUsage, loadPerms]);

  const commitDecision = async (
    item: AppReviewItem,
    decision: AppReviewDecisionValue,
    moveTarget: string | null,
    approver: Approver | null = null,
  ) => {
    setSavingId(item.id);
    setError(null);
    try {
      await api.submitAppReviewDecisions(campaignId, {
        decisions: [
          {
            item_id: item.id,
            decision,
            move_target_group: moveTarget,
            approver_email: approver?.email ?? null,
            approver_name: approver?.name ?? null,
          },
        ],
      });
      await load();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save decision.");
    } finally {
      setSavingId(null);
    }
  };

  const decide = async (item: AppReviewItem, decision: AppReviewDecisionValue) => {
    // Remediation decisions open an in-product confirm dialog with a mandatory approver.
    if (decision === "move_group") {
      setMoveItem(item);
      return;
    }
    if (decision === "reject") {
      setRejectItem(item);
      return;
    }
    await commitDecision(item, decision, null);
  };

  const commitBulkReject = async (approver: Approver) => {
    if (selected.size === 0) return;
    setBusyAction(true);
    setError(null);
    try {
      await api.submitAppReviewDecisions(campaignId, {
        decisions: Array.from(selected).map((id) => ({
          item_id: id,
          decision: "reject" as AppReviewDecisionValue,
          move_target_group: null,
          approver_email: approver.email,
          approver_name: approver.name,
        })),
      });
      setSelected(new Set());
      setBulkReject(false);
      await load();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save decisions.");
    } finally {
      setBusyAction(false);
    }
  };

  const bulkDecide = async (decision: AppReviewDecisionValue) => {
    if (selected.size === 0) return;
    // Bulk reject requires an approver — route through the confirm dialog.
    if (decision === "reject") {
      setBulkReject(true);
      return;
    }
    setBusyAction(true);
    setError(null);
    try {
      await api.submitAppReviewDecisions(campaignId, {
        decisions: Array.from(selected).map((id) => ({ item_id: id, decision, move_target_group: null })),
      });
      setSelected(new Set());
      await load();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save decisions.");
    } finally {
      setBusyAction(false);
    }
  };

  const removeApp = async () => {
    setConfirmRemoveApp(false);
    setBusyAction(true);
    setError(null);
    try {
      await api.removeAppReviewApp(campaignId, appId);
      await load();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to flag app for removal.");
    } finally {
      setBusyAction(false);
    }
  };

  const exportXlsx = async () => {
    if (!app || exporting) return;
    setExporting(true);
    setError(null);
    try {
      // Fetch every group's members so the export is the *whole* picture, not just expanded rows.
      const memberResults = await Promise.all(
        app.groups.map(async (g) => {
          try {
            const res = await api.getAppReviewGroupMembers(campaignId, g.id);
            return { group: g, members: res.status === "ok" ? res.members : [], status: res.status };
          } catch {
            return { group: g, members: [] as AppReviewGroupMember[], status: "failed" };
          }
        }),
      );

      const overviewSheet: XlsxSheet = {
        name: "Overview",
        title: app.display_name,
        columns: [
          { header: "Field", key: "field", width: 26 },
          { header: "Value", key: "value", width: 64 },
        ],
        rows: [
          { field: "Application", value: app.display_name },
          { field: "SSO type", value: ssoLabel(app.sso_type) },
          { field: "Source", value: sourceLabel(app.app_source) },
          { field: "Account enabled", value: app.account_enabled === false ? "No (disabled)" : "Yes" },
          { field: "Owner", value: app.owner_resolved ? app.owners.map((o) => o.display_name).join("; ") : "No owner assigned" },
          { field: "Risk level", value: app.risk_level },
          { field: "Risk flags", value: app.risk_flags.map((f) => RISK_FLAG_LABELS[f] ?? f).join(", ") || "None" },
          { field: "Direct users", value: app.direct_users.length },
          { field: "Groups", value: app.groups.length },
          { field: "Removal case", value: app.removal_case_number ?? "—" },
        ],
      };

      const directUsersSheet: XlsxSheet = {
        name: "Direct users",
        title: `Direct users (${app.direct_users.length})`,
        columns: [
          { header: "User", key: "user", width: 30 },
          { header: "Email", key: "email", width: 34 },
          { header: "Permission", key: "permission", width: 22 },
          { header: "Access tier", key: "tier", width: 16 },
          { header: "Privileged (PIM)", key: "pim", width: 16 },
          { header: "Last used", key: "lastused", width: 16 },
          { header: "Decision", key: "decision", width: 14 },
          { header: "Case", key: "case", width: 16 },
        ],
        rows: app.direct_users.map((u) => ({
          user: u.principal_display_name,
          email: u.principal_email ?? "",
          permission: u.app_role_name ?? "Default Access",
          tier: tierMeta(u.app_role_tier).label,
          pim: u.privileged_pim ? "Yes" : "",
          lastused: usageStatus === "ok" ? formatLastUsed(usage[u.principal_id ?? ""]).label : "unknown",
          decision: u.decision ?? "pending",
          case: u.remediation_case_number ?? "",
        })),
      };

      const groupsSheet: XlsxSheet = {
        name: "Groups",
        title: `Group assignments (${app.groups.length})`,
        columns: [
          { header: "Group", key: "group", width: 34 },
          { header: "Members", key: "members", width: 12 },
          { header: "Permission", key: "permission", width: 22 },
          { header: "Access tier", key: "tier", width: 16 },
          { header: "Privileged (PIM)", key: "pim", width: 16 },
          { header: "Decision", key: "decision", width: 14 },
          { header: "Case", key: "case", width: 16 },
        ],
        rows: app.groups.map((g) => ({
          group: g.principal_display_name,
          members: g.group_member_count ?? "",
          permission: g.app_role_name ?? "Default Access",
          tier: tierMeta(g.app_role_tier).label,
          pim: g.privileged_pim ? "Yes" : "",
          decision: g.decision ?? "pending",
          case: g.remediation_case_number ?? "",
        })),
      };

      const memberDecisionLabel: Record<AppReviewMemberDecisionValue, string> = {
        approve: "Approve",
        make_direct: "Make direct",
        remove: "Remove from group",
      };
      const memberRows = memberResults.flatMap((r) =>
        r.members.map((m) => ({
          group: r.group.principal_display_name,
          member: m.display_name,
          email: m.email ?? "",
          lastused: usageStatus === "ok" ? formatLastUsed(usage[m.id ?? ""]).label : "unknown",
          decision: m.decision ? memberDecisionLabel[m.decision] : "",
          case: m.remediation_case_number ?? "",
        })),
      );
      const membersSheet: XlsxSheet = {
        name: "Group members",
        title: "Group members (expanded)",
        columns: [
          { header: "Group", key: "group", width: 30 },
          { header: "Member", key: "member", width: 30 },
          { header: "Email", key: "email", width: 34 },
          { header: "Last used", key: "lastused", width: 16 },
          { header: "Decision", key: "decision", width: 16 },
          { header: "Case", key: "case", width: 16 },
        ],
        rows: memberRows.length > 0 ? memberRows : [{ group: "—", member: "No members resolved", email: "", lastused: "", decision: "", case: "" }],
      };

      const permsRows: Array<Record<string, string | number>> = [];
      if (perms) {
        for (const scope of perms.delegated_scopes) permsRows.push({ kind: "Delegated scope", name: scope, detail: "on behalf of user" });
        for (const p of perms.app_permissions) permsRows.push({ kind: "Application permission", name: p.resource, detail: `${p.count} role(s)` });
      }
      const permsSheet: XlsxSheet = {
        name: "API permissions",
        title: "API permissions (OAuth)",
        columns: [
          { header: "Kind", key: "kind", width: 24 },
          { header: "Permission / Resource", key: "name", width: 36 },
          { header: "Detail", key: "detail", width: 26 },
        ],
        rows: permsRows.length > 0 ? permsRows : [{ kind: "—", name: "No API permissions granted", detail: "" }],
      };

      const safeName = app.display_name.replace(/[^a-z0-9]+/gi, "_");
      await downloadXlsx(`${safeName}_access`, [overviewSheet, directUsersSheet, groupsSheet, membersSheet, permsSheet]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to export.");
    } finally {
      setExporting(false);
    }
  };

  const toggleSelect = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const tierMatch = (item: AppReviewItem) => tierFilter === "all" || item.app_role_tier === tierFilter;
  const directUsers = app ? app.direct_users.filter(tierMatch) : [];
  const groupItems = app ? app.groups.filter(tierMatch) : [];

  const selectableIds = [...directUsers, ...groupItems].map((i) => i.id);
  const allSelected = selectableIds.length > 0 && selectableIds.every((id) => selected.has(id));
  const toggleSelectAll = () => setSelected(allSelected ? new Set() : new Set(selectableIds));

  const tierCounts = app
    ? [...app.direct_users, ...app.groups].reduce(
        (acc, i) => {
          acc[i.app_role_tier] = (acc[i.app_role_tier] ?? 0) + 1;
          return acc;
        },
        {} as Record<string, number>,
      )
    : {};

  const disabled = app?.account_enabled === false;
  const flaggedForRemoval = !!app?.removal_case_number;
  const noAssignments = !!app && app.direct_users.length === 0 && app.groups.length === 0;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/30 backdrop-blur-sm" onClick={onClose}>
      <div
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sticky top-0 z-10 border-b border-gray-100 bg-white px-6 py-4">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <h3 className="truncate text-lg font-semibold text-slate-950">{app?.display_name ?? "Application"}</h3>
              {app ? (
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                  <Badge variant={ssoBadgeVariant(app.sso_type)}>{ssoLabel(app.sso_type)}</Badge>
                  <Badge variant="outline">{sourceLabel(app.app_source)}</Badge>
                  {disabled ? (
                    <Badge variant="gray">
                      <PowerOff className="mr-1 h-3 w-3" /> Disabled
                    </Badge>
                  ) : null}
                  {app.risk_flags.map((flag) => (
                    <Badge key={flag} variant="red">
                      <AlertTriangle className="mr-1 h-3 w-3" />
                      {RISK_FLAG_LABELS[flag] ?? flag}
                    </Badge>
                  ))}
                  {app.owner_resolved && app.owners[0] ? (
                    <span className="inline-flex items-center gap-1">
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" /> {app.owners.map((o) => o.display_name).join(", ")}
                    </span>
                  ) : (
                    <span className="text-amber-600">No owner assigned</span>
                  )}
                </div>
              ) : null}
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <Button size="sm" variant="outline" disabled={!app || exporting} onClick={() => void exportXlsx()}>
                {exporting ? <Spinner size={14} className="mr-1.5" /> : <Download className="mr-1.5 h-3.5 w-3.5" />}
                {exporting ? "Exporting…" : "Export"}
              </Button>
              <Button variant="ghost" size="icon" onClick={onClose}>
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>
          {app ? (
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-400">
              <span>{app.direct_users.length} direct users</span>
              <span>{app.groups.length} groups</span>
              {usageStatus === "unavailable" ? (
                <span
                  className="cursor-help text-amber-500 underline decoration-dotted underline-offset-2"
                  title={
                    usageError
                      ? `Sign-in logs error: ${usageError}\n\nThis usually means the app lacks AuditLog.Read.All, or the tenant has no Entra ID P1 license (sign-in logs are P1-gated).`
                      : "Sign-in logs unavailable — needs AuditLog.Read.All + Entra ID P1."
                  }
                >
                  Last-used unavailable — why?
                </span>
              ) : null}
              {usageStatus === "loading" ? <InlineLoading label="Loading usage…" className="text-xs" size={12} /> : null}
            </div>
          ) : null}
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}
          {flaggedForRemoval ? (
            <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              <AlertTriangle className="h-4 w-4" />
              Flagged for removal — remediation case <span className="font-semibold">{app?.removal_case_number}</span>
            </div>
          ) : null}

          {loading || !app ? (
            <div className="flex justify-center rounded-xl border border-dashed border-slate-200 p-8">
              <InlineLoading label="Loading access…" />
            </div>
          ) : (
            <>
              {/* Bulk action bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gray-200 bg-slate-50 px-4 py-2.5">
                <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-slate-600">
                  <input type="checkbox" checked={allSelected} onChange={toggleSelectAll} className="h-4 w-4 rounded border-slate-300" />
                  {selected.size > 0 ? `${selected.size} selected` : "Select all"}
                </label>
                <div className="flex items-center gap-2">
                  {selected.size > 0 ? (
                    <>
                      <Button size="sm" variant="outline" disabled={busyAction} onClick={() => void bulkDecide("approve")}>
                        <Check className="mr-1.5 h-3.5 w-3.5" /> Approve
                      </Button>
                      <Button size="sm" variant="outline" disabled={busyAction} onClick={() => void bulkDecide("reject")}>
                        <X className="mr-1.5 h-3.5 w-3.5" /> Reject
                      </Button>
                    </>
                  ) : null}
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busyAction || flaggedForRemoval}
                    className="border-rose-200 text-rose-600 hover:bg-rose-50"
                    onClick={() => setConfirmRemoveApp(true)}
                  >
                    <Trash2 className="mr-1.5 h-3.5 w-3.5" /> {noAssignments ? "Remove app (no access)" : "Flag app for removal"}
                  </Button>
                </div>
              </div>

              {/* Access-tier filter */}
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-medium uppercase tracking-wide text-slate-400">Access tier</span>
                {([
                  { key: "all", label: "All" },
                  { key: "privileged", label: `Privileged (${tierCounts.privileged ?? 0})` },
                  { key: "standard", label: `Standard (${tierCounts.standard ?? 0})` },
                  { key: "default_access", label: `Default access (${tierCounts.default_access ?? 0})` },
                ] as const).map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setTierFilter(t.key)}
                    className={cn(
                      "rounded-full border px-3 py-1 text-xs font-medium transition",
                      tierFilter === t.key ? "border-slate-800 bg-slate-800 text-white" : "border-gray-200 text-slate-500 hover:bg-slate-50",
                    )}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {/* Direct users */}
              <section>
                <div className="mb-2 flex items-center gap-2">
                  <UserCog className="h-4 w-4 text-slate-400" />
                  <h4 className="text-sm font-semibold text-slate-800">Direct users ({directUsers.length})</h4>
                </div>
                {directUsers.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-slate-500">No direct user assignments.</p>
                ) : (
                  <div className="overflow-hidden rounded-xl border border-gray-200">
                    <table className="w-full text-sm">
                      <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-400">
                        <tr>
                          <th className="w-8 px-3 py-2"></th>
                          <th className="px-3 py-2">User</th>
                          <th className="px-3 py-2">Permission</th>
                          <th className="px-3 py-2">Last used</th>
                          <th className="px-3 py-2 text-right">Certify</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {directUsers.map((item) => (
                          <DirectUserRow
                            key={item.id}
                            item={item}
                            saving={savingId === item.id}
                            onDecide={decide}
                            lastUsed={usage[item.principal_id ?? ""]}
                            usageStatus={usageStatus}
                            selected={selected.has(item.id)}
                            onToggle={() => toggleSelect(item.id)}
                            onOpenUser={
                              item.principal_id
                                ? () =>
                                    setDetailUser({
                                      id: item.principal_id as string,
                                      name: item.principal_display_name,
                                      email: item.principal_email,
                                    })
                                : undefined
                            }
                          />
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Group assignments */}
              <section>
                <div className="mb-2 flex items-center gap-2">
                  <Users className="h-4 w-4 text-slate-400" />
                  <h4 className="text-sm font-semibold text-slate-800">Group assignments ({groupItems.length})</h4>
                </div>
                {groupItems.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-slate-500">No group assignments.</p>
                ) : (
                  <div className="space-y-2">
                    {groupItems.map((item) => (
                      <GroupRow
                        key={item.id}
                        campaignId={campaignId}
                        item={item}
                        saving={savingId === item.id}
                        onDecide={decide}
                        usage={usage}
                        usageStatus={usageStatus}
                        selected={selected.has(item.id)}
                        onToggle={() => toggleSelect(item.id)}
                        onOpenUser={(member) => setDetailUser(member)}
                      />
                    ))}
                  </div>
                )}
              </section>

              {/* API permissions (OAuth) */}
              <section>
                <div className="mb-2 flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-slate-400" />
                  <h4 className="text-sm font-semibold text-slate-800">API permissions (OAuth)</h4>
                  <span className="text-xs text-slate-400">what this app can call on users&apos; behalf</span>
                </div>
                {permsStatus === "loading" ? (
                  <div className="rounded-lg border border-dashed border-slate-200 p-4">
                    <InlineLoading label="Loading permissions…" />
                  </div>
                ) : permsStatus === "unavailable" ? (
                  <p className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-amber-600">
                    API permissions not accessible with the current Graph scope.
                  </p>
                ) : perms && (perms.delegated_scopes.length > 0 || perms.app_permissions.length > 0) ? (
                  <div className="space-y-3 rounded-xl border border-gray-200 p-3">
                    {perms.delegated_scopes.length > 0 ? (
                      <div>
                        <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-slate-400">
                          Delegated scopes ({perms.delegated_scopes.length})
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {perms.delegated_scopes.map((scope) => (
                            <Badge key={scope} variant={isPrivilegedRole(scope) || /write|readwrite|manage|fullcontrol/i.test(scope) ? "red" : "gray"}>
                              {scope}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    ) : null}
                    {perms.app_permissions.length > 0 ? (
                      <div>
                        <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-slate-400">Application permissions</p>
                        <ul className="space-y-1 text-sm text-slate-600">
                          {perms.app_permissions.map((p) => (
                            <li key={p.resource} className="flex items-center justify-between gap-2">
                              <span>{p.resource}</span>
                              <Badge variant="outline">{p.count} role(s)</Badge>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <p className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                    No API permissions granted to this app.
                  </p>
                )}
              </section>
            </>
          )}
        </div>

        {detailUser ? (
          <UserDetailModal
            campaignId={campaignId}
            appId={appId}
            principalId={detailUser.id}
            displayName={detailUser.name}
            email={detailUser.email}
            onClose={() => setDetailUser(null)}
          />
        ) : null}

        {moveItem ? (
          <MoveGroupModal
            userName={moveItem.principal_display_name}
            groups={Array.from(new Set((app?.groups ?? []).map((g) => g.principal_display_name).filter(Boolean)))}
            currentTarget={moveItem.move_target_group}
            saving={savingId === moveItem.id}
            onClose={() => setMoveItem(null)}
            onConfirm={async (target, approver) => {
              const item = moveItem;
              setMoveItem(null);
              if (item) await commitDecision(item, "move_group", target, approver);
            }}
          />
        ) : null}

        {rejectItem ? (
          <RemediationConfirmModal
            title="Reject direct access"
            description={`Revoke direct access for ${rejectItem.principal_display_name}.`}
            confirmLabel="Reject access"
            saving={savingId === rejectItem.id}
            onClose={() => setRejectItem(null)}
            onConfirm={async (approver) => {
              const item = rejectItem;
              setRejectItem(null);
              if (item) await commitDecision(item, "reject", null, approver);
            }}
          />
        ) : null}

        {bulkReject ? (
          <RemediationConfirmModal
            title={`Reject ${selected.size} assignment${selected.size === 1 ? "" : "s"}`}
            description="Revoke direct access for the selected assignments."
            confirmLabel="Reject access"
            saving={busyAction}
            onClose={() => setBulkReject(false)}
            onConfirm={(approver) => void commitBulkReject(approver)}
          />
        ) : null}

        {confirmRemoveApp ? (
          <ConfirmDialog
            title={noAssignments ? "Remove application?" : "Flag application for removal?"}
            message="This creates a remove-access remediation case for the security team. No changes are written to Entra directly."
            confirmLabel={noAssignments ? "Remove app" : "Flag for removal"}
            saving={busyAction}
            onClose={() => setConfirmRemoveApp(false)}
            onConfirm={() => void removeApp()}
          />
        ) : null}
      </div>
    </div>
  );
}

function ConfirmDialog({
  title,
  message,
  confirmLabel = "Confirm",
  tone = "danger",
  saving,
  onClose,
  onConfirm,
}: {
  title: string;
  message: string;
  confirmLabel?: string;
  tone?: "danger" | "default";
  saving: boolean;
  onClose: () => void;
  onConfirm: () => void | Promise<void>;
}) {
  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="w-full max-w-sm overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="px-5 py-4">
          <h3 className="text-sm font-semibold text-slate-950">{title}</h3>
          <p className="mt-1.5 text-sm text-slate-500">{message}</p>
        </div>
        <div className="flex items-center justify-end gap-2 border-t border-gray-100 px-5 py-3">
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            size="sm"
            disabled={saving}
            className={tone === "danger" ? "bg-rose-600 hover:bg-rose-700" : undefined}
            onClick={() => void onConfirm()}
          >
            {saving ? <Spinner size={14} className="text-white" /> : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

function ApproverPicker({ value, onChange }: { value: Approver | null; onChange: (approver: Approver | null) => void }) {
  return (
    <UserPicker
      value={value}
      onChange={onChange}
      label="Approver"
      placeholder="Search a person to approve…"
      required
    />
  );
}

function RemediationConfirmModal({
  title,
  description,
  warning,
  confirmLabel,
  saving,
  onClose,
  onConfirm,
}: {
  title: string;
  description: string;
  warning?: string;
  confirmLabel: string;
  saving: boolean;
  onClose: () => void;
  onConfirm: (approver: Approver) => void | Promise<void>;
}) {
  const [approver, setApprover] = useState<Approver | null>(null);
  const canConfirm = !!approver && !saving;

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-gray-100 px-5 py-4">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-950">{title}</h3>
            <p className="text-xs text-slate-400">{description}</p>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="space-y-3 px-5 py-4">
          {warning ? (
            <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{warning}</span>
            </div>
          ) : null}
          <ApproverPicker value={approver} onChange={setApprover} />
          <p className="text-[11px] text-slate-400">
            The approver is recorded on the remediation case and audit log. No changes are written to Entra directly.
          </p>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-gray-100 px-5 py-3">
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" disabled={!canConfirm} onClick={() => approver && void onConfirm(approver)}>
            {saving ? <Spinner size={14} className="text-white" /> : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

function MoveGroupModal({
  userName,
  groups,
  currentTarget,
  saving,
  onClose,
  onConfirm,
}: {
  userName: string;
  groups: string[];
  currentTarget: string | null;
  saving: boolean;
  onClose: () => void;
  onConfirm: (target: string, approver: Approver) => void | Promise<void>;
}) {
  const [approver, setApprover] = useState<Approver | null>(null);
  const [selected, setSelected] = useState<string | null>(currentTarget && groups.includes(currentTarget) ? currentTarget : null);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState(currentTarget && !groups.includes(currentTarget) ? currentTarget : "");

  const target = creating ? newName.trim() : selected;
  const canConfirm = !!target && !!approver && !saving;

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-gray-100 px-5 py-4">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-950">Move to a group</h3>
            <p className="truncate text-xs text-slate-400">Move {userName} off direct access into a group.</p>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="max-h-[50vh] space-y-1.5 overflow-y-auto px-5 py-4">
          {groups.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-200 p-3 text-xs text-slate-500">
              No existing groups on this app. Create a new group below.
            </p>
          ) : (
            groups.map((g) => (
              <button
                key={g}
                type="button"
                onClick={() => {
                  setCreating(false);
                  setSelected(g);
                }}
                className={cn(
                  "flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition",
                  !creating && selected === g ? "border-[#a9d466] bg-[#f7fce9] text-slate-900" : "border-gray-200 text-slate-600 hover:bg-slate-50",
                )}
              >
                <Users className="h-4 w-4 text-slate-400" />
                <span className="truncate">{g}</span>
              </button>
            ))
          )}

          <button
            type="button"
            onClick={() => {
              setCreating(true);
              setSelected(null);
            }}
            className={cn(
              "flex w-full items-center gap-2 rounded-lg border border-dashed px-3 py-2 text-left text-sm transition",
              creating ? "border-[#a9d466] bg-[#f7fce9] text-slate-900" : "border-gray-300 text-slate-600 hover:bg-slate-50",
            )}
          >
            <UserCog className="h-4 w-4 text-slate-400" />
            <span>Create new group…</span>
          </button>

          {creating ? (
            <input
              autoFocus
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="New group name"
              className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2 text-sm outline-none focus:border-[#a9d466]"
            />
          ) : null}

          <div className="mt-3 border-t border-gray-100 pt-3">
            <ApproverPicker value={approver} onChange={setApprover} />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-gray-100 px-5 py-3">
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            size="sm"
            disabled={!canConfirm}
            onClick={() => {
              if (target && approver) void onConfirm(target, approver);
            }}
          >
            {saving ? <Spinner size={14} className="text-white" /> : "Move"}
          </Button>
        </div>
      </div>
    </div>
  );
}

const TIER_META: Record<string, { label: string; variant: "red" | "blue" | "gray"; hint: string }> = {
  privileged: { label: "Privileged", variant: "red", hint: "Elevated app role (admin / write / manage)" },
  standard: { label: "Standard", variant: "blue", hint: "Named app role (user / reader / member)" },
  default_access: {
    label: "Default access",
    variant: "gray",
    hint: "Entra grants sign-in only — the app manages its own permissions internally, so granularity is unknown here",
  },
};

function tierMeta(tier: string | null | undefined) {
  return TIER_META[tier ?? "default_access"] ?? TIER_META.default_access;
}

function PimChip() {
  return (
    <span
      title="Eligible for or assigned a privileged directory role (PIM) — high blast radius. Open the user for details."
      className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700"
    >
      <ShieldAlert className="h-3 w-3" /> PIM
    </span>
  );
}

function PermissionBadge({ role, tier }: { role: string | null | undefined; tier: string | null | undefined }) {
  const meta = tierMeta(tier);
  const label = role ?? "Default Access";
  return (
    <span className="inline-flex items-center gap-1.5" title={meta.hint}>
      <Badge variant={meta.variant}>{label}</Badge>
    </span>
  );
}

function LastUsedCell({ iso, status }: { iso: string | undefined; status: "loading" | "ok" | "unavailable" }) {
  if (status === "loading") return <Spinner size={12} />;
  if (status !== "ok") return <span className="text-slate-300" title="Sign-in logs not accessible (needs AuditLog.Read.All + Entra ID P1)">—</span>;
  const { label, tone } = formatLastUsed(iso);
  const title =
    tone === "never"
      ? "No interactive sign-in to this app in the last ~30 days (Entra sign-in log retention window). Open the user for their overall last sign-in."
      : "Most recent sign-in to this app (from Entra sign-in logs, ~30-day window)";
  return (
    <span
      className={cn("inline-flex items-center gap-1", tone === "never" ? "text-rose-500" : tone === "stale" ? "text-amber-600" : "text-slate-600")}
      title={title}
    >
      <Clock className="h-3.5 w-3.5" /> {label}
    </span>
  );
}

function DetailStat({ label, value, tone }: { label: string; value: string; tone?: "green" | "red" | "default" }) {
  return (
    <div className="rounded-xl border border-gray-200 p-3">
      <p className="text-xs uppercase tracking-wide text-slate-400">{label}</p>
      <p className={cn("mt-0.5 text-sm font-medium", tone === "red" ? "text-rose-600" : tone === "green" ? "text-emerald-600" : "text-slate-900")}>
        {value}
      </p>
    </div>
  );
}

function RoleSection({
  title,
  icon,
  section,
  unavailableHint,
  capabilityHint,
}: {
  title: string;
  icon: ReactNode;
  section: AppReviewRoleSection;
  unavailableHint: string;
  capabilityHint?: string;
}) {
  // Prefer the enriched details (name + description + capabilities); gracefully fall
  // back to plain role names if the catalog wasn't reachable.
  const cards: AppReviewRoleCapability[] =
    section.details && section.details.length > 0
      ? section.details
      : section.roles.map((name) => ({
          name,
          description: null,
          privileged: null,
          is_builtin: null,
          action_count: 0,
          capabilities: [],
          assigned_via: [],
        }));

  return (
    <section>
      <div className="mb-2 flex items-center gap-2">
        {icon}
        <h4 className="text-sm font-semibold text-slate-800">{title}</h4>
        {capabilityHint && cards.length > 0 ? <span className="text-xs font-normal text-slate-400">· {capabilityHint}</span> : null}
      </div>
      {section.status !== "ok" ? (
        <p className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-amber-600">{unavailableHint}</p>
      ) : cards.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-slate-500">None</p>
      ) : (
        <div className="space-y-2">
          {cards.map((role) => {
            const privileged = role.privileged ?? isPrivilegedRole(role.name);
            return (
              <div
                key={role.name}
                className={cn(
                  "rounded-xl border p-3",
                  privileged ? "border-rose-200 bg-rose-50/50" : "border-gray-200 bg-white",
                )}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-slate-900">{role.name}</span>
                  {privileged ? <Badge variant="red">Privileged</Badge> : null}
                  {(role.assigned_via ?? []).map((via) => (
                    <Badge key={via} variant={via === "Direct" ? "gray" : "blue"}>
                      {via === "Direct" ? "Direct" : via}
                    </Badge>
                  ))}
                  {role.action_count > 0 ? (
                    <span className="text-xs text-slate-400">{role.action_count} permissions</span>
                  ) : null}
                </div>
                {role.description ? <p className="mt-1 text-xs leading-relaxed text-slate-500">{role.description}</p> : null}
                {role.capabilities.length > 0 ? (
                  <div className="mt-2">
                    <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-400">If activated, can</p>
                    <div className="flex flex-wrap gap-1.5">
                      {role.capabilities.map((cap) => {
                        const risky = /escalation|credential|password|full directory/i.test(cap);
                        return (
                          <Badge key={cap} variant={risky ? "yellow" : "violet"}>
                            {cap}
                          </Badge>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

function UserDetailModal({
  campaignId,
  appId,
  principalId,
  displayName,
  email,
  onClose,
}: {
  campaignId: string;
  appId: string;
  principalId: string;
  displayName: string;
  email: string | null;
  onClose: () => void;
}) {
  const [data, setData] = useState<AppReviewUserActivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getAppReviewUserActivity(campaignId, appId, principalId);
        if (active) setData(res);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Unable to load user activity.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [campaignId, appId, principalId]);

  const user = data?.user;
  const signins = data?.app_signins;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-gray-100 bg-white px-6 py-4">
          <div className="min-w-0">
            <h3 className="truncate text-lg font-semibold text-slate-950">{displayName}</h3>
            <p className="truncate text-xs text-slate-400">{email ?? "no email"}</p>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="space-y-5 px-6 py-5">
          {loading ? (
            <div className="flex justify-center p-8">
              <InlineLoading label="Loading user activity…" />
            </div>
          ) : error ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div>
          ) : data ? (
            <>
              {user?.error ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                  Directory profile not accessible: {user.error}
                </div>
              ) : null}

              <section className="grid grid-cols-2 gap-3">
                <DetailStat
                  label="Account"
                  value={user?.account_enabled === false ? "Disabled" : "Enabled"}
                  tone={user?.account_enabled === false ? "red" : "green"}
                />
                <DetailStat
                  label="Last sign-in (overall)"
                  value={user?.last_sign_in_overall ? formatDateTime(user.last_sign_in_overall) : "No record"}
                />
                <DetailStat
                  label="Last non-interactive"
                  value={user?.last_non_interactive ? formatDateTime(user.last_non_interactive) : "—"}
                />
                <DetailStat label="Account created" value={user?.created_at ? formatDateTime(user.created_at) : "—"} />
              </section>

              <section>
                <div className="mb-2 flex items-center gap-2">
                  <Clock className="h-4 w-4 text-slate-400" />
                  <h4 className="text-sm font-semibold text-slate-800">Sign-ins to this app (last ~30 days)</h4>
                </div>
                {signins && signins.status !== "ok" ? (
                  <p className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-amber-600">
                    Sign-in logs not accessible (needs AuditLog.Read.All + Entra ID P1).
                  </p>
                ) : (
                  <>
                    <div className="mb-2 flex flex-wrap items-center gap-4 text-sm text-slate-600">
                      <span>
                        <span className="text-lg font-semibold text-slate-900">
                          {signins?.count ?? 0}
                          {signins?.capped ? "+" : ""}
                        </span>{" "}
                        sign-ins
                      </span>
                      <span>Last: {signins?.last ? formatDateTime(signins.last) : "No sign-in in window"}</span>
                    </div>
                    {signins && signins.recent.length > 0 ? (
                      <div className="overflow-hidden rounded-xl border border-gray-200">
                        <table className="w-full text-xs">
                          <thead className="bg-slate-50 text-left uppercase tracking-wide text-slate-400">
                            <tr>
                              <th className="px-3 py-2">When</th>
                              <th className="px-3 py-2">Result</th>
                              <th className="px-3 py-2">Client</th>
                              <th className="px-3 py-2">Location</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-gray-100">
                            {signins.recent.map((ev, idx) => (
                              <tr key={`${ev.created_at}-${idx}`}>
                                <td className="px-3 py-2 text-slate-700">{ev.created_at ? formatDateTime(ev.created_at) : "—"}</td>
                                <td className="px-3 py-2">
                                  <Badge variant={ev.success ? "green" : "red"}>{ev.success ? "Success" : "Failed"}</Badge>
                                </td>
                                <td className="px-3 py-2 text-slate-500">{ev.client_app ?? "—"}</td>
                                <td className="px-3 py-2 text-slate-500">{ev.location || ev.ip || "—"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-slate-500">
                        No sign-in events to this app in the retention window.
                      </p>
                    )}
                  </>
                )}
              </section>

              <RoleSection
                title="Directory roles (active)"
                icon={<ShieldCheck className="h-4 w-4 text-slate-400" />}
                section={data.directory_roles}
                unavailableHint="Directory role data not accessible (needs RoleManagement.Read.Directory)."
              />
              <RoleSection
                title="PIM-eligible roles (just-in-time)"
                icon={<ShieldAlert className="h-4 w-4 text-slate-400" />}
                section={data.pim_eligible_roles}
                unavailableHint="PIM data not accessible (needs RoleManagement.Read.Directory)."
                capabilityHint="what this user could activate"
              />
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function CertifyActions({
  item,
  saving,
  onDecide,
  allowMove,
}: {
  item: AppReviewItem;
  saving: boolean;
  onDecide: (item: AppReviewItem, decision: AppReviewDecisionValue) => void;
  allowMove: boolean;
}) {
  const current = decisionBadge(item.decision);
  if (saving) return <Spinner size={16} />;
  return (
    <div className="flex items-center justify-end gap-1.5">
      {item.decision ? <Badge variant={current.variant}>{current.label}</Badge> : null}
      {item.remediation_case_number ? <Badge variant="outline">{item.remediation_case_number}</Badge> : null}
      <button
        type="button"
        title="Approve"
        onClick={() => onDecide(item, "approve")}
        className={cn(
          "inline-flex h-7 w-7 items-center justify-center rounded-md border transition",
          item.decision === "approve" ? "border-emerald-500 bg-emerald-500 text-white" : "border-gray-200 text-slate-500 hover:bg-emerald-50 hover:text-emerald-600",
        )}
      >
        <Check className="h-3.5 w-3.5" />
      </button>
      {allowMove ? (
        <button
          type="button"
          title="Move to a group"
          onClick={() => onDecide(item, "move_group")}
          className={cn(
            "inline-flex h-7 items-center justify-center gap-1 rounded-md border px-2 text-xs font-medium transition",
            item.decision === "move_group" ? "border-blue-500 bg-blue-500 text-white" : "border-gray-200 text-slate-500 hover:bg-blue-50 hover:text-blue-600",
          )}
        >
          <UserCog className="h-3.5 w-3.5" /> Move
        </button>
      ) : null}
      <button
        type="button"
        title="Reject / remove access"
        onClick={() => onDecide(item, "reject")}
        className={cn(
          "inline-flex h-7 w-7 items-center justify-center rounded-md border transition",
          item.decision === "reject" ? "border-rose-500 bg-rose-500 text-white" : "border-gray-200 text-slate-500 hover:bg-rose-50 hover:text-rose-600",
        )}
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function DirectUserRow({
  item,
  saving,
  onDecide,
  lastUsed,
  usageStatus,
  selected,
  onToggle,
  onOpenUser,
}: {
  item: AppReviewItem;
  saving: boolean;
  onDecide: (item: AppReviewItem, decision: AppReviewDecisionValue) => void;
  lastUsed: string | undefined;
  usageStatus: "loading" | "ok" | "unavailable";
  selected: boolean;
  onToggle: () => void;
  onOpenUser?: () => void;
}) {
  return (
    <tr className={cn("align-middle", selected ? "bg-[#f7fce9]" : "hover:bg-slate-50")}>
      <td className="px-3 py-2">
        <input type="checkbox" checked={selected} onChange={onToggle} className="h-4 w-4 rounded border-slate-300" />
      </td>
      <td className="px-3 py-2">
        {onOpenUser ? (
          <button type="button" onClick={onOpenUser} className="group text-left">
            <span className="flex items-center gap-1.5">
              <span className="font-medium text-slate-900 underline-offset-2 group-hover:text-[#2f4700] group-hover:underline">
                {item.principal_display_name}
              </span>
              {item.privileged_pim ? <PimChip /> : null}
            </span>
            <p className="text-xs text-slate-400">
              {item.principal_email ?? "no email"}
              {item.move_target_group ? ` · → ${item.move_target_group}` : ""}
            </p>
          </button>
        ) : (
          <>
            <span className="flex items-center gap-1.5">
              <span className="font-medium text-slate-900">{item.principal_display_name}</span>
              {item.privileged_pim ? <PimChip /> : null}
            </span>
            <p className="text-xs text-slate-400">
              {item.principal_email ?? "no email"}
              {item.move_target_group ? ` · → ${item.move_target_group}` : ""}
            </p>
          </>
        )}
      </td>
      <td className="px-3 py-2">
        <PermissionBadge role={item.app_role_name} tier={item.app_role_tier} />
      </td>
      <td className="px-3 py-2 text-xs">
        <LastUsedCell iso={lastUsed} status={usageStatus} />
      </td>
      <td className="px-3 py-2">
        <CertifyActions item={item} saving={saving} onDecide={onDecide} allowMove />
      </td>
    </tr>
  );
}

function GroupRow({
  campaignId,
  item,
  saving,
  onDecide,
  usage,
  usageStatus,
  selected,
  onToggle,
  onOpenUser,
}: {
  campaignId: string;
  item: AppReviewItem;
  saving: boolean;
  onDecide: (item: AppReviewItem, decision: AppReviewDecisionValue) => void;
  usage: Record<string, string>;
  usageStatus: "loading" | "ok" | "unavailable";
  selected: boolean;
  onToggle: () => void;
  onOpenUser: (member: { id: string; name: string; email: string | null }) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [members, setMembers] = useState<AppReviewGroupMember[] | null>(null);
  const [liveCount, setLiveCount] = useState<number | null>(null);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [membersError, setMembersError] = useState<string | null>(null);

  const toggle = async () => {
    const next = !expanded;
    setExpanded(next);
    if (next && members === null && !loadingMembers) {
      setLoadingMembers(true);
      setMembersError(null);
      try {
        const result = await api.getAppReviewGroupMembers(campaignId, item.id);
        setMembers(result.members);
        if (result.status === "ok") setLiveCount(result.count);
        if (result.status !== "ok") setMembersError(result.error ?? "Members not accessible.");
      } catch (err) {
        setMembersError(err instanceof Error ? err.message : "Unable to load members.");
      } finally {
        setLoadingMembers(false);
      }
    }
  };

  const handleMemberDecided = (memberId: string, res: AppReviewMemberDecisionResponse) => {
    setMembers((prev) =>
      prev
        ? prev.map((m) =>
            m.id === memberId
              ? {
                  ...m,
                  decision: res.decision,
                  decision_note: res.decision_note,
                  remediation_case_number: res.remediation_case_number,
                  decided_by_email: res.decided_by_email,
                  decided_at: res.decided_at,
                }
              : m,
          )
        : prev,
    );
  };

  return (
    <div className={cn("rounded-xl border", selected ? "border-[#a9d466] bg-[#f7fce9]" : "border-gray-200")}>
      <div className="flex items-center gap-3 p-3">
        <input type="checkbox" checked={selected} onChange={onToggle} className="h-4 w-4 rounded border-slate-300" />
        <button type="button" onClick={() => void toggle()} className="flex flex-1 items-center gap-2 text-left">
          {expanded ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
          <div className="min-w-0">
            <span className="flex items-center gap-1.5">
              <span className="truncate text-sm font-medium text-slate-900">{item.principal_display_name}</span>
              {item.privileged_pim ? <PimChip /> : null}
            </span>
            <p className="text-xs text-slate-400">Group · {liveCount ?? item.group_member_count ?? "?"} members</p>
          </div>
        </button>
        <PermissionBadge role={item.app_role_name} tier={item.app_role_tier} />
        <CertifyActions item={item} saving={saving} onDecide={onDecide} allowMove={false} />
      </div>
      {expanded ? (
        <div className="border-t border-gray-100 bg-slate-50/60 px-4 py-3">
          {loadingMembers ? (
            <InlineLoading label="Loading members…" className="text-xs" size={12} />
          ) : membersError ? (
            <p className="text-xs text-amber-600">{membersError}</p>
          ) : members && members.length > 0 ? (
            <ul className="grid gap-1.5">
              {members.map((member) => (
                <MemberRow
                  key={member.id ?? member.display_name}
                  campaignId={campaignId}
                  groupItemId={item.id}
                  member={member}
                  lastUsed={usage[member.id ?? ""]}
                  usageStatus={usageStatus}
                  onOpenUser={onOpenUser}
                  onDecided={handleMemberDecided}
                />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500">No members found.</p>
          )}
        </div>
      ) : null}
    </div>
  );
}

function MemberRow({
  campaignId,
  groupItemId,
  member,
  lastUsed,
  usageStatus,
  onOpenUser,
  onDecided,
}: {
  campaignId: string;
  groupItemId: string;
  member: AppReviewGroupMember;
  lastUsed: string | undefined;
  usageStatus: "loading" | "ok" | "unavailable";
  onOpenUser: (member: { id: string; name: string; email: string | null }) => void;
  onDecided: (memberId: string, res: AppReviewMemberDecisionResponse) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"make_direct" | "remove" | null>(null);

  const decide = async (decision: AppReviewMemberDecisionValue, approver: Approver | null = null) => {
    if (!member.id) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.submitAppReviewMemberDecision(campaignId, groupItemId, {
        member_id: member.id,
        member_display_name: member.display_name,
        member_email: member.email,
        decision,
        approver_email: approver?.email ?? null,
        approver_name: approver?.name ?? null,
      });
      onDecided(member.id, res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save decision.");
    } finally {
      setBusy(false);
    }
  };

  const btn = (active: boolean, activeCls: string, hoverCls: string) =>
    cn(
      "inline-flex h-6 w-6 items-center justify-center rounded-md border transition",
      active ? activeCls : cn("border-gray-200 text-slate-400", hoverCls),
    );

  return (
    <li className="flex items-center justify-between gap-2 rounded-lg bg-white px-2 py-1.5 text-xs text-slate-600">
      <div className="min-w-0 flex-1">
        {member.id ? (
          <button
            type="button"
            onClick={() => onOpenUser({ id: member.id as string, name: member.display_name, email: member.email })}
            className="truncate text-left hover:text-[#2f4700] hover:underline"
          >
            {member.display_name}
            {member.email ? <span className="text-slate-400"> · {member.email}</span> : null}
          </button>
        ) : (
          <span className="truncate">
            {member.display_name}
            {member.email ? <span className="text-slate-400"> · {member.email}</span> : null}
          </span>
        )}
        {error ? <p className="mt-0.5 text-[11px] text-rose-600">{error}</p> : null}
      </div>

      <LastUsedCell iso={lastUsed} status={usageStatus} />

      {member.remediation_case_number ? (
        <Badge variant="outline">{member.remediation_case_number}</Badge>
      ) : null}

      {busy ? (
        <Spinner size={14} />
      ) : member.id ? (
        <div className="flex items-center gap-1">
          <button
            type="button"
            title="Approve (keep as-is)"
            onClick={() => void decide("approve")}
            className={btn(member.decision === "approve", "border-emerald-500 bg-emerald-500 text-white", "hover:bg-emerald-50 hover:text-emerald-600")}
          >
            <Check className="h-3 w-3" />
          </button>
          <button
            type="button"
            title="Make direct user on this app"
            onClick={() => setConfirm("make_direct")}
            className={cn(
              "inline-flex h-6 items-center justify-center gap-1 rounded-md border px-1.5 text-[11px] font-medium transition",
              member.decision === "make_direct" ? "border-blue-500 bg-blue-500 text-white" : "border-gray-200 text-slate-400 hover:bg-blue-50 hover:text-blue-600",
            )}
          >
            <UserCog className="h-3 w-3" /> Direct
          </button>
          <button
            type="button"
            title="Remove from group"
            onClick={() => setConfirm("remove")}
            className={btn(member.decision === "remove", "border-rose-500 bg-rose-500 text-white", "hover:bg-rose-50 hover:text-rose-600")}
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      ) : null}

      {confirm ? (
        <RemediationConfirmModal
          title={confirm === "make_direct" ? "Make direct user" : "Remove from group"}
          description={
            confirm === "make_direct"
              ? `Convert ${member.display_name} to a direct user on this app.`
              : `Remove ${member.display_name} from this group.`
          }
          warning={
            confirm === "remove"
              ? "Group removal affects every resource the group grants access to, not just this app."
              : undefined
          }
          confirmLabel={confirm === "make_direct" ? "Make direct" : "Remove"}
          saving={busy}
          onClose={() => setConfirm(null)}
          onConfirm={async (approver) => {
            const decision = confirm;
            setConfirm(null);
            await decide(decision, approver);
          }}
        />
      ) : null}
    </li>
  );
}
