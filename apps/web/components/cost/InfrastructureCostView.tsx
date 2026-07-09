"use client";

import { useEffect, useMemo, useRef, useState, useTransition } from "react";
import type { ReactNode } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Building2,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  DollarSign,
  Folder,
  History,
  Layers3,
  Network,
  PiggyBank,
  PowerOff,
  RefreshCw,
  Search,
  Server,
  Sparkles,
  Tag,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  api,
  formatRelativeTime,
  type CostTenant,
  type InfrastructureCostOverview,
  type InfrastructureCostSyncStatus,
  type InfrastructureCostSubscription,
  type InfrastructureCostSubscriptionDetail,
  type OrgCostTrend,
  type SaaSPurchase,
  type SubscriptionBillingHistory,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import OrgLogAnalyticsView from "./OrgLogAnalyticsView";
import GpuInventoryView from "./GpuInventoryView";

const ENVIRONMENTS = ["Production", "Development", "QA/Test", "Staging", "Sandbox", "Pre-Production", "Other"];
const DONUT_COLORS = ["#7c3aed", "#06b6d4", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#0ea5e9", "#34d399", "#fbbf24", "#f87171"];
// Two billing-aligned periods (match Azure invoice boundaries) plus a custom
// window for ad-hoc analysis. Kept deliberately small to avoid overlap.
const COST_RANGE_OPTIONS = [
  { label: "Billing month to date", value: "billing_month_to_date" },
  { label: "Last full month", value: "last_full_month" },
  { label: "Custom range", value: "custom" },
];

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

function costLabel(value: number | null | undefined) {
  const numeric = Number(value || 0);
  if (numeric === 0) return "-";
  return money(numeric);
}

function shortEnv(value: string) {
  if (value === "Production") return "Prod";
  if (value === "Development") return "Dev";
  if (value === "Pre-Production") return "Pre-Prod";
  return value;
}

function envClasses(value: string) {
  if (value === "Production") return "border-purple-400/30 bg-purple-500/15 text-purple-100";
  if (value === "Development") return "border-sky-400/30 bg-sky-500/15 text-sky-100";
  if (value === "QA/Test") return "border-yellow-400/30 bg-yellow-500/15 text-yellow-100";
  if (value === "Staging") return "border-cyan-400/30 bg-cyan-500/15 text-cyan-100";
  if (value === "Pre-Production") return "border-orange-400/30 bg-orange-500/15 text-orange-100";
  return "border-slate-500/30 bg-white/5 text-slate-200";
}

function stateClasses(value: string) {
  return value === "Enabled"
    ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-100"
    : "border-amber-400/30 bg-amber-500/15 text-amber-100";
}

function dotClass(item: InfrastructureCostSubscription) {
  if (item.state === "Disabled" && item.cost_usd > 0) return "bg-red-400";
  if (item.state === "Disabled") return "bg-amber-400";
  if (item.is_waste_signal) return "bg-amber-400";
  return "bg-emerald-400";
}

function disabledDurationLabel(item: InfrastructureCostSubscription) {
  if (item.state !== "Disabled") return null;
  if (typeof item.disabled_days === "number") {
    if (item.disabled_days === 0) return "Observed disabled today";
    return `Observed disabled ${item.disabled_days}d`;
  }
  return item.disabled_since_at ? `Observed disabled ${formatRelativeTime(item.disabled_since_at)}` : "Disabled";
}

function percent(value: number, total: number) {
  if (!total) return 0;
  return Math.round((value / total) * 100);
}

function dateInputValue(offsetDays = 0) {
  const value = new Date();
  value.setDate(value.getDate() + offsetDays);
  return value.toISOString().slice(0, 10);
}

function validateCustomRange(fromDate: string, toDate: string) {
  if (!fromDate || !toDate) return "Choose both from and to dates.";
  const from = new Date(`${fromDate}T00:00:00Z`);
  const to = new Date(`${toDate}T00:00:00Z`);
  const today = new Date(`${dateInputValue()}T00:00:00Z`);
  if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime())) return "Use valid dates.";
  if (from > to) return "From date must be before or equal to to date.";
  if (to > today) return "To date cannot be in the future.";
  const days = Math.floor((to.getTime() - from.getTime()) / 86400000);
  if (days > 397) return "Cost range cannot exceed 13 months.";
  return null;
}

function moneySigned(value: number | null | undefined) {
  if (value == null) return "Not available";
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  return `${sign}${money(Math.abs(value))}`;
}

function percentSigned(value: number | null | undefined) {
  if (value == null) return "No baseline";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value}%`;
}

function isPartialSyncWarning(message?: string | null) {
  return Boolean(message && /429|too many requests|rate-limited|failed for \d+ subscription/i.test(message));
}

function GlassCard({ children, className, id }: { children: ReactNode; className?: string; id?: string }) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/10 bg-white/[0.04] shadow-[0_24px_80px_rgba(0,0,0,0.28)] backdrop-blur-xl",
        className,
      )}
      id={id}
    >
      {children}
    </div>
  );
}

function DarkSkeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-white/5", className)} />;
}

function Chip({ children, className, title }: { children: ReactNode; className?: string; title?: string }) {
  return (
    <span title={title} className={cn("inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold", className)}>
      {children}
    </span>
  );
}

function SummaryCard({
  icon: Icon,
  label,
  value,
  subtitle,
  tone = "text-slate-50",
  onClick,
  className,
  iconClassName,
}: {
  icon: typeof DollarSign;
  label: string;
  value: string;
  subtitle: string;
  tone?: string;
  onClick?: () => void;
  className?: string;
  iconClassName?: string;
}) {
  return (
    <button
      className={cn(
        "group min-h-[156px] rounded-2xl border border-white/10 bg-white/[0.04] p-5 text-left shadow-[0_18px_60px_rgba(0,0,0,0.24)] backdrop-blur-xl transition",
        onClick ? "cursor-pointer hover:-translate-y-0.5 hover:border-cyan-300/50 hover:bg-white/[0.07]" : "cursor-default",
        className,
      )}
      onClick={onClick}
      type="button"
    >
      <div className={cn("flex h-12 w-12 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.06] text-cyan-200 shadow-inner", iconClassName)}>
        <Icon className="h-5 w-5" />
      </div>
      <p className="mt-5 text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
      <p className={cn("mt-2 text-4xl font-bold tracking-tight", tone)}>{value}</p>
      <p className="mt-2 text-sm leading-6 text-slate-400">{subtitle}</p>
    </button>
  );
}

function SubscriptionCard({
  item,
  onSelect,
  onOpenTopology,
  color,
  tenantLabel,
}: {
  item: InfrastructureCostSubscription;
  onSelect: (item: InfrastructureCostSubscription) => void;
  onOpenTopology: (subscriptionId: string) => void;
  color?: string;
  tenantLabel?: string;
}) {
  const disabledLabel = disabledDurationLabel(item);
  const disabledSpend = item.state === "Disabled" && item.cost_usd > 0;
  return (
    <div
      className={cn(
        "group flex h-full cursor-pointer flex-col rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-left transition hover:-translate-y-0.5 hover:border-cyan-300/40 hover:bg-white/[0.06]",
        disabledSpend && "border-red-400/30 bg-red-500/10 hover:bg-red-500/15",
      )}
      onClick={() => onSelect(item)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect(item);
        }
      }}
      role="button"
      tabIndex={0}
      title={`Open ${item.name}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className={cn("h-2.5 w-2.5 shrink-0 rounded-full", dotClass(item))} style={color ? { boxShadow: `0 0 16px ${color}` } : undefined} />
          <span className="truncate font-semibold text-slate-100">{item.name}</span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {!item.is_tagged ? <Tag className="h-3.5 w-3.5 text-amber-300" aria-label="Needs tag review" /> : null}
          <button
            aria-label={`Open cost & waste report for ${item.name}`}
            className="flex shrink-0 items-center gap-1 rounded-lg border border-transparent bg-[#8bd80b] px-2 py-1 text-[11px] font-semibold text-[#11130c] shadow-sm transition hover:bg-[#a8f133]"
            onClick={(event) => {
              event.stopPropagation();
              onOpenTopology(item.subscription_id);
            }}
            title="Open cost & waste report — resources, waste & savings"
            type="button"
          >
            <Network className="h-3.5 w-3.5" />
            Report
          </button>
        </div>
      </div>

      <p className={cn("mt-3 text-2xl font-bold", item.cost_usd > 0 ? "text-white" : "text-slate-600")}>
        {item.cost_usd > 0 ? money(item.cost_usd) : "$0"}
      </p>
      <p className="text-[11px] uppercase tracking-[0.16em] text-slate-500">
        {item.cost_usd > 0 ? "Spend MTD" : "No spend this period"}
      </p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {tenantLabel ? (
          <Chip className="border-sky-400/30 bg-sky-500/15 text-sky-100">
            <Building2 className="mr-1 inline h-3 w-3" />
            {tenantLabel}
          </Chip>
        ) : null}
        <Chip className={envClasses(item.environment)}>{shortEnv(item.environment)}</Chip>
        {item.state !== "Enabled" ? <Chip className={stateClasses(item.state)}>{item.state}</Chip> : null}
        <Chip className={item.is_tagged ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-100" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}>
          {item.is_tagged ? "Tagged" : "Needs tag"}
        </Chip>
        {item.is_waste_signal ? (
          <Chip className="border-amber-400/30 bg-amber-500/15 text-amber-100">
            <AlertTriangle className="mr-1 inline h-3 w-3" />
            Waste
          </Chip>
        ) : null}
        {item.potential_savings ? (
          <Chip className="border-[#8bd80b]/30 bg-[#8bd80b]/15 text-[#d9ff9a]">
            <PiggyBank className="mr-1 inline h-3 w-3" />
            Save {money(item.potential_savings)}/mo
          </Chip>
        ) : null}
        {disabledLabel ? (
          <Chip className={disabledSpend ? "border-red-400/30 bg-red-500/15 text-red-100" : "border-amber-400/30 bg-amber-500/15 text-amber-100"}>
            {disabledLabel}
          </Chip>
        ) : null}
      </div>

      {item.owner_email || item.enrollment_account_name ? (
        <p
          className="mt-auto truncate pt-3 text-xs text-slate-500"
          title={item.owner_email || item.enrollment_account_name || ""}
        >
          {item.owner_email ? `Owner: ${item.owner_email}` : `Account owner: ${item.enrollment_account_name}`}
        </p>
      ) : null}
    </div>
  );
}

function LoadingBlock({ label }: { label: string }) {
  return (
    <GlassCard className="p-6 text-sm text-slate-300">
      <RefreshCw className="mr-2 inline h-4 w-4 animate-spin text-cyan-300" />
      {label}
    </GlassCard>
  );
}

// Full-screen, instant feedback for any click that triggers a perceptible wait
// (route navigation, heavy view switch). Rendered the moment the action starts
// and removed when the work completes, so the UI never feels unresponsive.
function PendingOverlay({ label }: { label: string }) {
  return (
    <div
      aria-busy="true"
      aria-live="polite"
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/55 backdrop-blur-sm"
      role="status"
    >
      <div className="flex max-w-md flex-col items-center gap-3 rounded-3xl border border-white/10 bg-[#11111a] p-8 text-center shadow-2xl">
        <RefreshCw className="h-9 w-9 animate-spin text-[#8bd80b]" />
        <p className="text-base font-semibold text-white">{label}</p>
        <p className="text-sm leading-6 text-slate-400">One moment while we load the latest data…</p>
      </div>
    </div>
  );
}

