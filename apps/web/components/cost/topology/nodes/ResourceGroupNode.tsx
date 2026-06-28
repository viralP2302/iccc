import { ChevronDown, ChevronRight, Layers3 } from "lucide-react";
import { Handle, Position } from "@xyflow/react";

function money(value: number | null | undefined) {
  if (!value) return "-";
  return `$${Math.round(Number(value)).toLocaleString()}`;
}

export default function ResourceGroupNode({
  data,
}: {
  data: { label: string; location: string | null; cost_mtd: number | null; resource_count: number; expanded?: boolean; hidden_count?: number };
}) {
  const hasResources = data.resource_count > 0;
  return (
    <div
      className={`min-w-[210px] rounded-2xl border bg-[#101621] px-4 py-3 text-slate-100 shadow-xl transition ${
        data.expanded ? "border-cyan-300/60 ring-1 ring-cyan-300/30" : "border-cyan-400/25"
      }`}
    >
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-cyan-300" position={Position.Top} type="target" />
      <div className="flex items-center gap-2">
        <Layers3 className="h-4 w-4 text-cyan-200" />
        <p className="truncate text-sm font-semibold">{data.label}</p>
      </div>
      <div className="mt-3 flex items-center justify-between gap-3 text-xs">
        <span className="truncate text-slate-500">{data.location || "Region unknown"}</span>
        <span className="font-semibold text-cyan-100">{money(data.cost_mtd)}</span>
      </div>
      <div className="mt-1 flex items-center gap-1 text-xs text-slate-500">
        {hasResources ? (
          data.expanded ? <ChevronDown className="h-3 w-3 text-cyan-200" /> : <ChevronRight className="h-3 w-3 text-cyan-200" />
        ) : null}
        <span className={hasResources ? "text-cyan-100/80" : ""}>
          {data.resource_count} resources{hasResources ? (data.expanded ? " · click to collapse" : " · click to expand") : ""}
        </span>
      </div>
      {data.expanded && data.hidden_count ? (
        <p className="mt-1 text-[11px] text-amber-200/80">Showing top {Math.max(data.resource_count - data.hidden_count, 0)} · {data.hidden_count} more by cost</p>
      ) : null}
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-cyan-300" position={Position.Bottom} type="source" />
    </div>
  );
}
