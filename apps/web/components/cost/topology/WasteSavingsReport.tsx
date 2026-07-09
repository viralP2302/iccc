"use client";

import { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Info, MapPin, PiggyBank, RefreshCw, Trash2 } from "lucide-react";

import { api, type SubscriptionServiceBreakdown, type SubscriptionTopology, type TopologyResource } from "@/lib/api";
import { cn } from "@/lib/utils";

import InsightPanel from "./InsightPanel";
import { resourceVisual } from "./resourceVisuals";

type FlatResource = TopologyResource & { group_name: string };

type Category = {
  signal: string;
  label: string;
  count: number;
  monthly_saving: number;
  resources: FlatResource[];
};

const SIGNAL_LABELS: Record<string, string> = {
  idle_running_vm: "Running but idle VMs (forgotten)",
  orphaned_disk: "Orphaned disks",
  stopped_but_paying: "Stopped VMs (still billing)",
  deallocated_vm: "Long-deallocated VMs",
  unattached_ip: "Unattached public IPs",
  old_snapshot: "Old snapshots",
  idle_resource: "Idle resources",
  idle_vm: "Idle VMs",
  cold_storage: "Cold storage",
};

const ACTION_LABELS: Record<string, string> = {
  delete: "Delete",
  deallocate: "Deallocate",
  move_tier: "Move tier",
  review: "Review",
};

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

function friendlyType(type: string | null | undefined) {
  if (!type) return "-";
  return type.split("/").pop()?.replace(/([A-Z])/g, " $1").trim() || type;
}

function ownerOf(resource: FlatResource) {
  const owner = resource.attribution[0];
  return owner?.user_name || owner?.user_upn || "-";
}

function actionFor(resource: FlatResource) {
  const action = resource.insight?.action || "";
  if (action && ACTION_LABELS[action]) return ACTION_LABELS[action];
  if (resource.waste_signal === "stopped_but_paying" || resource.waste_signal === "idle_running_vm") return "Deallocate";
  if (resource.waste_signal === "idle_resource") return "Review";
  return "Delete";
}

function cpuLabel(value: number | null) {
  if (value == null) return "n/a";
  return `${value.toFixed(1)}%`;
}

function severityDot(severity: string | null) {
  if (severity === "high") return "bg-rose-400";
  if (severity === "medium") return "bg-amber-400";
  return "bg-slate-400";
}

type TypeTally = { type: string; count: number; cost: number };

type RegionGroup = {
  region: string;
  count: number;
  cost: number;
  types: TypeTally[];
  resources: FlatResource[];
};

function tallyTypes(resources: FlatResource[]): TypeTally[] {
  const byType = new Map<string, TypeTally>();
  for (const resource of resources) {
    const type = resource.resource_type || "unknown";
    const entry = byType.get(type) || { type, count: 0, cost: 0 };
    entry.count += 1;
    entry.cost += Number(resource.cost_mtd || 0);
    byType.set(type, entry);
  }
  return [...byType.values()].sort((a, b) => b.cost - a.cost || b.count - a.count);
}