function SyncBanner({
  overview,
  syncStatus,
  refreshing,
}: {
  overview: InfrastructureCostOverview;
  syncStatus: InfrastructureCostSyncStatus | null;
  refreshing: boolean;
}) {
  const running = refreshing || overview.syncing || syncStatus?.status === "running";
  const partial = isPartialSyncWarning(syncStatus?.error_message);

  if (!running && !partial) return null;

  return (
    <div className="relative mb-4 grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto]">
      {running ? (
        <div className="rounded-2xl border border-cyan-400/20 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-100">
          <RefreshCw className="mr-2 inline h-4 w-4 animate-spin" />
          Refreshing Azure cost data... showing last synced values.
          <span className="ml-2 text-cyan-100/70">
            {syncStatus?.subscriptions_fetched ? `${syncStatus.subscriptions_fetched} subscriptions discovered.` : "Azure Cost Management may take a few minutes."}
          </span>
        </div>
      ) : null}
      {partial ? (
        <div className="rounded-2xl border border-amber-400/20 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
          <AlertTriangle className="mr-2 inline h-4 w-4" />
          Partial sync: some subscriptions were rate-limited by Azure. Previous known costs were preserved.
        </div>
      ) : null}
    </div>
  );
}

function EmptyGlass({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "success" | "warning" }) {
  const toneClass =
    tone === "success"
      ? "border-emerald-400/20 bg-emerald-500/10 text-emerald-100"
      : tone === "warning"
        ? "border-amber-400/20 bg-amber-500/10 text-amber-100"
        : "border-white/10 bg-white/[0.04] text-slate-300";

  return <div className={cn("rounded-2xl border p-8 text-center text-sm", toneClass)}>{children}</div>;
}

