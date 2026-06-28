import { Cpu } from "lucide-react";
import { Handle, Position } from "@xyflow/react";
import type { ReactNode } from "react";

import type { TopologyResource } from "@/lib/api";
import { cn } from "@/lib/utils";

import { friendlyType, resourceVisual } from "../resourceVisuals";

function money(value: number | null | undefined) {
  if (!value) return "-";
  return `$${Math.round(Number(value)).toLocaleString()}`;
}

const WASTE_LABELS: Record<string, string> = {
  idle_running_vm: "Idle (running)",
  orphaned_disk: "Orphaned disk",
  stopped_but_paying: "Stopped cost",
  deallocated_vm: "Deallocated",
  unattached_ip: "Unattached IP",
  old_snapshot: "Old snapshot",
  idle_resource: "Idle",
  idle_vm: "Idle VM",
  cold_storage: "Cold storage",
};

function wasteLabel(value: TopologyResource["waste_signal"]) {
  if (!value) return null;
  return WASTE_LABELS[value] || "Waste";
}

export default function ResourceNode({ data }: { data: { resource: TopologyResource } }) {
  const resource = data.resource;
  const Icon = resourceVisual(resource.resource_type).icon;
  const high = resource.waste_severity === "high";
  const medium = resource.waste_severity === "medium";
  return (
    <div
      className={cn(
        "min-w-[230px] rounded-2xl border bg-[#11131a] px-4 py-3 text-slate-100 shadow-xl transition hover:-translate-y-0.5 hover:shadow-2xl",
        high && "border-red-400/45 bg-red-950/30",
        medium && "border-amber-400/45 bg-amber-950/25",
        !resource.waste_signal && "border-white/10",
      )}
    >
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-slate-500" position={Position.Top} type="target" />
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/[0.06] text-slate-200">
            <Icon className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-bold">{resource.name}</p>
            <p className="truncate text-xs text-slate-500">{friendlyType(resource.resource_type)}</p>
          </div>
        </div>
        {resource.waste_signal ? (
          <span
            className={cn(
              "shrink-0 rounded-full border px-2 py-1 text-[10px] font-bold uppercase tracking-wide",
              high ? "border-red-300/40 bg-red-500/15 text-red-100" : "border-amber-300/40 bg-amber-500/15 text-amber-100",
            )}
          >
            {wasteLabel(resource.waste_signal)}
          </span>
        ) : null}
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-[11px]">
        <Metric label="Cost" value={money(resource.cost_mtd)} />
        <Metric label="CPU" value={resource.cpu_avg_30d == null ? "-" : `${resource.cpu_avg_30d.toFixed(1)}%`} icon={<Cpu className="h-3 w-3" />} />
        <Metric label="Idle" value={resource.days_idle == null ? "-" : `${resource.days_idle}d`} />
      </div>
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-slate-500" position={Position.Bottom} type="source" />
    </div>
  );
}

function Metric({ label, value, icon }: { label: string; value: string; icon?: ReactNode }) {
  return (
    <div className="rounded-xl bg-black/20 p-2">
      <p className="flex items-center gap-1 text-slate-500">
        {icon}
        {label}
      </p>
      <p className="mt-1 truncate font-bold text-slate-100">{value}</p>
    </div>
  );
}
