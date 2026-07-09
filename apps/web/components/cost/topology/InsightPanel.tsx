import { Activity, AlertTriangle, CheckCircle2, Clock, Cpu, Power, RefreshCw, Ticket, UserRound, X } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { Area, AreaChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import type { CpuTrend, TopologyAttribution, TopologyResource } from "@/lib/api";
import { cn } from "@/lib/utils";

import { friendlyType, resourceVisual } from "./resourceVisuals";

// Mirrors the backend default WASTE_IDLE_CPU_PERCENT - the line below which a
// running VM is considered idle.
const IDLE_CPU_THRESHOLD = 5;

function money(value: number | null | undefined) {
  if (!value) return "-";
  return `$${Math.round(Number(value)).toLocaleString()}`;
}

function initials(value: string | null | undefined) {
  if (!value) return "?";
  const local = value.split("@")[0];
  const parts = local.split(/[._-]/).filter(Boolean);
  if (parts.length > 1) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return local.slice(0, 2).toUpperCase();
}

function daysAgo(value: string | null | undefined) {
  if (!value) return "Unknown";
  const days = Math.floor((Date.now() - new Date(value).getTime()) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return `${days}d ago`;
}

const GUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Turns a raw last-caller principal into something a person can read. A bare
 * GUID means a non-human identity (service principal / managed identity) the
 * directory couldn't name - show a friendly label instead of the object id.
 */
function callerDisplay(item: TopologyAttribution): { name: string; sub: string | null } {
  if (item.user_name) {
    const sub = item.user_upn && !GUID_RE.test(item.user_upn) ? item.user_upn : null;
    return { name: item.user_name, sub };
  }
  if (item.user_upn && !GUID_RE.test(item.user_upn)) {
    return { name: item.user_upn, sub: null };
  }
  return { name: "Automation / service identity", sub: null };
}

export default function InsightPanel({
  resource,
  attribution,
  onClose,
  onRefresh,
  refreshing = false,
}: {
  resource: TopologyResource | null;
  attribution: TopologyAttribution | null;
  onClose: () => void;
  onRefresh?: () => void;
  refreshing?: boolean;
}) {
  const open = Boolean(resource || attribution);
  const HeaderIcon = resource ? resourceVisual(resource.resource_type).icon : null;

  return (
    <aside
      className={cn(
        "absolute right-0 top-0 z-20 flex h-full w-full max-w-[390px] flex-col border-l border-white/10 bg-[#0a0a0f]/95 shadow-[-28px_0_80px_rgba(0,0,0,0.45)] backdrop-blur-xl transition-transform duration-300",
        open ? "translate-x-0" : "translate-x-full",
      )}
    >
      <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
        <div className="flex min-w-0 items-center gap-3">
          {HeaderIcon ? (
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.05] text-[#bdf65a]">
              <HeaderIcon className="h-5 w-5" />
            </div>
          ) : null}
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#8bd80b]">
              {resource ? resourceVisual(resource.resource_type).label : "Attribution"}
            </p>
            <h2 className="mt-1 truncate text-base font-semibold text-white">{resource?.name || attribution?.user_name || attribution?.user_upn || "Details"}</h2>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {resource && onRefresh ? (
            <button
              aria-label="Refresh this resource"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-transparent bg-[#8bd80b] text-[#11130c] hover:bg-[#a8f133] disabled:cursor-wait disabled:opacity-60"
              disabled={refreshing}
              onClick={onRefresh}
              title="Re-fetch live data for just this resource"
              type="button"
            >
              <RefreshCw className={cn("h-4 w-4", refreshing && "animate-spin")} />
            </button>
          ) : null}
          <button
            aria-label="Close insight panel"
            className="flex h-9 w-9 items-center justify-center rounded-full border border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/[0.08] hover:text-white"
            onClick={onClose}
            type="button"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-5">
        {resource ? <ResourceDetails resource={resource} /> : null}
        {attribution && !resource ? <AttributionDetails attribution={attribution} /> : null}
      </div>
    </aside>
  );
}

function ConfigRow({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-white/5 py-2 last:border-0">
      <span className="text-xs uppercase tracking-[0.14em] text-slate-500">{label}</span>
      <span className="truncate text-sm font-semibold text-slate-200">{value}</span>
    </div>
  );
}

function daysFromIso(value: string | number | boolean | null | undefined) {
  if (typeof value !== "string") return null;
  const days = Math.floor((Date.now() - new Date(value).getTime()) / 86400000);
  return Number.isFinite(days) ? Math.max(days, 0) : null;
}

function ConfigSection({ resource }: { resource: TopologyResource }) {
  const props = resource.properties || {};
  const type = (resource.resource_type || "").toLowerCase();
  const rows: Array<{ label: string; value: ReactNode }> = [];

  if (type.includes("disks")) {
    if (props.size_gb != null) rows.push({ label: "Size", value: `${props.size_gb} GB` });
    if (props.disk_state != null) rows.push({ label: "State", value: String(props.disk_state) });
    rows.push({ label: "Attached to", value: props.managed_by ? String(props.managed_by).split("/").pop() : "Unattached" });
  } else if (type.includes("publicipaddresses")) {
    rows.push({ label: "Association", value: props.attached ? "Associated" : "Unattached" });
    if (props.sku != null) rows.push({ label: "SKU", value: String(props.sku) });
  } else if (type.includes("snapshots")) {
    if (props.size_gb != null) rows.push({ label: "Size", value: `${props.size_gb} GB` });
    if (props.time_created != null) {
      const age = daysFromIso(props.time_created);
      rows.push({ label: "Created", value: age == null ? String(props.time_created) : `${age}d ago` });
    }
  } else if (type.includes("virtualmachines")) {
    if (props.vm_size != null) rows.push({ label: "Size", value: String(props.vm_size) });
    if (props.os_type != null) rows.push({ label: "OS", value: String(props.os_type) });
    const hb = props.hybrid_benefit ? String(props.hybrid_benefit) : null;
    if (hb === "not_enabled") {
      rows.push({
        label: "Hybrid Benefit",
        value: (
          <span className="rounded border border-amber-400/40 bg-amber-400/10 px-1.5 py-px text-[11px] font-semibold text-amber-300">
            Not enabled — Windows licensing not optimized
          </span>
        ),
      });
    } else if (hb === "enabled") {
      rows.push({
        label: "Hybrid Benefit",
        value: (
          <span className="rounded border border-emerald-400/30 bg-emerald-400/10 px-1.5 py-px text-[11px] font-semibold text-emerald-300">
            Enabled
          </span>
        ),
      });
    } else if (hb === "byos") {
      rows.push({ label: "Licensing", value: "BYOS (bring-your-own Linux subscription)" });
    }
  }

  if (!rows.length) return null;

  return (
    <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5">
      <h3 className="mb-2 text-sm font-semibold text-white">Configuration</h3>
      {rows.map((row) => (
        <ConfigRow key={row.label} label={row.label} value={row.value} />
      ))}
    </section>
  );
}

function CpuTrendChart({ cpu, daysRunning }: { cpu: CpuTrend; daysRunning: number | null }) {
  const data = cpu.series.map((point) => ({
    date: point.date,
    label: point.date.slice(5).replace("-", "/"),
    cpu: point.cpu,
  }));
  if (!data.length) return null;

  const idleDays = cpu.idle_days;
  return (
    <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5">
      <div className="flex items-center justify-between">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <Activity className="h-4 w-4 text-[#bdf65a]" />
          CPU utilization · 30 days
        </h3>
        {idleDays != null ? (
          <span
            className={cn(
              "rounded-full px-2.5 py-1 text-xs font-semibold",
              idleDays >= 7 ? "bg-amber-500/15 text-amber-200" : "bg-white/[0.06] text-slate-300",
            )}
          >
            {idleDays === 0 ? "Active" : `Idle ${idleDays}d`}
          </span>
        ) : null}
      </div>

      <div className="mt-3 grid grid-cols-3 gap-2">
        <Metric label="Avg" value={cpu.avg == null ? "-" : `${cpu.avg.toFixed(1)}%`} />
        <Metric label="Peak" value={cpu.max == null ? "-" : `${cpu.max.toFixed(1)}%`} />
        <Metric label="Running" value={daysRunning == null ? "-" : `${daysRunning}d`} />
      </div>

      <div className="mt-4 h-28 w-full">
        <ResponsiveContainer height="100%" width="100%">
          <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -24 }}>
            <defs>
              <linearGradient id="cpuFill" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="#8bd80b" stopOpacity={0.5} />
                <stop offset="100%" stopColor="#8bd80b" stopOpacity={0} />
              </linearGradient>
            </defs>
            <XAxis
              dataKey="label"
              interval="preserveStartEnd"
              minTickGap={24}
              tick={{ fill: "#64748b", fontSize: 10 }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              domain={[0, (max: number) => Math.max(10, Math.ceil(max))]}
              tick={{ fill: "#64748b", fontSize: 10 }}
              tickLine={false}
              axisLine={false}
              width={28}
              unit="%"
            />
            <Tooltip
              contentStyle={{ background: "#0a0a0f", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12, fontSize: 12 }}
              formatter={(value) => [`${value}%`, "CPU"]}
              labelStyle={{ color: "#94a3b8" }}
            />
            <ReferenceLine
              y={IDLE_CPU_THRESHOLD}
              stroke="#f59e0b"
              strokeDasharray="4 4"
              label={{ value: `idle <${IDLE_CPU_THRESHOLD}%`, fill: "#f59e0b", fontSize: 9, position: "insideTopRight" }}
            />
            <Area dataKey="cpu" fill="url(#cpuFill)" stroke="#8bd80b" strokeWidth={2} type="monotone" />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {idleDays != null && idleDays >= 7 ? (
        <p className="mt-3 text-xs leading-5 text-amber-200/80">
          Powered on but averaging under {IDLE_CPU_THRESHOLD}% CPU for {idleDays} straight day{idleDays === 1 ? "" : "s"}
          {daysRunning != null ? ` (running ${daysRunning} days total)` : ""} — a strong &quot;spun up and forgotten&quot; signal.
        </p>
      ) : null}
    </section>
  );
}

function ResourceDetails({ resource }: { resource: TopologyResource }) {
  const hasWaste = Boolean(resource.waste_signal);
  return (
    <div className="space-y-5">
      <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5">
        <p className="text-sm text-slate-400">{friendlyType(resource.resource_type)}</p>
        <div className="mt-5 grid grid-cols-2 gap-3">
          <Metric label="Spend MTD" value={money(resource.cost_mtd)} />
          <Metric label="Saving" value={money(resource.monthly_saving)} tone={resource.monthly_saving ? "text-[#8bd80b]" : undefined} />
          <Metric label="CPU 30d" value={resource.cpu_avg_30d == null ? "-" : `${resource.cpu_avg_30d.toFixed(1)}%`} icon={<Cpu className="h-4 w-4" />} />
          <Metric label="Power" value={resource.power_state || "Unknown"} icon={<Power className="h-4 w-4" />} />
          <Metric label="Idle" value={resource.days_idle == null ? "-" : `${resource.days_idle}d`} />
          <Metric label="Last active" value={daysAgo(resource.last_active_at)} />
        </div>
      </section>

      {resource.cpu && resource.cpu.series.length ? (
        <CpuTrendChart cpu={resource.cpu} daysRunning={resource.days_running} />
      ) : null}

      <ConfigSection resource={resource} />

      <section
        className={cn(
          "rounded-3xl border p-5",
          hasWaste ? "border-amber-400/30 bg-amber-500/10" : "border-emerald-400/30 bg-emerald-500/10",
        )}
      >
        <div className="flex items-start gap-3">
          {hasWaste ? <AlertTriangle className="mt-0.5 h-5 w-5 text-amber-200" /> : <CheckCircle2 className="mt-0.5 h-5 w-5 text-emerald-200" />}
          <div>
            <p className={cn("text-sm font-semibold", hasWaste ? "text-amber-100" : "text-emerald-100")}>
              {resource.waste_signal ? resource.waste_signal.replace(/_/g, " ") : "No waste signal detected"}
            </p>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              {resource.insight?.insight_text || "ICCC did not generate a waste insight for this resource in the latest topology sync."}
            </p>
          </div>
        </div>
      </section>

      <CostAccountability attribution={resource.attribution} />

      {hasWaste ? (
        <Button className="w-full border-[#8bd80b]/40 bg-[#8bd80b]/10 text-[#d9ff9a] hover:bg-[#8bd80b]/20" type="button" variant="outline">
          <Ticket className="mr-2 h-4 w-4" />
          Raise Ticket
        </Button>
      ) : null}
    </div>
  );
}

function AttributionDetails({ attribution }: { attribution: TopologyAttribution }) {
  return (
    <div className="space-y-4">
      <AttributionCard attribution={attribution} />
      <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 text-sm text-slate-300">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Evidence</p>
        <p className="mt-3">Attribution type: {attribution.attribution_type.replace(/_/g, " ")}</p>
        <p className="mt-2">Role: {attribution.role || "Not returned"}</p>
        <p className="mt-2">Last action: {attribution.last_action_at ? new Date(attribution.last_action_at).toLocaleString() : "Not returned"}</p>
      </section>
    </div>
  );
}

function Metric({ label, value, tone, icon }: { label: string; value: string; tone?: string; icon?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-black/20 p-3">
      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">
        {icon}
        {label}
      </p>
      <p className={cn("mt-2 truncate text-sm font-bold text-white", tone)}>{value}</p>
    </div>
  );
}

/**
 * Lightweight accountability block for cost analysis. The full RBAC list was
 * removed - it was slow to fetch (one Azure call per resource) and almost all
 * subscription-inherited admins, i.e. noise. We keep only the cheap, useful
 * "last changed by" signal (from the Activity Log, captured during idle
 * detection) so a manager knows who to ask about a forgotten resource.
 */
function CostAccountability({ attribution }: { attribution: TopologyAttribution[] }) {
  const lastTouched = useMemo(() => {
    const callers = attribution
      .filter((a) => a.attribution_type === "last_caller" && a.last_action_at)
      .sort((a, b) => new Date(b.last_action_at || 0).getTime() - new Date(a.last_action_at || 0).getTime());
    return callers[0] || null;
  }, [attribution]);

  return (
    <section className="space-y-3">
      <h3 className="text-sm font-semibold text-white">Who to contact</h3>
      {lastTouched ? (
        <div className="flex items-start gap-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-700 text-white">
            <Clock className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">Last changed by</p>
            <p className="mt-0.5 truncate text-sm font-semibold text-white">{callerDisplay(lastTouched).name}</p>
            {callerDisplay(lastTouched).sub ? (
              <p className="truncate text-xs text-slate-500">{callerDisplay(lastTouched).sub}</p>
            ) : null}
            <p className="mt-1 text-xs text-slate-400">{daysAgo(lastTouched.last_action_at)} · Azure Activity Log</p>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-sm text-slate-400">
          No recent change was recorded for this resource in the Activity Log — often itself a sign it&apos;s been left
          untouched.
        </div>
      )}
    </section>
  );
}

function AttributionCard({ attribution }: { attribution: TopologyAttribution }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
      <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-slate-700 text-sm font-bold text-white">
        {attribution.user_upn ? initials(attribution.user_upn) : <UserRound className="h-4 w-4" />}
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold text-white">{attribution.user_name || attribution.user_upn || "Unknown principal"}</p>
        <p className="truncate text-xs text-slate-500">{attribution.user_upn || attribution.attribution_type.replace(/_/g, " ")}</p>
        <p className="mt-1 text-xs text-slate-400">
          {attribution.role || "Role not returned"} - {daysAgo(attribution.last_action_at)}
        </p>
      </div>
    </div>
  );
}
