import { Cloud } from "lucide-react";
import { Handle, Position } from "@xyflow/react";

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

export default function SubscriptionNode({ data }: { data: { label: string; cost_mtd: number | null; cost_forecast_eom: number | null; group_count: number } }) {
  return (
    <div className="min-w-[260px] rounded-3xl border border-[#8bd80b]/40 bg-[#111a0d] px-5 py-4 text-white shadow-[0_20px_60px_rgba(139,216,11,0.14)]">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[#8bd80b] text-[#11130c]">
          <Cloud className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-bold">{data.label}</p>
          <p className="text-xs text-[#bff36c]">{data.group_count} resource groups</p>
        </div>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
        <div className="rounded-xl bg-black/20 p-2">
          <p className="text-slate-400">MTD</p>
          <p className="font-bold">{money(data.cost_mtd)}</p>
        </div>
        <div className="rounded-xl bg-black/20 p-2">
          <p className="text-slate-400">Forecast</p>
          <p className="font-bold text-amber-100">{data.cost_forecast_eom ? money(data.cost_forecast_eom) : "-"}</p>
        </div>
      </div>
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-[#8bd80b]" position={Position.Bottom} type="source" />
    </div>
  );
}