function DonutOverview({
  overview,
  openSubscription,
  setActiveTab,
  setGroupFilter,
  setUntaggedOnly,
  tenantLabels,
}: {
  overview: InfrastructureCostOverview;
  openSubscription: (item: InfrastructureCostSubscription) => void;
  setActiveTab: (value: string) => void;
  setGroupFilter: (value: string) => void;
  setUntaggedOnly: (value: boolean) => void;
  tenantLabels?: Record<string, string>;
}) {
  const byTenant = useMemo(() => {
    if (!tenantLabels || Object.keys(tenantLabels).length < 2) return [];
    const totals = new Map<string, { cost: number; count: number }>();
    for (const sub of overview.subscriptions) {
      const key = sub.tenant_key ?? "";
      const cur = totals.get(key) ?? { cost: 0, count: 0 };
      cur.cost += sub.cost_usd;
      cur.count += 1;
      totals.set(key, cur);
    }
    return [...totals.entries()]
      .map(([key, value]) => ({ key, label: tenantLabels[key] ?? key, ...value }))
      .sort((a, b) => b.cost - a.cost);
  }, [overview.subscriptions, tenantLabels]);
  const groups = useMemo(
    () =>
      [...overview.by_product_group]
        .sort((a, b) => b.total_cost - a.total_cost)
        .map((group, index) => ({ ...group, color: DONUT_COLORS[index % DONUT_COLORS.length], share: percent(group.total_cost, overview.total_cost_usd) })),
    [overview.by_product_group, overview.total_cost_usd],
  );
  const topSubscriptions = useMemo(() => [...overview.subscriptions].sort((a, b) => b.cost_usd - a.cost_usd).slice(0, 5), [overview.subscriptions]);
  const rangeLabel = overview.range_label || "Billing month to date";

  const openGroup = (groupName: string) => {
    setGroupFilter(groupName);
    setActiveTab("subscriptions");
  };

  return (
    <div className="space-y-5">
      {byTenant.length > 1 ? (
        <GlassCard className="p-5">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Spend by tenant</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {byTenant.map((t) => (
              <div className="rounded-2xl border border-sky-400/20 bg-sky-500/[0.06] p-4" key={t.key}>
                <div className="flex items-center gap-2 text-sky-100">
                  <Building2 className="h-4 w-4" />
                  <span className="font-semibold">{t.label}</span>
                </div>
                <p className="mt-2 text-2xl font-bold text-white">{money(t.cost)}</p>
                <p className="text-xs text-slate-400">
                  {t.count} subscription{t.count === 1 ? "" : "s"} · {percent(t.cost, overview.total_cost_usd)}% of total
                </p>
              </div>
            ))}
          </div>
        </GlassCard>
      ) : null}
      <GlassCard className="p-5 lg:p-6">
        {groups.length ? (
          <>
            <div className="grid gap-6 xl:grid-cols-[minmax(0,440px)_minmax(0,1fr)] xl:items-center">
              <div className="relative mx-auto h-[340px] w-full max-w-[440px]">
                <ResponsiveContainer height="100%" width="100%">
                  <PieChart>
                    <Pie
                      animationDuration={700}
                      data={groups}
                      dataKey="total_cost"
                      innerRadius={98}
                      nameKey="group"
                      onClick={(entry) => {
                        const name = (entry as unknown as { group?: string })?.group;
                        if (name) openGroup(name);
                      }}
                      outerRadius={152}
                      paddingAngle={2}
                      style={{ cursor: "pointer", outline: "none" }}
                    >
                      {groups.map((entry) => (
                        <Cell fill={entry.color} key={entry.group} stroke="#0a0a0f" strokeWidth={2} style={{ cursor: "pointer", outline: "none" }} />
                      ))}
                    </Pie>
                    <Tooltip
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const item = payload[0].payload as (typeof groups)[number];
                        return (
                          <div className="rounded-xl border border-white/10 bg-[#11111a] px-3 py-2 text-sm text-slate-100 shadow-2xl">
                            <p className="font-semibold">{item.group}</p>
                            <p className="text-slate-300">{money(item.total_cost)} - {item.share}% of total</p>
                          </div>
                        );
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                  <p className="text-4xl font-bold tracking-tight text-white">{money(overview.total_cost_usd)}</p>
                  <p className="mt-1 text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">{rangeLabel}</p>
                </div>
              </div>

              <div className="grid gap-3">
                <button
                  className="group rounded-2xl border border-[#8bd80b]/30 bg-[#8bd80b]/[0.08] p-5 text-left shadow-[0_18px_60px_rgba(0,0,0,0.24)] backdrop-blur-xl transition hover:-translate-y-0.5 hover:border-[#8bd80b]/55 hover:bg-[#8bd80b]/[0.12]"
                  onClick={() => setActiveTab("waste")}
                  type="button"
                >
                  <div className="flex items-center justify-between gap-4">
                    <div className="flex items-center gap-3">
                      <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-[#8bd80b]/30 bg-[#8bd80b]/15 text-[#8bd80b] shadow-inner">
                        <PiggyBank className="h-5 w-5" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#8bd80b]/90">Potential Savings</p>
                        <p className="mt-1 text-sm text-slate-400">
                          {overview.analyzed_subscription_count
                            ? `from ${overview.analyzed_subscription_count} analyzed sub${overview.analyzed_subscription_count === 1 ? "" : "s"} - click to review`
                            : "Run a topology sync to analyze"}
                        </p>
                      </div>
                    </div>
                    <p className="whitespace-nowrap text-4xl font-bold tracking-tight text-[#8bd80b]">{money(overview.potential_savings_usd || 0)}</p>
                  </div>
                </button>

                <div className="grid gap-3 sm:grid-cols-3">
                  <SummaryCard
                    icon={Server}
                    label="Active Subscriptions"
                    value={String(overview.enabled_count)}
                    subtitle={`${overview.disabled_count} disabled`}
                    tone="text-cyan-200"
                  />
                  <SummaryCard
                    icon={AlertTriangle}
                    label="Waste Signals"
                    value={String(overview.waste_signals.length)}
                    subtitle="Click to review candidates"
                    tone="text-amber-300"
                    onClick={() => setActiveTab("waste")}
                  />
                  <SummaryCard
                    icon={Tag}
                    label="Untagged"
                    value={String(overview.untagged_count)}
                    subtitle="Auto-classified, needs review"
                    tone="text-purple-200"
                    onClick={() => {
                      setUntaggedOnly(true);
                      setActiveTab("subscriptions");
                    }}
                  />
                </div>
              </div>
            </div>

            <div className="mt-6 flex w-full flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-4">
              <p className="text-sm text-slate-500">{overview.subscriptions.length} subscriptions across {overview.by_product_group.length} product groups</p>
              <button
                className="text-sm font-semibold text-cyan-200 transition hover:text-cyan-100"
                onClick={() => setActiveTab("subscriptions")}
                type="button"
              >
                View full breakdown &rarr;
              </button>
            </div>
          </>
        ) : (
          <EmptyGlass>No product group spend has been synced yet.</EmptyGlass>
        )}
      </GlassCard>

      <GlassCard className="p-5 lg:p-6">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-lg font-semibold text-white">Highest Spend This Month</h3>
            <p className="text-sm text-slate-500">Top subscriptions for {rangeLabel.toLowerCase()}</p>
          </div>
        </div>
        <div className="flex gap-4 overflow-x-auto pb-2">
          {topSubscriptions.map((item, index) => (
            <button
              className="min-w-[250px] rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-left transition hover:-translate-y-0.5 hover:border-cyan-300/40 hover:bg-white/[0.07]"
              key={item.subscription_id}
              onClick={() => openSubscription(item)}
              type="button"
            >
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-200">#{index + 1}</p>
              <p className="mt-3 line-clamp-2 min-h-[48px] font-semibold text-white">{item.name}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Chip className="border-purple-400/30 bg-purple-500/15 text-purple-100">{item.product_group}</Chip>
                <Chip className={envClasses(item.environment)}>{shortEnv(item.environment)}</Chip>
              </div>
              <p className="mt-5 text-3xl font-bold text-white">{costLabel(item.cost_usd)}</p>
              <p className="mt-2 text-xs text-slate-500">{item.cost_usd === 0 ? "No spend recorded this period" : rangeLabel}</p>
            </button>
          ))}
        </div>
      </GlassCard>
    </div>
  );
}

function SubscriptionTree({
  overview,
  expandedGroups,
  setExpandedGroups,
  openSubscription,
  openTopology,
  groupFilter,
  environmentFilter,
  stateFilter,
  groupBy,
  setGroupBy,
  costSort,
  setCostSort,
  setGroupFilter,
  setEnvironmentFilter,
  setStateFilter,
  search,
  setSearch,
  untaggedOnly,
  clearUntagged,
  tenantLabels,
}: {
  overview: InfrastructureCostOverview;
  expandedGroups: Set<string>;
  tenantLabels?: Record<string, string>;
  setExpandedGroups: (groups: Set<string>) => void;
  openSubscription: (item: InfrastructureCostSubscription) => void;
  openTopology: (subscriptionId: string) => void;
  groupFilter: string;
  environmentFilter: string;
  stateFilter: string;
  groupBy: "product_group" | "environment" | "none";
  setGroupBy: (value: "product_group" | "environment" | "none") => void;
  costSort: "desc" | "asc";
  setCostSort: (value: "desc" | "asc") => void;
  setGroupFilter: (value: string) => void;
  setEnvironmentFilter: (value: string) => void;
  setStateFilter: (value: string) => void;
  search: string;
  setSearch: (value: string) => void;
  untaggedOnly: boolean;
  clearUntagged: () => void;
}) {
  const costDir = costSort === "asc" ? 1 : -1;
  const filteredSubs = useMemo(() => {
    const query = search.trim().toLowerCase();
    return overview.subscriptions
      .filter((item) => groupFilter === "all" || item.product_group === groupFilter)
      .filter((item) => environmentFilter === "all" || item.environment === environmentFilter)
      .filter((item) => stateFilter === "all" || item.state === stateFilter)
      .filter((item) => !untaggedOnly || !item.is_tagged)
      .filter((item) => !query || `${item.name} ${item.subscription_id} ${item.product_group} ${item.environment}`.toLowerCase().includes(query));
  }, [overview.subscriptions, groupFilter, environmentFilter, stateFilter, untaggedOnly, search]);

  const groups = useMemo(() => {
    if (groupBy === "none") return null;
    const keyOf = (item: InfrastructureCostSubscription) =>
      (groupBy === "environment" ? item.environment : item.product_group) || "Unclassified";
    const order =
      groupBy === "environment"
        ? overview.by_environment.map((env) => env.env)
        : [...overview.by_product_group].sort((a, b) => b.total_cost - a.total_cost).map((group) => group.group);

    const buckets = new Map<string, InfrastructureCostSubscription[]>();
    for (const item of filteredSubs) {
      const key = keyOf(item);
      const bucket = buckets.get(key);
      if (bucket) bucket.push(item);
      else buckets.set(key, [item]);
    }
    const orderedKeys = [...order, ...[...buckets.keys()].filter((key) => !order.includes(key))];
    const result: Array<{ group: string; color: string; total_cost: number; subscriptions: InfrastructureCostSubscription[] }> = [];
    let index = 0;
    for (const key of orderedKeys) {
      const subs = buckets.get(key);
      if (!subs || !subs.length) continue;
      subs.sort((a, b) => (a.cost_usd - b.cost_usd) * costDir);
      result.push({
        group: key,
        color: DONUT_COLORS[index % DONUT_COLORS.length],
        total_cost: subs.reduce((sum, item) => sum + item.cost_usd, 0),
        subscriptions: subs,
      });
      index += 1;
    }
    return result;
  }, [groupBy, costDir, filteredSubs, overview.by_environment, overview.by_product_group]);

  return (
    <div className="space-y-5">
      <GlassCard className="p-5 lg:p-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold text-white">Subscriptions</h3>
            <p className="mt-1 text-sm text-slate-500">Browse real Azure subscriptions, pivot the rollup, filter, and open details.</p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Group by</span>
            <div className="flex rounded-lg border border-white/10 bg-white/[0.03] p-1">
              {([
                ["product_group", "Product group"],
                ["environment", "Environment"],
                ["none", "None"],
              ] as const).map(([value, label]) => (
                <button
                  className={cn(
                    "rounded-md px-3 py-1.5 text-sm font-medium transition",
                    groupBy === value ? "bg-purple-600 text-white" : "text-slate-400 hover:text-slate-200",
                  )}
                  key={value}
                  onClick={() => setGroupBy(value)}
                  type="button"
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="mb-5 grid gap-3 xl:grid-cols-[minmax(0,1fr)_180px_170px_150px_190px]">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <Input
              className="border-white/10 bg-white/[0.04] pl-9 text-slate-100 placeholder:text-slate-600 focus-visible:ring-purple-500"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search subscriptions..."
              value={search}
            />
          </div>
          <Select
            className="border-white/10 bg-[#11111a] text-slate-100"
            onChange={(event) => setGroupFilter(event.target.value)}
            options={[{ label: "All Groups", value: "all" }, ...overview.by_product_group.map((group) => ({ label: group.group, value: group.group }))]}
            value={groupFilter}
          />
          <Select
            className="border-white/10 bg-[#11111a] text-slate-100"
            onChange={(event) => setEnvironmentFilter(event.target.value)}
            options={[{ label: "All Environments", value: "all" }, ...ENVIRONMENTS.map((env) => ({ label: env, value: env }))]}
            value={environmentFilter}
          />
          <Select
            className="border-white/10 bg-[#11111a] text-slate-100"
            onChange={(event) => setStateFilter(event.target.value)}
            options={[{ label: "All States", value: "all" }, { label: "Enabled", value: "Enabled" }, { label: "Disabled", value: "Disabled" }]}
            value={stateFilter}
          />
          <Select
            className="border-white/10 bg-[#11111a] text-slate-100"
            onChange={(event) => setCostSort(event.target.value === "asc" ? "asc" : "desc")}
            options={[{ label: "Spend: High → Low", value: "desc" }, { label: "Spend: Low → High", value: "asc" }]}
            value={costSort}
          />
        </div>

        {untaggedOnly ? (
          <div className="mb-4 flex items-center justify-between rounded-xl border border-amber-400/20 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
            <span>Showing untagged subscriptions only.</span>
            <button className="font-semibold text-amber-50 hover:underline" onClick={clearUntagged} type="button">
              Clear
            </button>
          </div>
        ) : null}

        {groupBy === "none" ? (
          filteredSubs.length ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {[...filteredSubs]
                .sort((a, b) => (a.cost_usd - b.cost_usd) * costDir)
                .map((item) => (
                  <SubscriptionCard item={item} key={item.subscription_id} onOpenTopology={openTopology} onSelect={openSubscription} tenantLabel={tenantLabels?.[item.tenant_key ?? ""]} />
                ))}
            </div>
          ) : (
            <EmptyGlass>No subscriptions match the current filters.</EmptyGlass>
          )
        ) : (
          <div className="space-y-1">
            {groups && groups.length ? groups.map((group) => {
              const expanded = expandedGroups.has(group.group);
              const wasteCount = group.subscriptions.filter((sub) => sub.is_waste_signal).length;
              const groupSavings = group.subscriptions.reduce((sum, sub) => sum + (sub.potential_savings || 0), 0);
              return (
                <section className="rounded-2xl border border-white/10 bg-white/[0.03]" key={group.group}>
                  <button
                    className="grid w-full gap-3 px-4 py-4 text-left transition hover:bg-white/[0.05] md:grid-cols-[minmax(0,1fr)_130px_90px] md:items-center"
                    onClick={() => {
                      const next = new Set(expandedGroups);
                      if (expanded) next.delete(group.group);
                      else next.add(group.group);
                      setExpandedGroups(next);
                    }}
                    type="button"
                  >
                    <span className="flex min-w-0 flex-wrap items-center gap-2">
                      {expanded ? <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" /> : <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />}
                      <span className="h-3 w-3 shrink-0 rounded-sm" style={{ backgroundColor: group.color }} />
                      <span className="truncate font-semibold text-slate-100">{group.group}</span>
                      {wasteCount > 0 ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-amber-400/30 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-100">
                          <AlertTriangle className="h-3 w-3" />
                          {wasteCount} waste
                        </span>
                      ) : null}
                      {groupSavings > 0 ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-[#8bd80b]/30 bg-[#8bd80b]/15 px-2 py-0.5 text-[11px] font-semibold text-[#d9ff9a]">
                          <PiggyBank className="h-3 w-3" />
                          Save {money(groupSavings)}/mo
                        </span>
                      ) : null}
                    </span>
                    <span className="font-semibold text-slate-50 md:text-right">{money(group.total_cost)}</span>
                    <span className="text-sm text-slate-500 md:text-right">{group.subscriptions.length} subs</span>
                  </button>
                  {expanded ? (
                    <div className="grid gap-3 px-3 pb-3 sm:grid-cols-2 xl:grid-cols-3">
                      {group.subscriptions.map((item) => (
                        <SubscriptionCard color={group.color} item={item} key={item.subscription_id} onOpenTopology={openTopology} onSelect={openSubscription} tenantLabel={tenantLabels?.[item.tenant_key ?? ""]} />
                      ))}
                    </div>
                  ) : null}
                </section>
              );
            }) : <EmptyGlass>No subscriptions match the current filters.</EmptyGlass>}
          </div>
        )}
      </GlassCard>
    </div>
  );
}

function WasteSignals({
  overview,
  openSubscription,
  openTopology,
  markWaste,
  markedWaste,
  syncing = false,
}: {
  overview: InfrastructureCostOverview;
  openSubscription: (item: InfrastructureCostSubscription) => void;
  openTopology: (subscriptionId: string) => void;
  markWaste: (item: InfrastructureCostSubscription, note: "intentional" | "flagged") => void;
  markedWaste: Record<string, string>;
  syncing?: boolean;
}) {
  if (!overview.waste_signals.length) {
    return (
      <EmptyGlass tone="success">
        <CheckCircle2 className="mx-auto mb-3 h-8 w-8 text-emerald-300" />
        <p className="text-lg font-semibold text-emerald-50">No waste signals detected this month</p>
        <p className="mt-2 text-emerald-100/70">Azure spend is not currently flagging disabled or sandbox subscriptions with notable cost.</p>
      </EmptyGlass>
    );
  }

  return (
    <div className="space-y-5">
      <EmptyGlass tone="warning">
        <AlertTriangle className="mx-auto mb-3 h-8 w-8 text-amber-300" />
        <p className="text-lg font-semibold text-amber-50">{overview.waste_signals.length} waste signals detected - review these subscriptions</p>
      </EmptyGlass>
      <div className="grid gap-4 xl:grid-cols-2">
        {overview.waste_signals.map((item) => {
          const marked = markedWaste[item.subscription_id];
          const disabledLabel = disabledDurationLabel(item);
          return (
            <GlassCard
              className={cn(
                "p-5 transition",
                marked ? "border-emerald-400/20 bg-emerald-500/10" : "border-amber-400/25 bg-amber-500/10",
              )}
              key={item.subscription_id}
            >
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <button className="line-clamp-2 text-left font-semibold text-white hover:underline" onClick={() => openSubscription(item)} type="button">
                    {item.name}
                  </button>
                  <div className="mt-3 flex flex-wrap gap-2">
                      <Chip className={stateClasses(item.state)}>{item.state}</Chip>
                      {disabledLabel ? <Chip className="border-red-400/30 bg-red-500/15 text-red-100">{disabledLabel}</Chip> : null}
                      <Chip className={envClasses(item.environment)}>{shortEnv(item.environment)}</Chip>
                      <Chip className="border-purple-400/30 bg-purple-500/15 text-purple-100">{item.product_group}</Chip>
                      {item.potential_savings ? (
                        <Chip className="border-[#8bd80b]/30 bg-[#8bd80b]/15 text-[#d9ff9a]">
                          <PiggyBank className="mr-1 inline h-3 w-3" />
                          Save {money(item.potential_savings)}/mo
                        </Chip>
                      ) : null}
                  </div>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-2">
                  <button
                    aria-label={`Open cost & waste report for ${item.name}`}
                    className="rounded-lg border border-white/10 bg-white/[0.04] p-1.5 text-slate-300 transition hover:border-[#8bd80b]/40 hover:bg-[#8bd80b]/10 hover:text-[#bdf65a]"
                    onClick={() => openTopology(item.subscription_id)}
                    title="Open cost & waste report — resources, waste & savings"
                    type="button"
                  >
                    <Network className="h-3.5 w-3.5" />
                  </button>
                  <p className="text-2xl font-bold text-white">{costLabel(item.cost_usd)}</p>
                </div>
              </div>
              <p className="mt-4 text-sm italic leading-6 text-amber-100">{item.waste_reason || "Review this subscription for cleanup or ownership confirmation."}</p>
              {marked ? (
                <div className="mt-4 rounded-xl border border-emerald-400/20 bg-emerald-500/10 px-3 py-2 text-sm font-semibold text-emerald-100">
                  Marked as {marked}
                </div>
              ) : (
                <div className="mt-5 flex flex-wrap gap-3">
                  <Button className="bg-emerald-500 text-slate-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50" disabled={syncing} onClick={() => markWaste(item, "intentional")} size="sm" title={syncing ? "Wait for the sync to finish" : undefined}>
                    Mark as Intentional
                  </Button>
                  <Button className="border-amber-400/30 bg-transparent text-amber-100 hover:bg-amber-500/10 disabled:cursor-not-allowed disabled:opacity-50" disabled={syncing} onClick={() => markWaste(item, "flagged")} size="sm" title={syncing ? "Wait for the sync to finish" : undefined} variant="outline">
                    Flag for Review
                  </Button>
                </div>
              )}
            </GlassCard>
          );
        })}
      </div>
    </div>
  );
}

function TrendChart({ detail }: { detail: InfrastructureCostSubscriptionDetail }) {
  if (detail.trend.length < 2) {
    return (
      <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-6 text-center">
        <Layers3 className="mx-auto mb-3 h-8 w-8 text-purple-200" />
        <p className="font-semibold text-white">Trend data will appear here as monthly snapshots accumulate</p>
        <p className="mt-2 text-sm text-slate-500">Trend builds over time as the sync stores monthly history.</p>
      </div>
    );
  }

  const maxTrend = Math.max(...detail.trend.map((item) => item.cost_usd), 1);
  return (
    <div className="flex h-44 items-end gap-3 rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      {detail.trend.map((item, index) => {
        const height = Math.max((item.cost_usd / maxTrend) * 100, 7);
        const label = new Date(`${item.billing_period}T00:00:00`).toLocaleString("en", { month: "short" });
        return (
          <div className="flex h-full flex-1 flex-col justify-end text-center" key={item.billing_period}>
            <span className="mb-2 text-xs font-semibold text-slate-400">{costLabel(item.cost_usd)}</span>
            <div className={cn("mx-auto w-full rounded-t-lg", index === detail.trend.length - 1 ? "bg-purple-500" : "bg-white/15")} style={{ height: `${height}%` }} />
            <span className="mt-2 text-xs text-slate-500">{label}</span>
          </div>
        );
      })}
    </div>
  );
}

