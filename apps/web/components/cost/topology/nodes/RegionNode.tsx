import { ChevronDown, ChevronRight, Globe2 } from "lucide-react";
import { Handle, Position } from "@xyflow/react";

function money(value: number | null | undefined) {
  if (!value) return "-";
  return `$${Math.round(Number(value)).toLocaleString()}`;
}

export default function RegionNode({
  data,
}: {
  data: {
    label: string;
    cost_mtd: number | null;
    group_count: number;
    resource_count: number;
    collapsed?: boolean;
  };
}) {
  return (
    <div
      className={`min-w-[220px] rounded-2xl border bg-[#161226] px-4 py-3 text-slate-100 shadow-xl transition ${
        data.collapsed ? "border-violet-400/30" : "border-violet-300/60 ring-1 ring-violet-300/25"
      }`}
    >
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-violet-300" position={Position.Top} type="target" />
      <div className="flex items-center gap-2">
        <Globe2 className="h-4 w-4 text-violet-200" />
        <p className="truncate text-sm font-semibold">{data.label}</p>
      </div>
      <div className="mt-3 flex items-center justify-between gap-3 text-xs">
        <span className="truncate text-slate-500">
          {data.group_count} group{data.group_count === 1 ? "" : "s"} · {data.resource_count} resources
        </span>
        <span className="font-semibold text-violet-100">{money(data.cost_mtd)}</span>
      </div>
      <div className="mt-1 flex items-center gap-1 text-xs text-violet-100/80">
        {data.collapsed ? <ChevronRight className="h-3 w-3 text-violet-200" /> : <ChevronDown className="h-3 w-3 text-violet-200" />}
        <span>{data.collapsed ? "click to expand region" : "click to collapse region"}</span>
      </div>
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-violet-300" position={Position.Bottom} type="source" />
    </div>
  );
}
