"use client";

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Cpu, Info, MapPin, PiggyBank, RefreshCw, ServerCog, ShieldAlert, Zap } from "lucide-react";

import { api, type GpuInventory, type GpuInventoryItem } from "@/lib/api";

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

// Pull a friendly accelerator name out of the Azure VM size, e.g.
// "Standard_NC80adis_H100_v5" -> "H100". Falls back to the N-series family.
function acceleratorOf(vmSize: string | null): string | null {
  if (!vmSize) return null;
  const m = vmSize.toUpperCase().match(/\b(H100|H200|A100|V100|A10|T4|MI300|K80|P100|P40|M60)\b/);
  if (m) return m[1];
  const fam = vmSize.toUpperCase().match(/STANDARD_(N[CDVG])/);
  return fam ? `${fam[1]}-series` : null;
}

/**
 * Org-wide GPU (N-series VM) inventory. Answers the manager's question:
 * which GPU is running, under which subscription, in which region, and what it
 * costs — with idle/stopped GPUs flagged as the top waste signal. Reuses
 * already-synced resource data (no live Azure call).
 */
export default function GpuInventoryView() {
  const [data, setData] = useState<GpuInventory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setError(null);
    api
      .getGpuInventory()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load GPU inventory."))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center">
        <div className="flex items-center gap-3 text-sm text-slate-400">
          <RefreshCw className="h-5 w-5 animate-spin text-[#8bd80b]" />
          Scanning every subscription for GPU (N-series) virtual machines…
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

  if (!data || data.gpu_vm_count === 0) {
    return (
      <div className="flex h-64 items-center justify-center px-6">
        <div className="max-w-lg rounded-2xl border border-white/10 bg-white/[0.04] p-8 text-center">
          <Cpu className="mx-auto h-10 w-10 text-slate-500" />
          <h3 className="mt-4 text-lg font-semibold text-white">No GPU VMs found yet</h3>
          <p className="mt-2 text-sm text-slate-400">
            No GPU (N-series) virtual machines were found in the synced subscriptions. GPU VMs only appear after a
            topology sync runs on the subscription that owns them. If you expect GPU here (e.g. the GPU Cluster
            subscription), run a sync on it and refresh.
          </p>
          <button
            className="mt-4 inline-flex items-center gap-1 rounded-lg bg-[#8bd80b] px-3 py-1.5 text-xs font-semibold text-[#11130c] hover:bg-[#a8f133]"
            onClick={load}
            type="button"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>
    );
  }

  const meter = data.meter_spend && data.meter_spend.available ? data.meter_spend : null;
  const headlineTotal = meter ? meter.true_total_usd : data.total_cost_usd;
  const unattributed = meter ? meter.unattributed_usd : 0;
  // Prefer the meter-based per-subscription spend (captures reservations / AKS /
  // ML); fall back to the VM-only rollup when meter data isn't available.
  const bySubscription = meter && meter.by_subscription.length ? meter.by_subscription : data.by_subscription;

  return (
    <div className="space-y-6">
      {/* Scope note */}
      <div className="flex items-start gap-3 rounded-2xl border border-violet-400/20 bg-violet-500/[0.06] p-4">
        <Info className="mt-0.5 h-5 w-5 shrink-0 text-violet-300" />
        <div className="text-sm leading-6 text-slate-300">
          <p className="font-semibold text-violet-200">GPU is provisioned as N-series VMs</p>
          <p className="mt-1">
            In Azure, GPU is attached to compute — almost always an <strong>N-series VM</strong> (NC / ND / NV). The
            table below is every GPU VM we can pinpoint (region, SKU, cost). The headline <strong>True GPU spend</strong>{" "}
            comes from cost meters, so it also includes GPU that isn&apos;t a standalone VM — reservations, AKS node
            pools and Azure ML compute. PaaS GPU (e.g. Azure OpenAI) bills by usage and appears under service spend.
          </p>
        </div>
      </div>

      {/* Hero */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <HeroCard
          icon={<Zap className="h-4 w-4" />}
          label={meter ? "True GPU spend / mo" : "GPU VM spend / mo"}
          value={money(headlineTotal)}
          tone="white"
          sub={meter ? "incl. reservations / AKS / ML" : "from synced VMs only"}
        />
        <HeroCard icon={<ServerCog className="h-4 w-4" />} label="GPU VMs (pinpointed)" value={`${data.running_count}/${data.gpu_vm_count} running`} tone="white" sub={money(data.total_cost_usd)} />
        <HeroCard
          icon={<PiggyBank className="h-4 w-4" />}
          label="Idle GPU spend / mo"
          value={money(data.idle_cost_usd)}
          tone={data.idle_cost_usd > 0 ? "amber" : "lime"}
          sub={`${data.idle_count} flagged`}
        />
        <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
          <p className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
            Data
            <button
              className="flex items-center gap-1 rounded-lg bg-[#8bd80b] px-2 py-1 text-[10px] font-semibold text-[#11130c] hover:bg-[#a8f133]"
              onClick={load}
              type="button"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh
            </button>
          </p>
          <p className="mt-2 text-xs text-slate-400">Inventory: last topology sync · Spend: live meters</p>
        </div>
      </div>

      {/* Reconciliation: explain the gap between true spend and pinpointed VMs */}
      {meter && unattributed > 0 ? (
        <div className="flex items-start gap-3 rounded-2xl border border-cyan-400/20 bg-cyan-500/[0.06] p-4">
          <Info className="mt-0.5 h-5 w-5 shrink-0 text-cyan-300" />
          <div className="text-sm leading-6 text-slate-300">
            <p className="font-semibold text-cyan-200">
              {money(headlineTotal)}/mo total GPU — {money(data.total_cost_usd)} on the {data.gpu_vm_count} VM
              {data.gpu_vm_count === 1 ? "" : "s"} below, {money(unattributed)} not tied to a standalone VM
            </p>
            <p className="mt-1">
              The unattributed {money(unattributed)}/mo is GPU bought as <strong>reservations / savings plans</strong> or
              run via <strong>AKS / Azure ML</strong> (scale sets, not individual VMs). It&apos;s real GPU spend — it
              just doesn&apos;t map to one VM resource. Sync the owning subscriptions to pinpoint more of it as VMs.
            </p>
          </div>
        </div>
      ) : null}

      {/* Idle call-out */}
      {data.idle_count > 0 ? (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-400/30 bg-amber-400/[0.06] p-4">
          <Zap className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
          <div className="text-sm text-amber-100/90">
            <p className="font-semibold text-amber-200">
              {data.idle_count} GPU VM{data.idle_count === 1 ? "" : "s"} look idle or stopped — ~{money(data.idle_cost_usd)}/mo
            </p>
            <p className="mt-1 leading-6">
              Idle or stopped-but-allocated GPUs are the single most expensive waste in an Azure estate. Deallocate them
              (not just stop) to halt compute billing, or right-size to a smaller SKU.
            </p>
          </div>
        </div>
      ) : null}

      {/* Breakdown chips */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <BreakdownCard icon={<MapPin className="h-4 w-4" />} title="By region (pinpointed VMs)" rows={data.by_region.map((r) => ({ label: r.region, value: money(r.cost_usd) }))} />
        <BreakdownCard
          icon={<ServerCog className="h-4 w-4" />}
          title={meter ? "By subscription (true GPU spend)" : "By subscription (VMs)"}
          rows={bySubscription.map((s) => ({ label: s.subscription, value: money(s.cost_usd) }))}
        />
      </div>

      {/* Auditable list of the exact meters counted toward "True GPU spend" */}
      {meter && meter.by_meter.length ? (
        <details className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
          <summary className="cursor-pointer text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">
            GPU meters counted ({meter.by_meter.length}) — click to audit
          </summary>
          <div className="mt-3 space-y-1.5">
            {meter.by_meter.map((m) => (
              <div className="flex items-center justify-between text-sm" key={m.meter}>
                <span className="truncate font-mono text-xs text-slate-300" title={m.meter}>
                  {m.meter}
                </span>
                <span className="ml-3 shrink-0 font-semibold text-white">{money(m.cost_usd)}</span>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[11px] leading-5 text-slate-500">
            These are the exact billing meters matched as GPU (accelerator or N-series SKU in the meter name). If a GPU
            reservation is billed under a generic meter name without a SKU, it won&apos;t appear here — verify against the
            Azure portal.
          </p>
        </details>
      ) : null}

      {/* Inventory table */}
      <div className="overflow-hidden rounded-2xl border border-white/10">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-white/[0.04] text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-3">GPU VM</th>
              <th className="px-4 py-3">Subscription</th>
              <th className="px-4 py-3">Region</th>
              <th className="px-4 py-3">SKU</th>
              <th className="px-4 py-3">State</th>
              <th className="px-4 py-3 text-right">$/mo</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.06]">
            {data.items.map((item) => (
              <GpuRow item={item} key={item.resource_id} />
            ))}
          </tbody>
        </table>
      </div>

      <p className="px-1 text-[11px] leading-5 text-slate-500">
        GPU VMs are detected by Azure VM size (N-series). &quot;Idle&quot; uses 30-day average CPU and power state as a
        proxy — verify GPU utilization in Azure Monitor before deallocating.
      </p>
    </div>
  );
}

function GpuRow({ item }: { item: GpuInventoryItem }) {
  const accel = acceleratorOf(item.vm_size);
  return (
    <tr className="text-slate-200 hover:bg-white/[0.02]">
      <td className="px-4 py-3">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 shrink-0 text-violet-300" />
          <span className="truncate font-medium" title={item.name}>
            {item.name}
          </span>
          {accel ? (
            <span className="rounded-full border border-violet-400/40 bg-violet-400/10 px-2 py-0.5 text-[10px] font-semibold text-violet-200">
              {accel}
            </span>
          ) : null}
        </div>
      </td>
      <td className="px-4 py-3 text-slate-300">{item.subscription_name}</td>
      <td className="px-4 py-3 text-slate-300">{item.location || "—"}</td>
      <td className="px-4 py-3 font-mono text-xs text-slate-400">{item.vm_size || "—"}</td>
      <td className="px-4 py-3">
        {item.is_idle ? (
          <span className="inline-flex items-center rounded-full border border-amber-400/40 bg-amber-400/10 px-2 py-0.5 text-[11px] font-semibold text-amber-200" title={item.idle_reason || undefined}>
            {item.idle_reason || "Idle"}
          </span>
        ) : item.is_running ? (
          <span className="inline-flex items-center rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
            Running{item.cpu_avg_30d != null ? ` · ${Math.round(item.cpu_avg_30d)}% CPU` : ""}
          </span>
        ) : (
          <span className="inline-flex items-center rounded-full border border-slate-400/20 bg-slate-400/10 px-2 py-0.5 text-[11px] font-semibold text-slate-300" title={item.idle_reason || undefined}>
            {item.power_state || "Unknown"}
          </span>
        )}
      </td>
      <td className="px-4 py-3 text-right font-semibold text-white">{money(item.cost_mtd)}</td>
    </tr>
  );
}

function HeroCard({ icon, label, value, tone, sub }: { icon: ReactNode; label: string; value: string; tone: "white" | "lime" | "amber"; sub?: string }) {
  const toneClass = tone === "lime" ? "text-[#a8f133]" : tone === "amber" ? "text-amber-300" : "text-white";
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
      <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
        {icon}
        {label}
      </p>
      <p className={`mt-2 text-2xl font-bold ${toneClass}`}>{value}</p>
      {sub ? <p className="mt-0.5 text-[11px] text-slate-500">{sub}</p> : null}
    </div>
  );
}

function BreakdownCard({ icon, title, rows }: { icon: ReactNode; title: string; rows: Array<{ label: string; value: string }> }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      <p className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
        {icon}
        {title}
      </p>
      <div className="space-y-2">
        {rows.map((row) => (
          <div className="flex items-center justify-between text-sm" key={row.label}>
            <span className="truncate text-slate-300" title={row.label}>
              {row.label}
            </span>
            <span className="ml-3 shrink-0 font-semibold text-white">{row.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