function TrendInsightCards({ detail }: { detail: InfrastructureCostSubscriptionDetail }) {
  const insight = detail.trend_insights;
  if (!insight) return null;
  const riskTone =
    insight.projected_delta && insight.projected_delta > 0
      ? "border-amber-400/20 bg-amber-500/10 text-amber-100"
      : "border-emerald-400/20 bg-emerald-500/10 text-emerald-100";

  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Change vs last period</p>
        <p className="mt-3 text-xl font-bold text-white">{moneySigned(insight.change_amount)}</p>
        <p className="mt-1 text-xs text-slate-500">{percentSigned(insight.change_percent)}</p>
      </div>
      <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Projected month-end</p>
        <p className="mt-3 text-xl font-bold text-white">{costLabel(insight.projected_month_end)}</p>
        <p className="mt-1 text-xs text-slate-500">{insight.projection_method.replaceAll("_", " ")}</p>
      </div>
      <div className={cn("rounded-2xl border p-4", riskTone)}>
        <p className="text-xs font-semibold uppercase tracking-[0.16em] opacity-70">Run-rate risk</p>
        <p className="mt-3 text-xl font-bold">{insight.confidence === "low" ? "Limited" : insight.projected_delta && insight.projected_delta > 0 ? "Increasing" : "Stable"}</p>
        <p className="mt-1 text-xs opacity-80">{insight.projected_delta != null ? `${moneySigned(insight.projected_delta)} projected delta` : "More history needed"}</p>
      </div>
    </div>
  );
}

function orgTrendMonthLabel(value: string) {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en", { month: "short", year: "2-digit" });
}