export default function WasteSavingsReport({
  topology,
  onResourceUpdated,
}: {
  topology: SubscriptionTopology;
  onResourceUpdated?: (resource: TopologyResource) => void;
}) {
  const [selected, setSelected] = useState<TopologyResource | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const [refreshingId, setRefreshingId] = useState<string | null>(null);
  const [breakdownOpen, setBreakdownOpen] = useState(false);
  const [breakdown, setBreakdown] = useState<SubscriptionServiceBreakdown | null>(null);
  const [breakdownLoading, setBreakdownLoading] = useState(false);
  const [breakdownError, setBreakdownError] = useState<string | null>(null);

  const loadBreakdown = async (refresh = false) => {
    setBreakdownLoading(true);
    setBreakdownError(null);
    try {
      setBreakdown(await api.getSubscriptionServiceBreakdown(topology.subscription_id, refresh));
    } catch (err) {
      setBreakdownError(err instanceof Error ? err.message : "Failed to load service breakdown.");
    } finally {
      setBreakdownLoading(false);
    }
  };

  const toggleBreakdown = () => {
    const next = !breakdownOpen;
    setBreakdownOpen(next);
    if (next && !breakdown && !breakdownLoading) void loadBreakdown(false);
  };

  const handleRefresh = async () => {
    if (!selected) return;
    setRefreshingId(selected.id);
    try {
      const updated = await api.refreshResource(selected.id);
      setSelected(updated);
      onResourceUpdated?.(updated);
    } catch {
      // Keep the existing panel data if the live refresh fails.
    } finally {
      setRefreshingId(null);
    }
  };

  const { categories, totalSaving, flaggedCount } = useMemo(() => {
    const byCategory = new Map<string, FlatResource[]>();
    for (const group of topology.resource_groups) {
      for (const resource of group.resources) {
        if (!resource.waste_signal) continue;
        const list = byCategory.get(resource.waste_signal) || [];
        list.push({ ...resource, group_name: group.name });
        byCategory.set(resource.waste_signal, list);
      }
    }
    const cats: Category[] = [...byCategory.entries()].map(([signal, resources]) => ({
      signal,
      label: SIGNAL_LABELS[signal] || signal.replace(/_/g, " "),
      count: resources.length,
      monthly_saving: resources.reduce((sum, item) => sum + Number(item.monthly_saving || 0), 0),
      resources: [...resources].sort((a, b) => Number(b.monthly_saving || 0) - Number(a.monthly_saving || 0)),
    }));
    cats.sort((a, b) => b.monthly_saving - a.monthly_saving);
    // Derive from the live resource list so a single-resource refresh updates
    // the headline numbers immediately (the server rollup only refreshes on a
    // full subscription sync).
    const total = cats.reduce((sum, cat) => sum + cat.monthly_saving, 0);
    const flagged = cats.reduce((sum, cat) => sum + cat.count, 0);
    return { categories: cats, totalSaving: total, flaggedCount: flagged };
  }, [topology]);

  const { regions, totalResources, totalCost } = useMemo(() => {
    const byRegion = new Map<string, FlatResource[]>();
    for (const group of topology.resource_groups) {
      for (const resource of group.resources) {
        const region = resource.location || "unknown";
        const list = byRegion.get(region) || [];
        list.push({ ...resource, group_name: group.name });
        byRegion.set(region, list);
      }
    }
    const regionList: RegionGroup[] = [...byRegion.entries()].map(([region, resources]) => ({
      region,
      count: resources.length,
      cost: resources.reduce((sum, item) => sum + Number(item.cost_mtd || 0), 0),
      types: tallyTypes(resources),
      resources: [...resources].sort((a, b) => Number(b.cost_mtd || 0) - Number(a.cost_mtd || 0)),
    }));
    regionList.sort((a, b) => b.cost - a.cost || b.count - a.count);
    return {
      regions: regionList,
      totalResources: regionList.reduce((sum, item) => sum + item.count, 0),
      totalCost: regionList.reduce((sum, item) => sum + item.cost, 0),
    };
  }, [topology]);

  const emptyGroups = topology.empty_resource_groups || [];

  const toggle = (signal: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(signal)) next.delete(signal);
      else next.add(signal);
      return next;
    });
  };

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#07080c]">
      <div className="h-full overflow-y-auto p-5 lg:p-6">
        <div className="grid gap-4 md:grid-cols-3">
          <div className="rounded-3xl border border-[#8bd80b]/30 bg-[#8bd80b]/10 p-5 md:col-span-1">
            <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-[#bdf65a]">
              <PiggyBank className="h-4 w-4" />
              Potential monthly savings
            </p>
            <p className="mt-3 text-4xl font-bold text-white">{money(totalSaving)}</p>
            <p className="mt-1 text-sm text-[#d9ff9a]">~{money(totalSaving * 12)} / year if remediated</p>
          </div>
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Flagged resources</p>
            <p className="mt-3 text-4xl font-bold text-amber-200">{flaggedCount}</p>
            <p className="mt-1 text-sm text-slate-400">of {totalResources} tracked &middot; {money(totalCost)}/mo</p>
          </div>
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Regions &middot; empty groups</p>
            <p className="mt-3 text-4xl font-bold text-slate-200">{regions.length} &middot; {emptyGroups.length}</p>
            <p className="mt-1 text-sm text-slate-400">{regions.length} active region{regions.length === 1 ? "" : "s"}, {emptyGroups.length} empty group{emptyGroups.length === 1 ? "" : "s"}</p>
          </div>
        </div>

        {topology.cost_fetch_status === "throttled" || topology.cost_fetch_status === "stale" ? (
          <div className="mt-5 flex items-start gap-3 rounded-2xl border border-amber-400/25 bg-amber-500/10 px-4 py-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
            <p className="text-sm text-amber-100">
              {topology.cost_fetch_status === "throttled"
                ? "Azure Cost Management rate-limited the last refresh (HTTP 429)."
                : "The last cost refresh couldn't be completed."}{" "}
              Showing the most recent good figures
              {topology.cost_fetched_at ? (
                <> from <span className="font-semibold">{new Date(topology.cost_fetched_at).toLocaleString()}</span></>
              ) : null}
              . They&apos;ll auto-update on the next successful sync — no data was lost.
            </p>
          </div>
        ) : Number(topology.cost_mtd || 0) >= 10 && totalCost < Number(topology.cost_mtd || 0) * 0.5 && totalResources > 0 ? (
          // The cost fetch succeeded (status "ok"). Per-resource costs now use the
          // same basis as the headline (ActualCost / billing-month-to-date), so any
          // remaining gap is genuinely subscription-level spend Azure does not tie to
          // a single resource. Don't guess the cause here - point to the by-service
          // breakdown which shows exactly which services make up the difference.
          <div className="mt-5 flex items-start gap-3 rounded-2xl border border-cyan-400/20 bg-cyan-500/10 px-4 py-3">
            <Info className="mt-0.5 h-5 w-5 shrink-0 text-cyan-300" />
            <p className="text-sm text-cyan-100">
              Of this subscription&apos;s <span className="font-semibold">{money(topology.cost_mtd)}</span> month-to-date spend,{" "}
              <span className="font-semibold">{money(totalCost)}</span> maps to individual resources (below). The remaining{" "}
              <span className="font-semibold">{money(Number(topology.cost_mtd || 0) - totalCost)}</span> is billed at the
              subscription level and isn&apos;t tied to a single resource. Open the breakdown below to see exactly which Azure
              services make up the difference — this is a reconciliation view, not a sync error.
            </p>
          </div>
        ) : null}

        {Number(topology.cost_mtd || 0) > 0 ? (
          <div className="mt-3">
            <button
              className="flex items-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-white/[0.08]"
              onClick={toggleBreakdown}
              type="button"
            >
              {breakdownOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              View spend breakdown by Azure service
            </button>

            {breakdownOpen ? (
              <div className="mt-3 rounded-2xl border border-white/10 bg-white/[0.02] p-4">
                {breakdownLoading ? (
                  <div className="flex items-center gap-2 text-sm text-slate-400">
                    <RefreshCw className="h-4 w-4 animate-spin text-[#8bd80b]" />
                    Querying Azure Cost Management by service…
                  </div>
                ) : breakdownError ? (
                  <div className="flex items-start gap-2 text-sm text-amber-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{breakdownError}</span>
                  </div>
                ) : breakdown ? (
                  <ServiceBreakdown data={breakdown} onRefresh={() => void loadBreakdown(true)} />
                ) : null}
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="mt-5 space-y-3">
          {!flaggedCount ? (
            <div className="flex items-center gap-3 rounded-2xl border border-emerald-400/20 bg-emerald-500/10 px-4 py-3">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-300" />
              <p className="text-sm text-emerald-50">
                No waste detected — no orphaned disks, stopped/idle VMs, unattached IPs, or old snapshots.
                Your inventory is shown below.
              </p>
            </div>
          ) : null}

          {categories.map((category) => {
            const isOpen = expanded.has(category.signal);
            return (
              <section className="overflow-hidden rounded-2xl border border-white/10 bg-white/[0.03]" key={category.signal}>
                <button
                  className="flex w-full items-center gap-3 px-4 py-4 text-left transition hover:bg-white/[0.05]"
                  onClick={() => toggle(category.signal)}
                  type="button"
                >
                  {isOpen ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
                  <span className={cn("h-2.5 w-2.5 rounded-full", severityDot(category.resources[0]?.waste_severity ?? null))} />
                  <span className="flex-1 font-semibold text-slate-100">{category.label}</span>
                  <span className="text-sm text-slate-500">{category.count} resource{category.count === 1 ? "" : "s"}</span>
                  <span className="w-28 text-right font-bold text-[#8bd80b]">{money(category.monthly_saving)}/mo</span>
                </button>

                {isOpen ? (
                  <div className="overflow-x-auto border-t border-white/10">
                    <table className="w-full min-w-[920px] text-left text-sm">
                      <thead>
                        <tr className="text-[11px] uppercase tracking-[0.14em] text-slate-500">
                          <th className="px-4 py-2 font-semibold">Resource</th>
                          <th className="px-4 py-2 font-semibold">Resource group</th>
                          <th className="px-4 py-2 font-semibold">Type</th>
                          <th className="px-4 py-2 text-right font-semibold">Cost MTD</th>
                          <th className="px-4 py-2 text-right font-semibold">Saving/mo</th>
                          <th className="px-4 py-2 text-right font-semibold">
                            <span
                              className="cursor-help border-b border-dotted border-slate-600"
                              title="Average CPU utilization over the last 30 days. 'n/a' means Azure Monitor metrics aren't available - grant the service principal the 'Monitoring Reader' role to enable true CPU utilization."
                            >
                              CPU 30d
                            </span>
                          </th>
                          <th className="px-4 py-2 text-right font-semibold">
                            <span
                              className="cursor-help border-b border-dotted border-slate-600"
                              title="How long this resource has existed and been billing - days since it was created/provisioned."
                            >
                              Running for
                            </span>
                          </th>
                          <th className="px-4 py-2 text-right font-semibold">
                            <span
                              className="cursor-help border-b border-dotted border-slate-600"
                              title="How long this resource has had no activity - days since its last operation or change. For orphaned/never-used resources this equals 'Running for' (unused since the day it was created)."
                            >
                              Idle for
                            </span>
                          </th>
                          <th className="px-4 py-2 font-semibold">Action</th>
                          <th className="px-4 py-2 font-semibold">Owner</th>
                        </tr>
                      </thead>
                      <tbody>
                        {category.resources.map((resource) => (
                          <tr
                            className="cursor-pointer border-t border-white/5 hover:bg-white/[0.04]"
                            key={resource.id}
                            onClick={() => setSelected(resource)}
                          >
                            <td className="max-w-[220px] truncate px-4 py-2.5 font-medium text-slate-100" title={resource.name}>{resource.name}</td>
                            <td className="max-w-[180px] truncate px-4 py-2.5 text-slate-400" title={resource.group_name}>{resource.group_name}</td>
                            <td className="px-4 py-2.5 text-slate-400">{friendlyType(resource.resource_type)}</td>
                            <td className="px-4 py-2.5 text-right text-slate-200">{money(resource.cost_mtd)}</td>
                            <td className="px-4 py-2.5 text-right font-semibold text-[#8bd80b]">{money(resource.monthly_saving)}</td>
                            <td className="px-4 py-2.5 text-right text-slate-400">{cpuLabel(resource.cpu_avg_30d)}</td>
                            <td className="px-4 py-2.5 text-right text-slate-400">{resource.days_running == null ? "-" : `${resource.days_running}d`}</td>
                            <td className="px-4 py-2.5 text-right text-slate-400">{resource.days_idle == null ? "-" : `${resource.days_idle}d`}</td>
                            <td className="px-4 py-2.5">
                              <span className="inline-flex items-center gap-1 rounded-lg border border-rose-400/30 bg-rose-500/10 px-2 py-0.5 text-xs font-semibold text-rose-100">
                                <Trash2 className="h-3 w-3" />
                                {actionFor(resource)}
                              </span>
                            </td>
                            <td className="max-w-[160px] truncate px-4 py-2.5 text-slate-400" title={ownerOf(resource)}>{ownerOf(resource)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </section>
            );
          })}

          <section className="rounded-2xl border border-white/10 bg-white/[0.03]">
            <div className="flex items-center gap-2 px-4 pt-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">
              <MapPin className="h-3.5 w-3.5" />
              Inventory by region
            </div>
            {totalResources ? (
              <div className="space-y-2 p-3">
                {regions.map((region) => {
                  const key = `region:${region.region}`;
                  const isOpen = expanded.has(key);
                  return (
                    <div className="overflow-hidden rounded-xl border border-white/10 bg-white/[0.02]" key={region.region}>
                      <button
                        className="flex w-full items-center gap-3 px-4 py-3 text-left transition hover:bg-white/[0.05]"
                        onClick={() => toggle(key)}
                        type="button"
                      >
                        {isOpen ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
                        <span className="font-semibold text-slate-100">{region.region}</span>
                        <span className="hidden flex-1 flex-wrap gap-1.5 sm:flex">
                          {region.types.slice(0, 4).map((tally) => {
                            const visual = resourceVisual(tally.type);
                            const Icon = visual.icon;
                            return (
                              <span
                                className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[11px] text-slate-300"
                                key={tally.type}
                              >
                                <Icon className="h-3 w-3 text-slate-400" />
                                {visual.label} &times;{tally.count}
                              </span>
                            );
                          })}
                          {region.types.length > 4 ? (
                            <span className="text-[11px] text-slate-500">+{region.types.length - 4} more</span>
                          ) : null}
                        </span>
                        <span className="ml-auto text-sm text-slate-500">{region.count} resource{region.count === 1 ? "" : "s"}</span>
                        <span className="w-24 text-right font-semibold text-slate-200">{money(region.cost)}/mo</span>
                      </button>

                      {isOpen ? (
                        <div className="overflow-x-auto border-t border-white/10">
                          <table className="w-full min-w-[640px] text-left text-sm">
                            <thead>
                              <tr className="text-[11px] uppercase tracking-[0.14em] text-slate-500">
                                <th className="px-4 py-2 font-semibold">Resource</th>
                                <th className="px-4 py-2 font-semibold">Type</th>
                                <th className="px-4 py-2 font-semibold">Resource group</th>
                                <th className="px-4 py-2 text-right font-semibold">Cost MTD</th>
                                <th className="px-4 py-2 text-right font-semibold">
                                  <span
                                    className="cursor-help border-b border-dotted border-slate-600"
                                    title="How long this resource has existed and been billing - days since it was created/provisioned."
                                  >
                                    Running for
                                  </span>
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {region.resources.map((resource) => {
                                const visual = resourceVisual(resource.resource_type);
                                const Icon = visual.icon;
                                return (
                                  <tr
                                    className="cursor-pointer border-t border-white/5 hover:bg-white/[0.04]"
                                    key={resource.id}
                                    onClick={() => setSelected(resource)}
                                  >
                                    <td className="max-w-[240px] truncate px-4 py-2.5 font-medium text-slate-100" title={resource.name}>
                                      <span className="inline-flex items-center gap-2">
                                        <Icon className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                        {resource.name}
                                      </span>
                                    </td>
                                    <td className="px-4 py-2.5 text-slate-400">{visual.label}</td>
                                    <td className="max-w-[180px] truncate px-4 py-2.5 text-slate-400" title={resource.group_name}>{resource.group_name}</td>
                                    <td className="px-4 py-2.5 text-right text-slate-200">{money(resource.cost_mtd)}</td>
                                    <td className="px-4 py-2.5 text-right text-slate-400">{resource.days_running == null ? "-" : `${resource.days_running}d`}</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="m-3 rounded-xl border border-amber-400/20 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
                No resources returned for this subscription. The sync may lack <span className="font-semibold">Reader</span> access,
                or the latest topology sync hasn&apos;t completed yet.
              </div>
            )}
          </section>

          {emptyGroups.length ? (
            <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-slate-200">
                <AlertTriangle className="h-4 w-4 text-slate-400" />
                Empty resource groups ({emptyGroups.length})
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {emptyGroups.map((name) => (
                  <span className="rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-xs text-slate-300" key={name}>
                    {name}
                  </span>
                ))}
              </div>
            </section>
          ) : null}
        </div>

        <p className="mt-4 text-xs leading-5 text-slate-600">
          CPU shown as <span className="font-semibold text-slate-500">n/a</span> means Azure Monitor metrics are unavailable
          (grant the service principal <span className="font-semibold text-slate-500">Monitoring Reader</span> to enable true
          utilization). Until then, forgotten running VMs are detected from power state and activity-log idleness.
        </p>
      </div>

      <InsightPanel
        attribution={null}
        onClose={() => setSelected(null)}
        onRefresh={handleRefresh}
        refreshing={refreshingId === selected?.id}
        resource={selected}
      />
    </div>
  );
}

function chargeTone(label: string) {
  return label.toLowerCase() === "usage"
    ? { bar: "bg-[#8bd80b]/70", text: "text-[#a8f133]" }
    : { bar: "bg-amber-400/70", text: "text-amber-300" };
}

// Flag the meters worth a second look: pre-purchased capacity (reservations /
// commitment tiers / savings plans) and GPU SKUs — the biggest, most optimizable
// line items. Returns a small badge spec, or null for ordinary meters.
function meterBadge(meter: string): { label: string; className: string } | null {
  const m = meter.toLowerCase();
  if (/reservation|commitment tier|savings plan|reserved|prepurchase|pre-purchase/.test(m)) {
    return { label: "Reservation", className: "border-amber-400/40 bg-amber-400/10 text-amber-300" };
  }
  if (/\b(h100|h200|a100|v100|t4|a10|mi300|gpu)\b/.test(m)) {
    return { label: "GPU", className: "border-violet-400/40 bg-violet-400/10 text-violet-200" };
  }
  return null;
}

function ServiceBreakdown({ data, onRefresh }: { data: SubscriptionServiceBreakdown; onRefresh: () => void }) {
  const [openServices, setOpenServices] = useState<Set<string>>(new Set());
  const toggleService = (name: string) =>
    setOpenServices((prev) => {
      const next = new Set(prev);
      if (next.has(name)) {
        next.delete(name);
      } else {
        next.add(name);
      }
      return next;
    });

  const liveServicesTotal = data.total_usd || data.services.reduce((sum, item) => sum + item.cost_usd, 0);
  // Reconcile against the SAME cached headline shown in the header + banner so
  // the user never sees two competing "totals". The per-service bars are a fresh
  // live pull, so their sum can drift from the cached headline by recent accrual.
  const headline = data.headline_cost_usd ?? liveServicesTotal;
  const maxCost = data.services.reduce((max, item) => Math.max(max, item.cost_usd), 0) || 1;
  const notAttributed = Math.max(0, headline - data.resource_mapped_usd);
  const liveDrift = Math.abs(liveServicesTotal - headline);

  const chargeTypes = data.charge_types ?? [];
  const chargeTotal = chargeTypes.reduce((sum, item) => sum + item.cost_usd, 0);
  const purchaseTotal = chargeTypes
    .filter((item) => item.charge_type.toLowerCase() !== "usage")
    .reduce((sum, item) => sum + item.cost_usd, 0);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-slate-400">
          Total billed <span className="font-semibold text-white">{money(headline)}</span> · maps to resources{" "}
          <span className="font-semibold text-white">{money(data.resource_mapped_usd)}</span> · not resource-attributed{" "}
          <span className="font-semibold text-cyan-200">{money(notAttributed)}</span>
        </div>
        <button
          className="flex items-center gap-1.5 rounded-lg border border-transparent bg-[#8bd80b] px-2.5 py-1 text-[11px] font-semibold text-[#11130c] hover:bg-[#a8f133]"
          onClick={onRefresh}
          type="button"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {data.throttled ? (
        <p className="text-[11px] text-amber-200">Showing cached figures — Azure Cost Management throttled the live request.</p>
      ) : null}

      {liveDrift >= 1 ? (
        <p className="text-[11px] text-slate-500">
          Per-service figures are a live snapshot totalling <span className="font-semibold text-slate-300">{money(liveServicesTotal)}</span>
          {liveServicesTotal > headline ? " (slightly above" : " (slightly below"} the last-synced headline by{" "}
          <span className="font-semibold text-slate-300">{money(liveDrift)}</span> — spend accrued since the last sync. Sync to align.
        </p>
      ) : null}

      {chargeTypes.length > 0 && chargeTotal > 0 ? (
        <div className="rounded-lg border border-white/[0.06] bg-white/[0.02] p-3">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[11px]">
            <span className="font-medium text-slate-300">Usage vs purchases</span>
            {purchaseTotal > 0 ? (
              <span className="text-amber-300">
                {money(purchaseTotal)} in reservations / purchases — billed up-front, no resource ID
              </span>
            ) : (
              <span className="text-slate-500">All consumption — no reservation purchases this period</span>
            )}
          </div>
          <div className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-white/[0.06]">
            {chargeTypes.map((item) => (
              <div
                className={cn("h-full", chargeTone(item.charge_type).bar)}
                key={item.charge_type}
                style={{ width: `${(item.cost_usd / chargeTotal) * 100}%` }}
                title={`${item.charge_type}: ${money(item.cost_usd)}`}
              />
            ))}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px]">
            {chargeTypes.map((item) => (
              <span className="flex items-center gap-1.5" key={item.charge_type}>
                <span className={cn("inline-block h-2 w-2 rounded-full", chargeTone(item.charge_type).bar)} />
                <span className="text-slate-400">{item.charge_type}</span>
                <span className={cn("font-semibold", chargeTone(item.charge_type).text)}>{money(item.cost_usd)}</span>
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {data.services.length === 0 ? (
        <p className="text-sm text-slate-400">No service-level costs returned for this period.</p>
      ) : (
        <div className="space-y-1.5">
          {data.services.map((service) => {
            const meters = service.meters ?? [];
            const hasMeters = meters.length > 0;
            const isOpen = openServices.has(service.service_name);
            const maxMeter = meters.reduce((max, item) => Math.max(max, item.cost_usd), 0) || 1;
            return (
              <div key={service.service_name}>
                <button
                  className={cn(
                    "flex w-full items-center gap-3 rounded-md px-1 py-0.5 text-left",
                    hasMeters ? "cursor-pointer hover:bg-white/[0.03]" : "cursor-default",
                  )}
                  disabled={!hasMeters}
                  onClick={() => hasMeters && toggleService(service.service_name)}
                  type="button"
                >
                  <span className="flex w-52 shrink-0 items-center gap-1 text-xs text-slate-300">
                    {hasMeters ? (
                      isOpen ? (
                        <ChevronDown className="h-3 w-3 shrink-0 text-slate-500" />
                      ) : (
                        <ChevronRight className="h-3 w-3 shrink-0 text-slate-500" />
                      )
                    ) : (
                      <span className="w-3 shrink-0" />
                    )}
                    <span className="truncate" title={service.service_name}>
                      {service.service_name}
                    </span>
                  </span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                    <div
                      className="h-full rounded-full bg-[#8bd80b]/70"
                      style={{ width: `${Math.max(3, (service.cost_usd / maxCost) * 100)}%` }}
                    />
                  </div>
                  <span className="w-20 shrink-0 text-right text-xs font-semibold text-slate-200">{money(service.cost_usd)}</span>
                  <span className="w-12 shrink-0 text-right text-[11px] text-slate-500">
                    {liveServicesTotal ? Math.round((service.cost_usd / liveServicesTotal) * 100) : 0}%
                  </span>
                </button>
                {isOpen && hasMeters ? (
                  <div className="mb-1 ml-4 space-y-1 border-l border-white/[0.06] pl-3 pt-1">
                    {meters.map((meter) => {
                      const badge = meterBadge(meter.meter);
                      return (
                      <div className="flex items-center gap-3" key={meter.meter}>
                        <span className="flex w-44 shrink-0 items-center gap-1.5 text-[11px] text-slate-400">
                          <span className="truncate" title={meter.meter}>
                            {meter.meter}
                          </span>
                          {badge ? (
                            <span className={cn("shrink-0 rounded border px-1 py-px text-[9px] font-semibold uppercase tracking-wide", badge.className)}>
                              {badge.label}
                            </span>
                          ) : null}
                        </span>
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.04]">
                          <div
                            className="h-full rounded-full bg-cyan-400/50"
                            style={{ width: `${Math.max(3, (meter.cost_usd / maxMeter) * 100)}%` }}
                          />
                        </div>
                        <span className="w-20 shrink-0 text-right text-[11px] font-medium text-slate-300">{money(meter.cost_usd)}</span>
                      </div>
                      );
                    })}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      <p className="text-[11px] leading-5 text-slate-500">
        ActualCost, billing month-to-date — the same basis as the headline spend and the resource tables. Expand a service
        to see its meters (the specific SKUs driving the cost). Some charges (reservations / savings plans, Microsoft
        Defender for Cloud, networking, Marketplace, support) are billed at the subscription level with no specific
        resource, so they show here but not against an individual resource.
      </p>
    </div>
  );
}
