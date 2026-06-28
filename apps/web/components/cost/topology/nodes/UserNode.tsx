import { AlertCircle, UserRound } from "lucide-react";
import { Handle, Position } from "@xyflow/react";

import type { TopologyAttribution } from "@/lib/api";

function initials(value: string | null | undefined) {
  if (!value) return "?";
  const local = value.split("@")[0];
  const parts = local.split(/[._-]/).filter(Boolean);
  if (parts.length > 1) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return local.slice(0, 2).toUpperCase();
}

function lastSeen(value: string | null | undefined) {
  if (!value) return "No activity";
  const days = Math.floor((Date.now() - new Date(value).getTime()) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return `${days}d ago`;
}

export default function UserNode({ data }: { data: { attribution: TopologyAttribution | null } }) {
  const attribution = data.attribution;

  if (!attribution || !attribution.user_upn) {
    return (
      <div className="min-w-[190px] rounded-2xl border border-dashed border-red-300/30 bg-red-950/20 px-4 py-3 text-red-100 shadow-xl">
        <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-red-300" position={Position.Top} type="target" />
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4" />
          <p className="text-sm font-semibold">No owner found</p>
        </div>
        <p className="mt-1 text-xs text-red-200/70">Review access attribution</p>
      </div>
    );
  }

  return (
    <div className="min-w-[190px] rounded-2xl border border-white/10 bg-[#151821] px-4 py-3 text-slate-100 shadow-xl transition hover:border-slate-500/50">
      <Handle className="!h-3 !w-3 !border-[#0a0a0f] !bg-slate-400" position={Position.Top} type="target" />
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-700 text-xs font-bold text-white">
          {attribution.user_upn ? initials(attribution.user_upn) : <UserRound className="h-4 w-4" />}
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">{attribution.user_name || attribution.user_upn}</p>
          <p className="truncate text-xs text-slate-500">{attribution.role || attribution.attribution_type.replace(/_/g, " ")}</p>
        </div>
      </div>
      <p className="mt-2 text-xs text-slate-500">{lastSeen(attribution.last_action_at)}</p>
    </div>
  );
}