function OrgTrendCard() {
  const [data, setData] = useState<OrgCostTrend | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [backfilling, setBackfilling] = useState(false);
  const [checkingAnomaly, setCheckingAnomaly] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      setData(await api.getOrgCostTrend(6));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load spend trend.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  // Pulls up to ~13 months of historical monthly spend from Azure into our DB so
  // the trend + projection populate immediately instead of waiting for months of
  // snapshots to accumulate. Runs in the background; we re-poll shortly after.
  const handleBackfill = async () => {
    setBackfilling(true);
    setNotice(null);
    try {
      const res = await api.backfillCostHistory(13);
      setNotice(res.detail || "Backfill started. The trend will populate in a few minutes.");
      setTimeout(() => void load(true), 8000);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Unable to start history backfill.");
    } finally {
      setBackfilling(false);
    }
  };

  // Runs org spend-anomaly detection now (bypassing the once-per-month dedup) so
  // the Teams alert path can be validated on demand, mirroring the review "test".
  const handleAnomalyCheck = async () => {
    setCheckingAnomaly(true);
    setNotice(null);
    try {
      const res = await api.runCostAnomalyCheck();
      if (res.detected) {
        const pct = res.change_percent != null ? ` (+${Math.round(res.change_percent)}%)` : "";
        setNotice(
          `Spend anomaly detected${pct}. Teams alert ${res.teams_sent ? "sent" : "not sent (check Teams config)"}. Logged to the audit trail.`,
        );
      } else {
        setNotice(res.detail || "No spend anomaly above the configured thresholds.");
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Unable to run anomaly check.");
    } finally {
      setCheckingAnomaly(false);
    }
  };

  useEffect(() => {
    void load(false);
  }, []);

  const insight = data?.insights;
  const points = data?.trend ?? [];
  const currentPeriod = points.length ? points[points.length - 1].billing_period : null;
  const chartData = points.map((item) => ({
    label: orgTrendMonthLabel(item.billing_period),
    cost: item.cost_usd,
    current: item.billing_period === currentPeriod,
  }));
  const rising = (insight?.change_amount ?? 0) > 0;

  return (
    <GlassCard className="mt-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-white">Organization spend trend</h3>
          <p className="mt-1 text-sm text-slate-500">
            Total Azure spend across all subscriptions by billing month, with a month-end projection.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            className="flex items-center gap-1.5 rounded-lg border border-amber-400/25 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-100 hover:bg-amber-500/20 disabled:opacity-50"
            disabled={checkingAnomaly || loading}
            onClick={() => void handleAnomalyCheck()}
            title="Run spend-anomaly detection now. Posts a Teams alert + audit entry if this month's spend jumped beyond the configured thresholds."
            type="button"
          >
            <AlertTriangle className={cn("h-3.5 w-3.5", checkingAnomaly && "animate-pulse")} />
            {checkingAnomaly ? "Checking…" : "Check for anomalies"}
          </button>
          <button
            className="flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/[0.04] px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:bg-white/[0.08] disabled:opacity-50"
            disabled={backfilling || loading}
            onClick={() => void handleBackfill()}
            title="Pull up to 13 months of historical monthly spend from Azure so the trend and projection populate immediately."
            type="button"
          >
            <History className={cn("h-3.5 w-3.5", backfilling && "animate-spin")} />
            {backfilling ? "Backfilling…" : "Backfill history"}
          </button>
          <button
            className="flex items-center gap-1.5 rounded-lg border border-transparent bg-[#8bd80b] px-2.5 py-1 text-[11px] font-semibold text-[#11130c] hover:bg-[#a8f133] disabled:opacity-50"
            disabled={refreshing || loading}
            onClick={() => void load(true)}
            type="button"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} />
            Refresh
          </button>
        </div>
      </div>

      {notice ? (
        <div className="mt-3 rounded-xl border border-[#8bd80b]/25 bg-[#8bd80b]/10 px-3 py-2 text-xs text-[#d9ff9a]">
          {notice}
        </div>
      ) : null}

      {loading ? (
        <div className="mt-4 flex h-56 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.02]">
          <RefreshCw className="h-5 w-5 animate-spin text-slate-500" />
        </div>
      ) : error ? (
        <div className="mt-4 rounded-2xl border border-amber-400/20 bg-amber-500/10 p-4 text-sm text-amber-100">{error}</div>
      ) : chartData.length < 2 ? (
        <div className="mt-4 rounded-2xl border border-white/10 bg-white/[0.03] p-6 text-center">
          <Layers3 className="mx-auto mb-3 h-8 w-8 text-purple-200" />
          <p className="font-semibold text-white">Trend builds as monthly snapshots accumulate</p>
          <p className="mt-2 text-sm text-slate-500">
            Each sync stores a monthly total per subscription. Once two or more billing months are captured, the
            organization trend and projection appear here.
          </p>
          <button
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-[#8bd80b] px-3 py-1.5 text-xs font-semibold text-[#11130c] hover:bg-[#a8f133] disabled:opacity-50"
            disabled={backfilling}
            onClick={() => void handleBackfill()}
            type="button"
          >
            <History className={cn("h-3.5 w-3.5", backfilling && "animate-spin")} />
            {backfilling ? "Backfilling…" : "Backfill up to 13 months now"}
          </button>
          <p className="mt-2 text-xs text-slate-600">
            Pulls historical monthly spend from Azure (up to its ~13-month retention) so the trend populates
            immediately instead of waiting.
          </p>
        </div>
      ) : (
        <>
          {insight ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Change vs last month</p>
                <p className={cn("mt-3 flex items-center gap-1.5 text-xl font-bold", rising ? "text-amber-200" : "text-emerald-200")}>
                  {insight.change_amount != null ? (rising ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />) : null}
                  {moneySigned(insight.change_amount)}
                </p>
                <p className="mt-1 text-xs text-slate-500">{percentSigned(insight.change_percent)}</p>
              </div>
              <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Projected month-end</p>
                <p className="mt-3 text-xl font-bold text-white">{costLabel(insight.projected_month_end)}</p>
                <p className="mt-1 text-xs text-slate-500">{insight.projection_method.replaceAll("_", " ")}</p>
              </div>
              <div
                className={cn(
                  "rounded-2xl border p-4",
                  insight.projected_delta && insight.projected_delta > 0
                    ? "border-amber-400/20 bg-amber-500/10 text-amber-100"
                    : "border-emerald-400/20 bg-emerald-500/10 text-emerald-100",
                )}
              >
                <p className="text-xs font-semibold uppercase tracking-[0.16em] opacity-70">Run-rate risk</p>
                <p className="mt-3 text-xl font-bold">
                  {insight.confidence === "low" ? "Limited" : insight.projected_delta && insight.projected_delta > 0 ? "Increasing" : "Stable"}
                </p>
                <p className="mt-1 text-xs opacity-80">
                  {insight.projected_delta != null ? `${moneySigned(insight.projected_delta)} vs last month` : "More history needed"}
                </p>
              </div>
            </div>
          ) : null}

          <div className="mt-4 h-56 w-full">
            <ResponsiveContainer height="100%" width="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
                <XAxis axisLine={false} dataKey="label" stroke="#64748b" tickLine={false} tick={{ fontSize: 12 }} />
                <YAxis
                  axisLine={false}
                  stroke="#64748b"
                  tickFormatter={(value: number) => money(value)}
                  tickLine={false}
                  tick={{ fontSize: 11 }}
                  width={64}
                />
                <Tooltip
                  contentStyle={{ background: "#11111a", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12, color: "#e2e8f0" }}
                  cursor={{ fill: "rgba(255,255,255,0.04)" }}
                  formatter={(value) => [money(Number(value)), "Spend"]}
                />
                <Bar dataKey="cost" radius={[6, 6, 0, 0]}>
                  {chartData.map((point) => (
                    <Cell fill={point.current ? "#8b5cf6" : "rgba(255,255,255,0.18)"} key={point.label} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            The highlighted bar is the current billing month-to-date and is still accruing; the projection above
            estimates where it lands at month-end.
          </p>
        </>
      )}
    </GlassCard>
  );
}

function TopCostDriver({ detail }: { detail: InfrastructureCostSubscriptionDetail }) {
  const total = detail.service_breakdown.reduce((sum, item) => sum + item.cost_usd, 0);
  const top = [...detail.service_breakdown].sort((a, b) => b.cost_usd - a.cost_usd)[0];
  if (!top || !total) return <EmptyGlass>Top cost driver will appear when service breakdown is available.</EmptyGlass>;
  const share = percent(top.cost_usd, total);
  const longTail = Math.max(detail.service_breakdown.length - 1, 0);
  const concentrated = share >= 60;
  return (
    <div className={cn("rounded-2xl border p-4 text-sm", concentrated ? "border-amber-400/20 bg-amber-500/10 text-amber-100" : "border-cyan-400/20 bg-cyan-500/10 text-cyan-100")}>
      <p className="font-semibold">{top.service_name} is the top cost driver</p>
      <p className="mt-2 opacity-80">
        {money(top.cost_usd)} ({share}% of visible service breakdown). {longTail ? `${longTail} other service${longTail === 1 ? "" : "s"} make up the remainder.` : "No long-tail services returned."}
      </p>
    </div>
  );
}

function OperationalNotes({ detail }: { detail: InfrastructureCostSubscriptionDetail }) {
  const notes: string[] = [];
  const subscription = detail.subscription;
  const totalBreakdown = detail.service_breakdown.reduce((sum, item) => sum + item.cost_usd, 0);
  const top = [...detail.service_breakdown].sort((a, b) => b.cost_usd - a.cost_usd)[0];
  const topShare = top ? percent(top.cost_usd, totalBreakdown) : 0;

  if (subscription.state === "Disabled" && subscription.cost_usd > 0) {
    const duration = disabledDurationLabel(subscription);
    notes.push(
      duration
        ? `${duration}; subscription still has billing month-to-date spend. Confirm owner, then archive/delete resources or subscription through the approved Azure process.`
        : "Disabled subscription still has billing month-to-date spend. Confirm owner, then archive/delete resources or subscription through the approved Azure process.",
    );
  }
  if (["Sandbox", "QA/Test"].includes(subscription.environment) && subscription.cost_usd > 5000) notes.push(`${subscription.environment} environment has notable spend this month.`);
  if (!subscription.is_tagged || !subscription.owner_email) notes.push("Owner or product metadata is incomplete; confirm accountability before optimization.");
  if (topShare >= 60 && top) notes.push(`${top.service_name} is concentrated spend; review that service before broad subscription-level action.`);
  if (detail.trend_insights?.warnings?.length) notes.push(...detail.trend_insights.warnings);

  if (!notes.length) {
    return (
      <div className="rounded-2xl border border-emerald-400/20 bg-emerald-500/10 p-4 text-sm text-emerald-100">
        No immediate operational risk signals from the current metadata and cost breakdown.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {notes.map((note) => (
        <div className="rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2 text-sm text-slate-300" key={note}>
          {note}
        </div>
      ))}
    </div>
  );
}

function ServiceBreakdown({ detail }: { detail: InfrastructureCostSubscriptionDetail }) {
  const total = detail.service_breakdown.reduce((sum, item) => sum + item.cost_usd, 0);

  if (!detail.service_breakdown.length) {
    return <EmptyGlass>Service breakdown not available for this subscription.</EmptyGlass>;
  }

  return (
    <div className="space-y-2">
      {detail.service_breakdown.map((item) => {
        const share = percent(item.cost_usd, total);
        return (
          <div className="grid gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-3 text-sm" key={item.service_name}>
            <div className="flex items-center justify-between gap-3">
              <span className="truncate text-slate-200">{item.service_name}</span>
              <span className="font-semibold text-white">{money(item.cost_usd)}</span>
            </div>
            <div className="h-1.5 rounded-full bg-white/10">
              <div className="h-full rounded-full bg-cyan-400" style={{ width: `${share}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function saasTermLabel(unit: string) {
  const u = unit.toUpperCase();
  if (u === "P1M") return "Monthly";
  if (u === "P1Y") return "Annual";
  return unit;
}

function saasDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleDateString();
}

function SaaSPurchases({ purchases }: { purchases: SaaSPurchase[] }) {
  return (
    <div className="space-y-2">
      {purchases.map((purchase) => (
        <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4 text-sm" key={purchase.id || purchase.name}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate font-semibold text-white">{purchase.name}</p>
              <p className="mt-0.5 text-xs text-slate-400">
                {[purchase.publisher_id, purchase.offer_id].filter(Boolean).join(" · ") || "Marketplace subscription"}
              </p>
            </div>
            {purchase.cost_mtd != null ? <span className="shrink-0 font-semibold text-white">{money(purchase.cost_mtd)}</span> : null}
          </div>

          <div className="mt-3 flex flex-wrap gap-1.5">
            {purchase.status ? <Chip className="border-emerald-400/30 bg-emerald-500/15 text-emerald-100">{purchase.status}</Chip> : null}
            {purchase.plan_id ? <Chip className="border-white/10 bg-white/[0.04] text-slate-200">Plan: {purchase.plan_id}</Chip> : null}
            {purchase.term_unit ? <Chip className="border-white/10 bg-white/[0.04] text-slate-200">Term: {saasTermLabel(purchase.term_unit)}</Chip> : null}
            {purchase.payment_channel ? <Chip className="border-cyan-400/25 bg-cyan-500/10 text-cyan-100">{purchase.payment_channel}</Chip> : null}
            {purchase.auto_renew != null ? (
              <Chip className={purchase.auto_renew ? "border-amber-400/25 bg-amber-500/10 text-amber-100" : "border-white/10 bg-white/[0.04] text-slate-300"}>
                Auto-renew {purchase.auto_renew ? "on" : "off"}
              </Chip>
            ) : null}
            {purchase.is_free_trial ? <Chip className="border-white/10 bg-white/[0.04] text-slate-300">Free trial</Chip> : null}
          </div>

          {purchase.created || purchase.term_end || purchase.resource_group ? (
            <div className="mt-3 grid gap-1 text-xs text-slate-500">
              {purchase.created ? <span>Purchased: {saasDate(purchase.created)}</span> : null}
              {purchase.term_end ? <span>Renews / ends: {saasDate(purchase.term_end)}</span> : null}
              {purchase.resource_group ? <span>Resource group: {purchase.resource_group}</span> : null}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}

function DetailDrawer({
  detail,
  detailLoading,
  close,
  editingTags,
  setEditingTags,
  tagForm,
  setTagForm,
  knownGroups,
  saveTags,
  tagSaved,
  openTopology,
  syncing = false,
}: {
  detail: InfrastructureCostSubscriptionDetail | null;
  detailLoading: boolean;
  close: () => void;
  editingTags: boolean;
  setEditingTags: (value: boolean) => void;
  tagForm: { product_group: string; environment: string; owner_email: string; notes: string };
  setTagForm: (value: { product_group: string; environment: string; owner_email: string; notes: string }) => void;
  knownGroups: string[];
  saveTags: () => void;
  tagSaved: boolean;
  openTopology: (subscriptionId: string) => void;
  syncing?: boolean;
  }) {
  const disabledLabel = detail?.subscription ? disabledDurationLabel(detail.subscription) : null;
    return (
    <div aria-modal="true" className="fixed inset-0 z-50 flex justify-end bg-black/55 backdrop-blur-sm" role="dialog" onClick={close}>
      <aside
        className="h-full w-full max-w-[480px] overflow-y-auto border-l border-white/10 bg-[#0a0a0f] p-5 shadow-[-28px_0_80px_rgba(0,0,0,0.45)] transition"
        onClick={(event) => event.stopPropagation()}
      >
        <button
          aria-label="Close subscription details"
          className="ml-auto flex h-10 w-10 items-center justify-center rounded-full border border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/[0.08] hover:text-white"
          onClick={close}
          type="button"
        >
          <X className="h-4 w-4" />
        </button>

        {detailLoading || !detail ? (
          <div className="mt-6 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-300">
              <RefreshCw className="h-4 w-4 animate-spin text-[#8bd80b]" />
              Loading subscription details…
            </div>
            <DarkSkeleton className="h-20" />
            <DarkSkeleton className="h-32" />
            <DarkSkeleton className="h-56" />
          </div>
        ) : (
          <div className="mt-2 space-y-6">
            <header>
              <h2 className="text-2xl font-bold leading-tight text-white">{detail.subscription.name}</h2>
              <div className="mt-3 flex flex-wrap gap-2">
                  <Chip className={stateClasses(detail.subscription.state)}>{detail.subscription.state}</Chip>
                  {disabledLabel ? <Chip className="border-red-400/30 bg-red-500/15 text-red-100">{disabledLabel}</Chip> : null}
                  <Chip className="border-purple-400/30 bg-purple-500/15 text-purple-100">{detail.subscription.product_group}</Chip>
                <Chip className={envClasses(detail.subscription.environment)}>{detail.subscription.environment}</Chip>
                {tagSaved ? <Chip className="border-emerald-400/30 bg-emerald-500/15 text-emerald-100">Tagged</Chip> : null}
              </div>
              <div className="group relative mt-4 inline-flex flex-col">
                <Button
                  aria-label="Open the cost & waste report: resource-level spend, waste signals, ownership and savings insights"
                  className="border-[#8bd80b]/40 bg-[#8bd80b]/10 text-[#d9ff9a] hover:bg-[#8bd80b]/20"
                  onClick={() => openTopology(detail.subscription.subscription_id)}
                  size="sm"
                  type="button"
                  variant="outline"
                >
                  <Network className="mr-2 h-4 w-4" />
                  View Cost Report
                  <Sparkles className="ml-2 h-3.5 w-3.5 text-[#8bd80b]" />
                </Button>
                <span className="mt-1.5 text-[11px] text-slate-500">Report, resource map &amp; Log Analytics breakdown</span>
                <span
                  className="pointer-events-none absolute left-0 top-full z-30 mt-2 w-72 rounded-xl border border-white/10 bg-[#11111a] p-3 text-xs leading-5 text-slate-300 opacity-0 shadow-2xl transition-opacity duration-150 group-hover:opacity-100"
                  role="tooltip"
                >
                  <span className="mb-1 block font-semibold text-[#d9ff9a]">Cost &amp; Waste Report</span>
                  Drill into resource groups, per-resource spend, idle / forgotten-server waste signals, owner attribution, savings, and Log Analytics optimization — switch between Report, Map and Log Analytics views.
                </span>
              </div>
            </header>

            {detail.subscription.is_waste_signal ? (
              <div className="rounded-2xl border border-amber-400/20 bg-amber-500/10 p-4 text-sm text-amber-100">
                <AlertTriangle className="mr-2 inline h-4 w-4" />
                {detail.subscription.waste_reason}
              </div>
            ) : null}

            {isPartialSyncWarning(detail.sync_warning) ? (
              <div className="rounded-2xl border border-amber-400/20 bg-amber-500/10 p-4 text-sm text-amber-100">
                <AlertTriangle className="mr-2 inline h-4 w-4" />
                Latest sync was partial for some subscriptions. This subscription keeps the previous known value if Azure throttled the live fetch.
              </div>
            ) : null}

            {!detail.subscription.is_tagged ? (
              <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-sm text-slate-300">
                Auto-classified - confirm tags below.
              </div>
            ) : null}

            <GlassCard className="p-5">
              <p className="text-5xl font-bold tracking-tight text-white">{costLabel(detail.subscription.cost_usd)}</p>
              <p className="mt-2 text-sm text-slate-500">{detail.range_label || "Billing month to date"}</p>
              <p className="mt-3 text-xs text-slate-500">
                {detail.data_source === "azure_live" ? "Queried live from Azure Cost Management" : `Cost snapshot: ${detail.subscription.cost_snapshot_at ? new Date(detail.subscription.cost_snapshot_at).toLocaleString() : "Not available"}`}
              </p>
            </GlassCard>

            <section className="space-y-3">
              <h3 className="font-semibold text-white">Trend Intelligence</h3>
              <TrendInsightCards detail={detail} />
              <TrendChart detail={detail} />
            </section>

            <section className="space-y-3">
              <h3 className="font-semibold text-white">Where the money goes</h3>
              <TopCostDriver detail={detail} />
              <ServiceBreakdown detail={detail} />
            </section>

            {detail.saas_purchases && detail.saas_purchases.length > 0 ? (
              <section className="space-y-3">
                <h3 className="font-semibold text-white">Marketplace &amp; SaaS purchases</h3>
                <p className="text-xs text-slate-500">
                  Third-party subscriptions bought through Azure Marketplace (pay-as-you-go or committed).
                  These bill under this subscription and are a common cause of sudden spend jumps.
                </p>
                <SaaSPurchases purchases={detail.saas_purchases} />
              </section>
            ) : null}

            <section className="space-y-3">
              <h3 className="font-semibold text-white">Operational notes</h3>
              <OperationalNotes detail={detail} />
            </section>

            <section className="space-y-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-white">Tags</h3>
                <Button className="border-white/10 bg-transparent text-slate-100 hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-50" disabled={syncing && !editingTags} onClick={() => setEditingTags(!editingTags)} size="sm" title={syncing && !editingTags ? "Wait for the sync to finish" : undefined} variant="outline">
                  {editingTags ? "Cancel" : "Edit"}
                </Button>
              </div>
              {editingTags ? (
                <div className="grid gap-3">
                  <Select
                    className="border-white/10 bg-[#11111a] text-slate-100"
                    onChange={(event) => setTagForm({ ...tagForm, product_group: event.target.value })}
                    options={knownGroups.map((group) => ({ label: group, value: group }))}
                    value={tagForm.product_group}
                  />
                  <Select
                    className="border-white/10 bg-[#11111a] text-slate-100"
                    onChange={(event) => setTagForm({ ...tagForm, environment: event.target.value })}
                    options={ENVIRONMENTS.map((env) => ({ label: env, value: env }))}
                    value={tagForm.environment}
                  />
                  <Input className="border-white/10 bg-white/[0.04] text-slate-100 placeholder:text-slate-600" onChange={(event) => setTagForm({ ...tagForm, owner_email: event.target.value })} placeholder="Owner email" value={tagForm.owner_email} />
                  <Input className="border-white/10 bg-white/[0.04] text-slate-100 placeholder:text-slate-600" onChange={(event) => setTagForm({ ...tagForm, notes: event.target.value })} placeholder="Notes" value={tagForm.notes} />
                  <Button className="bg-purple-600 text-white hover:bg-purple-500 disabled:cursor-not-allowed disabled:opacity-50" disabled={syncing} onClick={saveTags} title={syncing ? "Wait for the sync to finish" : undefined}>
                    Save tags
                  </Button>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2 text-sm">
                  <Chip className="border-purple-400/30 bg-purple-500/15 text-purple-100">{detail.subscription.product_group}</Chip>
                  <Chip className={envClasses(detail.subscription.environment)}>{detail.subscription.environment}</Chip>
                  <Chip className="border-white/10 bg-white/[0.04] text-slate-200">{detail.subscription.owner_email || "Owner not set"}</Chip>
                  {detail.subscription.enrollment_account_name ? (
                    <Chip className="border-cyan-400/30 bg-cyan-500/10 text-cyan-100" title="Azure enrollment-account owner (who the subscription is billed under)">
                      Account owner: {detail.subscription.enrollment_account_name}
                    </Chip>
                  ) : null}
                  {detail.subscription.notes ? <Chip className="border-white/10 bg-white/[0.04] text-slate-200">{detail.subscription.notes}</Chip> : null}
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-sm text-slate-400">
              <p className="flex flex-wrap items-center gap-2">
                <span>ID:</span>
                <code className="break-all rounded bg-white/[0.06] px-2 py-1 text-slate-200">{detail.subscription.subscription_id}</code>
                <button aria-label="Copy subscription ID" onClick={() => void navigator.clipboard.writeText(detail.subscription.subscription_id)} type="button">
                  <Copy className="h-4 w-4 text-slate-400 hover:text-white" />
                </button>
              </p>
                <p className="mt-3">First seen: {detail.subscription.first_seen_at ? new Date(detail.subscription.first_seen_at).toLocaleString() : "Unknown"}</p>
                <p>Last synced: {detail.subscription.last_seen_at ? new Date(detail.subscription.last_seen_at).toLocaleString() : "Unknown"}</p>
                <p>State changed observed: {detail.subscription.state_changed_at ? new Date(detail.subscription.state_changed_at).toLocaleString() : "Unknown"}</p>
                <p>Disabled observed since: {detail.subscription.disabled_since_at ? new Date(detail.subscription.disabled_since_at).toLocaleString() : "Not disabled"}</p>
                <p>Cost fetched: {detail.subscription.cost_snapshot_at ? new Date(detail.subscription.cost_snapshot_at).toLocaleString() : "Unknown"}</p>
              </section>
          </div>
        )}
      </aside>
    </div>
  );
}

function billingChartLabel(value: string, kind: "daily" | "monthly") {
  if (kind === "monthly") {
    const [year, month] = value.split("-");
    const date = new Date(Number(year), Number(month) - 1, 1);
    return date.toLocaleDateString(undefined, { month: "short", year: "2-digit" });
  }
  const date = new Date(`${value}T00:00:00`);
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function BillingHistoryBars({ data, kind }: { data: Array<{ label: string; cost_usd: number }>; kind: "daily" | "monthly" }) {
  if (!data.length || data.every((item) => item.cost_usd <= 0)) {
    return (
      <div className="flex h-[160px] items-center justify-center rounded-xl border border-white/10 bg-white/[0.02] text-sm text-slate-500">
        No billing recorded in this window.
      </div>
    );
  }
  return (
    <div className="h-[180px] w-full">
      <ResponsiveContainer height="100%" width="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <XAxis
            axisLine={false}
            dataKey="label"
            interval="preserveStartEnd"
            minTickGap={kind === "daily" ? 24 : 8}
            stroke="#64748b"
            tick={{ fontSize: 11 }}
            tickLine={false}
          />
          <YAxis
            axisLine={false}
            stroke="#64748b"
            tick={{ fontSize: 11 }}
            tickFormatter={(value: number) => money(value)}
            tickLine={false}
            width={56}
          />
          <Tooltip
            cursor={{ fill: "rgba(255,255,255,0.05)" }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const item = payload[0].payload as { label: string; cost_usd: number };
              return (
                <div className="rounded-xl border border-white/10 bg-[#11111a] px-3 py-2 text-sm text-slate-100 shadow-2xl">
                  <p className="font-semibold">{item.label}</p>
                  <p className="text-slate-300">{money(item.cost_usd)}</p>
                </div>
              );
            }}
          />
          <Bar dataKey="cost_usd" fill="#06b6d4" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function DisabledBillingDetail({
  history,
  loading,
  error,
  subscription,
  openTopology,
  openDetails,
  onRefresh,
}: {
  history: SubscriptionBillingHistory | null;
  loading: boolean;
  error: string | null;
  subscription: InfrastructureCostSubscription | null;
  openTopology: (subscriptionId: string) => void;
  openDetails: (item: InfrastructureCostSubscription) => void;
  onRefresh: () => void;
}) {
  const dailyData = useMemo(
    () => (history?.daily || []).map((item) => ({ label: billingChartLabel(item.date, "daily"), cost_usd: item.cost_usd })),
    [history],
  );
  const monthlyData = useMemo(
    () => (history?.monthly || []).map((item) => ({ label: billingChartLabel(item.billing_period, "monthly"), cost_usd: item.cost_usd })),
    [history],
  );

  if (!subscription) {
    return (
      <EmptyGlass>Select a disabled subscription on the left to inspect its billing timeline.</EmptyGlass>
    );
  }

  const currentMonth = history?.monthly?.length ? history.monthly[history.monthly.length - 1] : null;
  const previousMonth = history?.monthly && history.monthly.length >= 2 ? history.monthly[history.monthly.length - 2] : null;
  const lastBilled = history?.last_billed_date ? new Date(`${history.last_billed_date}T00:00:00`).toLocaleDateString() : "No spend in last 90 days";

  return (
    <div className="space-y-5">
      <GlassCard className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-xl font-bold text-white">{subscription.name}</h3>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Chip className="border-red-400/30 bg-red-500/15 text-red-100">Disabled</Chip>
              {history?.disabled_since_at ? (
                <span className="text-xs text-slate-500">Observed disabled {formatRelativeTime(history.disabled_since_at)}</span>
              ) : null}
              {history?.throttled ? (
                <Chip className="border-amber-400/30 bg-amber-500/15 text-amber-100">Showing cached (Azure throttled)</Chip>
              ) : null}
            </div>
          </div>
          <Button
            className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133] disabled:cursor-not-allowed disabled:opacity-50"
            disabled={loading}
            onClick={onRefresh}
            size="sm"
            type="button"
            variant="outline"
          >
            <RefreshCw className={cn("mr-2 h-4 w-4", loading && "animate-spin")} />
            Refresh
          </Button>
        </div>
      </GlassCard>

      {error ? (
        <div className="rounded-2xl border border-amber-400/20 bg-amber-500/10 p-4 text-sm text-amber-100">
          <AlertTriangle className="mr-2 inline h-4 w-4" />
          {error}
        </div>
      ) : null}

      {loading ? (
        <div className="space-y-4">
          <DarkSkeleton className="h-24" />
          <DarkSkeleton className="h-48" />
          <DarkSkeleton className="h-48" />
        </div>
      ) : history ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Last billed</p>
              <p className="mt-2 text-lg font-bold text-white">{lastBilled}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Total (last ~13 mo)</p>
              <p className="mt-2 text-lg font-bold text-white">{money(history.total_in_window_usd)}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">This month</p>
              <p className="mt-2 text-lg font-bold text-white">{currentMonth ? money(currentMonth.cost_usd) : "-"}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Previous month</p>
              <p className="mt-2 text-lg font-bold text-white">{previousMonth ? money(previousMonth.cost_usd) : "-"}</p>
            </div>
          </div>

          <GlassCard className="p-5">
            <h4 className="mb-3 font-semibold text-white">Daily spend (last 90 days)</h4>
            <BillingHistoryBars data={dailyData} kind="daily" />
          </GlassCard>

          <GlassCard className="p-5">
            <h4 className="mb-3 font-semibold text-white">Monthly spend (last ~13 months)</h4>
            <BillingHistoryBars data={monthlyData} kind="monthly" />
          </GlassCard>

          <div className="rounded-2xl border border-amber-400/20 bg-amber-500/10 p-4 text-sm leading-6 text-amber-100">
            <p className="font-semibold">Why is a disabled subscription still billing?</p>
            <p className="mt-1 text-amber-100/90">
              Disabled is not the same as cancelled. Azure still bills for usage incurred earlier in the cycle, a final invoice after
              cancellation, or an active support plan / reservation. To truly stop billing, cancel the subscription and remove its resources.
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            <Button
              className="border-[#8bd80b]/40 bg-[#8bd80b]/10 text-[#d9ff9a] hover:bg-[#8bd80b]/20"
              onClick={() => openTopology(subscription.subscription_id)}
              size="sm"
              type="button"
              variant="outline"
            >
              <Network className="mr-2 h-4 w-4" />
              View Cost Report
            </Button>
            <Button
              className="border-white/10 bg-white/[0.04] text-slate-100 hover:bg-white/[0.08]"
              onClick={() => openDetails(subscription)}
              size="sm"
              type="button"
              variant="outline"
            >
              Full details &amp; tags
            </Button>
          </div>

          <p className="text-xs text-slate-600">
            Note: Azure has no precise &quot;disabled date&quot; field (we show when our sync first observed it), and Cost Management history is
            limited to roughly the last 13 months.
          </p>
        </>
      ) : (
        <EmptyGlass>No billing history available for this subscription.</EmptyGlass>
      )}
    </div>
  );
}

function DisabledSubscriptionsTab({
  overview,
  selectedId,
  onSelect,
  history,
  loading,
  error,
  openTopology,
  openDetails,
  onRefresh,
}: {
  overview: InfrastructureCostOverview;
  selectedId: string | null;
  onSelect: (subscriptionId: string) => void;
  history: SubscriptionBillingHistory | null;
  loading: boolean;
  error: string | null;
  openTopology: (subscriptionId: string) => void;
  openDetails: (item: InfrastructureCostSubscription) => void;
  onRefresh: () => void;
}) {
  const disabled = useMemo(
    () => overview.subscriptions.filter((item) => item.state === "Disabled").sort((a, b) => b.cost_usd - a.cost_usd),
    [overview.subscriptions],
  );
  const selected = useMemo(
    () => disabled.find((item) => item.subscription_id === selectedId) || null,
    [disabled, selectedId],
  );

  if (!disabled.length) {
    return (
      <GlassCard className="p-8">
        <div className="flex flex-col items-center gap-3 text-center">
          <PowerOff className="h-8 w-8 text-emerald-300" />
          <p className="text-lg font-semibold text-white">No disabled subscriptions detected</p>
          <p className="max-w-md text-sm text-slate-500">
            All synced subscriptions are currently enabled. Disabled subscriptions that still incur spend will appear here for billing review.
          </p>
        </div>
      </GlassCard>
    );
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[320px_minmax(0,1fr)]">
      <GlassCard className="p-3">
        <div className="mb-2 flex items-center gap-2 px-2 pt-1">
          <PowerOff className="h-4 w-4 text-red-300" />
          <p className="text-sm font-semibold text-white">Disabled ({disabled.length})</p>
        </div>
        <div className="max-h-[640px] space-y-1.5 overflow-auto pr-1">
          {disabled.map((item) => {
            const stillBilling = item.cost_usd > 0;
            const isActive = item.subscription_id === selectedId;
            return (
              <button
                className={cn(
                  "w-full rounded-xl border px-3 py-2.5 text-left transition",
                  isActive
                    ? "border-cyan-300/50 bg-cyan-400/10"
                    : "border-white/10 bg-white/[0.02] hover:border-white/20 hover:bg-white/[0.05]",
                )}
                key={item.subscription_id}
                onClick={() => onSelect(item.subscription_id)}
                type="button"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium text-slate-100">{item.name}</span>
                  <span className={cn("shrink-0 text-sm font-semibold", stillBilling ? "text-red-300" : "text-slate-500")}>
                    {costLabel(item.cost_usd)}
                  </span>
                </div>
                <div className="mt-1 flex items-center gap-2">
                  <CalendarClock className="h-3 w-3 text-slate-600" />
                  <span className="text-[11px] text-slate-500">
                    {item.disabled_since_at ? `Disabled ${formatRelativeTime(item.disabled_since_at)}` : "Disabled"}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </GlassCard>

      <DisabledBillingDetail
        error={error}
        history={history}
        loading={loading}
        onRefresh={onRefresh}
        openDetails={openDetails}
        openTopology={openTopology}
        subscription={selected}
      />
    </div>
  );
}

export function InfrastructureCostView() {
  const router = useRouter();
  const [isNavigating, startNavigation] = useTransition();
  const [navigatingLabel, setNavigatingLabel] = useState<string | null>(null);
  const [overview, setOverview] = useState<InfrastructureCostOverview | null>(null);
  const [syncStatus, setSyncStatus] = useState<InfrastructureCostSyncStatus | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<InfrastructureCostSubscriptionDetail | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState("overview");
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const [groupFilter, setGroupFilter] = useState("all");
  const [environmentFilter, setEnvironmentFilter] = useState("all");
  const [stateFilter, setStateFilter] = useState("all");
  const [groupBy, setGroupBy] = useState<"product_group" | "environment" | "none">("product_group");
  const [costSort, setCostSort] = useState<"desc" | "asc">("desc");
  const [untaggedOnly, setUntaggedOnly] = useState(false);
  const [selectedDisabledId, setSelectedDisabledId] = useState<string | null>(null);
  const [billingHistory, setBillingHistory] = useState<SubscriptionBillingHistory | null>(null);
  const [billingLoading, setBillingLoading] = useState(false);
  const [billingError, setBillingError] = useState<string | null>(null);
  const [editingTags, setEditingTags] = useState(false);
  const [tagForm, setTagForm] = useState({ product_group: "", environment: "", owner_email: "", notes: "" });
  const [tagSaved, setTagSaved] = useState(false);
  const [markedWaste, setMarkedWaste] = useState<Record<string, string>>({});
  const [costRange, setCostRange] = useState("billing_month_to_date");
  const [appliedCostRange, setAppliedCostRange] = useState("billing_month_to_date");
  const [customFromDate, setCustomFromDate] = useState(dateInputValue(-29));
  const [customToDate, setCustomToDate] = useState(dateInputValue());
  const [appliedCustomFromDate, setAppliedCustomFromDate] = useState(dateInputValue(-29));
  const [appliedCustomToDate, setAppliedCustomToDate] = useState(dateInputValue());
  const [rangeRequestNonce, setRangeRequestNonce] = useState(0);
  const [rangeError, setRangeError] = useState<string | null>(null);
  const [tenants, setTenants] = useState<CostTenant[]>([]);
  const [multiTenant, setMultiTenant] = useState(false);
  const [selectedTenant, setSelectedTenant] = useState<string>("all");

  const buildRangeOptions = (force = false) => {
    const tenantOpt = selectedTenant !== "all" ? { tenant: selectedTenant } : {};
    if (appliedCostRange === "custom") {
      const validationError = validateCustomRange(appliedCustomFromDate, appliedCustomToDate);
      if (validationError) {
        setRangeError(validationError);
        return null;
      }
      setRangeError(null);
      return { force, range: appliedCostRange, fromDate: appliedCustomFromDate, toDate: appliedCustomToDate, ...tenantOpt };
    }
    setRangeError(null);
    return { force, range: appliedCostRange, ...tenantOpt };
  };

  const loadOverview = async (force = false) => {
    const rangeOptions = buildRangeOptions(force);
    if (!rangeOptions) {
      setLoading(false);
      setRefreshing(false);
      return;
    }
    setError(null);
    if (force) setRefreshing(true);
    else setLoading(true);
    try {
      const [payload, status] = await Promise.all([
        api.getInfrastructureCostOverview(rangeOptions),
        api.getInfrastructureCostSyncStatus().catch(() => null),
      ]);
      const sortedGroups = [...payload.by_product_group].sort((a, b) => b.total_cost - a.total_cost);
      setOverview(payload);
      setSyncStatus(status);
      setExpandedGroups(new Set(sortedGroups.slice(0, 3).map((group) => group.group)));
      if (!selectedId && payload.subscriptions[0]) setSelectedId(payload.subscriptions[0].subscription_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load infrastructure cost data.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    void loadOverview(false);
  }, [appliedCostRange, appliedCustomFromDate, appliedCustomToDate, rangeRequestNonce, selectedTenant]);

  useEffect(() => {
    api
      .getCostTenants()
      .then((res) => {
        setTenants(res.tenants);
        setMultiTenant(res.multi_tenant);
      })
      .catch(() => {
        setTenants([]);
        setMultiTenant(false);
      });
  }, []);

  // key -> label map; only populated in multi-tenant mode so the per-card tenant
  // chips and the "Spend by tenant" rollup stay hidden in single-tenant setups.
  const tenantLabels = useMemo(
    () => (multiTenant ? Object.fromEntries(tenants.map((t) => [t.key, t.label])) : {}),
    [multiTenant, tenants],
  );

  useEffect(() => {
    if (!overview?.syncing) return;
    const interval = window.setInterval(() => {
      api.getInfrastructureCostSyncStatus()
        .then((status) => {
          setSyncStatus(status);
          if (status.status !== "running") void loadOverview(false);
        })
        .catch(() => undefined);
    }, 30000);
    return () => window.clearInterval(interval);
  }, [overview?.syncing]);

  useEffect(() => {
    if (!drawerOpen || !selectedId) return;
    setDetailLoading(true);
    setTagSaved(false);
      api
        .getInfrastructureSubscription(
          selectedId,
          appliedCostRange === "custom"
            ? { range: appliedCostRange, fromDate: appliedCustomFromDate, toDate: appliedCustomToDate }
            : { range: appliedCostRange },
        )
        .then((payload) => {
        setDetail(payload);
        setTagForm({
          product_group: payload.subscription.product_group,
          environment: payload.subscription.environment,
          owner_email: payload.subscription.owner_email || "",
          notes: payload.subscription.notes || "",
        });
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setDetailLoading(false));
    }, [drawerOpen, selectedId, appliedCostRange, appliedCustomFromDate, appliedCustomToDate]);

  useEffect(() => {
    if (!selectedDisabledId) return;
    let cancelled = false;
    setBillingLoading(true);
    setBillingError(null);
    api
      .getSubscriptionBillingHistory(selectedDisabledId)
      .then((payload) => {
        if (!cancelled) setBillingHistory(payload);
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setBillingError(err.message);
          setBillingHistory(null);
        }
      })
      .finally(() => {
        if (!cancelled) setBillingLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedDisabledId]);

  useEffect(() => {
    if (!drawerOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeDrawer();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [drawerOpen]);

  const knownGroups = useMemo(() => {
    const values = new Set(overview?.by_product_group.map((item) => item.group) || []);
    if (tagForm.product_group) values.add(tagForm.product_group);
    return Array.from(values).sort();
  }, [overview, tagForm.product_group]);

  const syncSubscriptionParam = (subscriptionId: string | null) => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (subscriptionId) url.searchParams.set("subscription", subscriptionId);
    else url.searchParams.delete("subscription");
    window.history.replaceState(window.history.state, "", url.toString());
  };

  const openSubscriptionDrawer = (item: InfrastructureCostSubscription) => {
    setSelectedId(item.subscription_id);
    setDrawerOpen(true);
    setEditingTags(false);
    syncSubscriptionParam(item.subscription_id);
  };

  const selectDisabledSubscription = (subscriptionId: string) => {
    setSelectedDisabledId(subscriptionId);
    setActiveTab("disabled");
    syncSubscriptionParam(subscriptionId);
  };

  const refreshBillingHistory = () => {
    if (!selectedDisabledId) return;
    setBillingLoading(true);
    setBillingError(null);
    api
      .getSubscriptionBillingHistory(selectedDisabledId, true)
      .then((payload) => setBillingHistory(payload))
      .catch((err: Error) => setBillingError(err.message))
      .finally(() => setBillingLoading(false));
  };

  // Clicking a disabled subscription anywhere routes into the dedicated tab
  // (pre-selected); enabled subscriptions keep the standard detail drawer.
  const openSubscription = (item: InfrastructureCostSubscription) => {
    if (item.state === "Disabled") {
      selectDisabledSubscription(item.subscription_id);
      return;
    }
    openSubscriptionDrawer(item);
  };

  const closeDrawer = () => {
    setDrawerOpen(false);
    setEditingTags(false);
    syncSubscriptionParam(null);
  };

  const openTopology = (subscriptionId: string) => {
    // Returning from the report should land on the clean org overview, so we
    // clear any pinned subscription from the URL before navigating away.
    syncSubscriptionParam(null);
    // Wrapping the navigation in a transition keeps `isNavigating` true from the
    // instant of the click until the new route is ready, so the user gets an
    // immediate spinner instead of a silent lag while Next.js loads the report.
    setNavigatingLabel("Opening cost & waste report…");
    startNavigation(() => {
      router.push(`/cost-optimization/${encodeURIComponent(subscriptionId)}/topology`);
    });
  };

  // On first mount, capture any pinned subscription from the URL (e.g. after
  // navigating back from the topology page). We defer acting on it until the
  // overview loads so we can route disabled subs into their dedicated tab.
  const initialDrawerApplied = useRef(false);
  const pendingSubRef = useRef<string | null>(null);
  useEffect(() => {
    if (typeof window === "undefined") return;
    pendingSubRef.current = new URLSearchParams(window.location.search).get("subscription");
  }, []);

  useEffect(() => {
    if (initialDrawerApplied.current) return;
    if (!overview) return;
    const subscriptionId = pendingSubRef.current;
    initialDrawerApplied.current = true;
    if (!subscriptionId) return;
    const sub = overview.subscriptions.find((item) => item.subscription_id === subscriptionId);
    if (sub && sub.state === "Disabled") {
      setSelectedDisabledId(subscriptionId);
      setActiveTab("disabled");
    } else {
      setSelectedId(subscriptionId);
      setDrawerOpen(true);
      setActiveTab("subscriptions");
    }
  }, [overview]);

  const handleCostRangeChange = (value: string) => {
    setCostRange(value);
    setRangeError(null);
    if (value !== "custom") {
      setAppliedCostRange(value);
    }
  };

  const applyCustomRange = () => {
    const validationError = validateCustomRange(customFromDate, customToDate);
    if (validationError) {
      setRangeError(validationError);
      return;
    }
    setRangeError(null);
    setAppliedCustomFromDate(customFromDate);
    setAppliedCustomToDate(customToDate);
    setAppliedCostRange("custom");
    setRangeRequestNonce((current) => current + 1);
  };

  const saveTags = async () => {
    if (!detail) return;
    const response = await api.updateInfrastructureSubscriptionTag(detail.subscription.subscription_id, {
      product_group: tagForm.product_group,
      environment: tagForm.environment,
      owner_email: tagForm.owner_email || null,
      notes: tagForm.notes || null,
    });
    setDetail({ ...detail, subscription: { ...detail.subscription, ...response.subscription } });
    setEditingTags(false);
    setTagSaved(true);
    await loadOverview(false);
  };

  const markWaste = async (item: InfrastructureCostSubscription, note: "intentional" | "flagged") => {
    await api.updateInfrastructureSubscriptionTag(item.subscription_id, {
      product_group: item.product_group,
      environment: item.environment,
      owner_email: item.owner_email || null,
      notes: note,
    });
    setMarkedWaste((current) => ({ ...current, [item.subscription_id]: note }));
    await loadOverview(false);
  };

  if (loading) {
    return (
      <div className="rounded-3xl bg-[#0a0a0f] p-5">
        <LoadingBlock label="Loading infrastructure cost intelligence..." />
      </div>
    );
  }

  if (error && !overview) {
    return (
      <div className="rounded-3xl bg-[#0a0a0f] p-5">
        <GlassCard className="p-6">
          <p className="font-semibold text-red-200">Unable to load infrastructure cost data.</p>
          <p className="mt-2 text-sm text-slate-400">{error}</p>
          <Button className="mt-4 bg-purple-600 text-white hover:bg-purple-500" onClick={() => void loadOverview(false)}>
            Retry
          </Button>
        </GlassCard>
      </div>
    );
  }

  if (!overview) return null;

  const isSyncing = Boolean(overview.syncing || syncStatus?.status === "running");
  // Any in-flight processing (background sync or a foreground force-refresh).
  // While true, every write-trigger across the org view is disabled so a second
  // overlapping call can't be started.
  const processing = refreshing || isSyncing;
  const canRefreshCache = appliedCostRange === "billing_month_to_date";

  return (
    <div className="relative overflow-hidden rounded-3xl bg-[#0a0a0f] p-4 text-slate-100 shadow-[0_30px_120px_rgba(0,0,0,0.28)] sm:p-5">
      <div className="pointer-events-none absolute -right-32 -top-32 h-72 w-72 rounded-full bg-purple-600/20 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-36 left-1/3 h-80 w-80 rounded-full bg-cyan-500/10 blur-3xl" />

      {error ? <div className="relative mb-4 rounded-2xl border border-amber-400/20 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">{error}</div> : null}
      <SyncBanner overview={overview} refreshing={refreshing} syncStatus={syncStatus} />

      <GlassCard className="relative mb-4 p-4">
        {tenants.length > 0 ? (
          <div className="mb-3 flex flex-wrap items-center gap-2 border-b border-white/10 pb-3">
            <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">
              <Building2 className="h-3.5 w-3.5" />
              {multiTenant ? "Tenant" : "Connected tenant"}
            </span>
            {multiTenant ? (
              <>
                <button
                  className={cn(
                    "rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
                    selectedTenant === "all"
                      ? "border-[#8bd80b] bg-[#8bd80b]/15 text-[#a8f133]"
                      : "border-white/10 bg-white/[0.03] text-slate-300 hover:border-white/30",
                  )}
                  onClick={() => setSelectedTenant("all")}
                  type="button"
                >
                  All tenants
                </button>
                {tenants.map((t) => (
                  <button
                    className={cn(
                      "rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
                      selectedTenant === t.key
                        ? "border-[#8bd80b] bg-[#8bd80b]/15 text-[#a8f133]"
                        : "border-white/10 bg-white/[0.03] text-slate-300 hover:border-white/30",
                    )}
                    key={t.key}
                    onClick={() => setSelectedTenant(t.key)}
                    title={`${t.subscription_count} subscription(s)`}
                    type="button"
                  >
                    {t.label}
                    {t.subscription_count === 0 ? " (no data yet)" : ` (${t.subscription_count})`}
                  </button>
                ))}
              </>
            ) : (
              tenants.map((t) => (
                <span
                  className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-xs font-semibold text-slate-300"
                  key={t.key}
                  title={t.subscription_count > 0 ? `Connected · ${t.subscription_count} subscription(s)` : "Configured but no data synced yet"}
                >
                  <span className={cn("h-2 w-2 rounded-full", t.subscription_count > 0 ? "bg-[#8bd80b]" : "bg-amber-400")} />
                  {t.label}
                  <span className="text-slate-500">
                    {t.subscription_count > 0 ? `· ${t.subscription_count} subs` : "· no data yet"}
                  </span>
                </span>
              ))
            )}
            {!multiTenant ? (
              <span className="text-[11px] text-slate-500">
                Add a second tenant&apos;s service principal (AZURE_DEV_*) to compare another billing account here.
              </span>
            ) : null}
          </div>
        ) : null}
        <div className="grid gap-3 xl:grid-cols-[220px_minmax(0,1fr)_auto_auto] xl:items-end">
          <label className="space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Cost period</span>
            <Select
              className="border-white/10 bg-[#11111a] text-slate-100"
              onChange={(event) => handleCostRangeChange(event.target.value)}
              options={COST_RANGE_OPTIONS}
              value={costRange}
            />
          </label>
          {costRange === "custom" ? (
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
              <label className="space-y-1.5">
                <span className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">From</span>
                <Input
                  className="border-white/10 bg-white/[0.04] text-slate-100"
                  max={dateInputValue()}
                  onChange={(event) => setCustomFromDate(event.target.value)}
                  type="date"
                  value={customFromDate}
                />
              </label>
              <label className="space-y-1.5">
                <span className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">To</span>
                <Input
                  className="border-white/10 bg-white/[0.04] text-slate-100"
                  max={dateInputValue()}
                  onChange={(event) => setCustomToDate(event.target.value)}
                  type="date"
                  value={customToDate}
                />
              </label>
              <Button
                className="h-10 bg-[#8bd80b] font-semibold text-[#10100f] hover:bg-[#a8f133]"
                onClick={applyCustomRange}
                type="button"
              >
                Apply
              </Button>
            </div>
          ) : (
            <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3 text-sm text-slate-300">
              <div className="flex flex-wrap items-center gap-2">
                <span>Showing {overview.range_label || "Billing month to date"}.</span>
                {overview.range_start && overview.range_end ? (
                  <span className="text-slate-500">
                    {overview.range_start} → {overview.range_end}
                  </span>
                ) : null}
                {overview.range_category === "usage" ? (
                  <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200">
                    Usage window
                  </span>
                ) : (
                  <span className="rounded-full bg-[#8bd80b]/15 px-2 py-0.5 text-[11px] font-semibold text-[#a8f133]">
                    Billing-aligned
                  </span>
                )}
              </div>
              <p className="mt-1 text-[11px] text-slate-500">
                {overview.range_category === "usage"
                  ? "Rolling window for analysis — not tied to an Azure invoice period."
                  : "Matches Azure's billing/invoice boundaries. Invoiced after the period closes."}
              </p>
            </div>
          )}
          <div className="space-y-1 rounded-2xl border border-white/10 bg-white/[0.04] px-3 py-2 text-xs font-semibold text-slate-300">
            <p
              className={cn(
                overview.data_source === "cache_stale" && "text-amber-200",
                overview.data_source === "azure_live" && "text-[#8bd80b]",
              )}
            >
              {overview.data_source === "azure_live"
                ? "Queried live from Azure Cost Management"
                : overview.data_source === "cache_stale"
                  ? "Azure rate-limited — showing last good data"
                  : "Cached executive snapshot"}
            </p>
            <p
              className="font-medium text-slate-500"
              title={overview.last_synced ? new Date(overview.last_synced).toLocaleString() : undefined}
            >
              Last synced: {overview.last_synced ? formatRelativeTime(overview.last_synced) : "Not synced yet"}
            </p>
          </div>
          <Button
            className="h-10 border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133] disabled:cursor-not-allowed disabled:opacity-50"
            disabled={refreshing || isSyncing}
            onClick={() => void loadOverview(true)}
            title={canRefreshCache ? "Refresh billing-month-to-date cache" : "Re-query this date range live from Azure"}
            type="button"
            variant="outline"
          >
            <RefreshCw className={cn("mr-2 h-4 w-4", (refreshing || isSyncing) && "animate-spin")} />
            {refreshing || isSyncing ? "Refreshing" : "Refresh"}
          </Button>
        </div>
        {rangeError ? <p className="mt-3 text-sm font-medium text-amber-200">{rangeError}</p> : null}
      </GlassCard>

      <Tabs className="relative mt-6" defaultValue="overview" onValueChange={setActiveTab} value={activeTab}>
        <TabsList className="flex w-full flex-wrap justify-start gap-3 rounded-none border-b border-white/10 bg-transparent p-0">
          {[
            ["overview", "Overview"],
            ["subscriptions", "Subscriptions"],
            ["waste", "Waste Signals"],
            ["gpu", "GPU"],
            ["log-analytics", "Log Analytics"],
            ["disabled", "Disabled Subscriptions"],
          ].map(([value, label]) => (
            <TabsTrigger
              className="rounded-none border-b-2 border-transparent bg-transparent px-1 pb-3 pt-1 text-sm font-semibold text-slate-500 shadow-none hover:text-slate-200 data-[state=active]:border-purple-500"
              key={value}
              value={value}
            >
              {label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent className="mt-5" value="overview">
          <DonutOverview openSubscription={openSubscription} overview={overview} setActiveTab={setActiveTab} setGroupFilter={setGroupFilter} setUntaggedOnly={setUntaggedOnly} tenantLabels={tenantLabels} />
          <OrgTrendCard />
        </TabsContent>
        <TabsContent className="mt-5" value="subscriptions">
          <SubscriptionTree
            clearUntagged={() => setUntaggedOnly(false)}
            costSort={costSort}
            environmentFilter={environmentFilter}
            expandedGroups={expandedGroups}
            groupBy={groupBy}
            groupFilter={groupFilter}
            openSubscription={openSubscription}
            openTopology={openTopology}
            overview={overview}
            search={search}
            setCostSort={setCostSort}
            setEnvironmentFilter={setEnvironmentFilter}
            setExpandedGroups={setExpandedGroups}
            setGroupBy={setGroupBy}
            setGroupFilter={setGroupFilter}
            setSearch={setSearch}
            setStateFilter={setStateFilter}
            stateFilter={stateFilter}
            tenantLabels={tenantLabels}
            untaggedOnly={untaggedOnly}
          />
        </TabsContent>
        <TabsContent className="mt-5" value="waste">
          <WasteSignals markWaste={markWaste} markedWaste={markedWaste} openSubscription={openSubscription} openTopology={openTopology} overview={overview} syncing={processing} />
        </TabsContent>
        <TabsContent className="mt-5" value="gpu">
          <GpuInventoryView />
        </TabsContent>
        <TabsContent className="mt-5" value="log-analytics">
          <OrgLogAnalyticsView />
        </TabsContent>
        <TabsContent className="mt-5" value="disabled">
          <DisabledSubscriptionsTab
            error={billingError}
            history={billingHistory}
            loading={billingLoading}
            onRefresh={refreshBillingHistory}
            onSelect={selectDisabledSubscription}
            openDetails={openSubscriptionDrawer}
            openTopology={openTopology}
            overview={overview}
            selectedId={selectedDisabledId}
          />
        </TabsContent>
      </Tabs>

      {drawerOpen ? (
        <DetailDrawer
          close={closeDrawer}
          detail={detail}
          detailLoading={detailLoading}
          editingTags={editingTags}
          knownGroups={knownGroups}
          saveTags={() => void saveTags()}
          setEditingTags={setEditingTags}
          setTagForm={setTagForm}
          tagForm={tagForm}
          tagSaved={tagSaved}
          openTopology={openTopology}
          syncing={processing}
        />
      ) : null}

      {isNavigating ? <PendingOverlay label={navigatingLabel ?? "Loading…"} /> : null}
    </div>
  );
}
