import { Activity, AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";

type WasteFilter = "all" | "high" | "medium" | "healthy";

const FILTERS: Array<{
  key: WasteFilter;
  label: string;
  tone: string;
  icon: typeof Activity;
}> = [
  { key: "all", label: "All resources", tone: "border-white/10 bg-white/[0.05] text-slate-200", icon: Activity },
  { key: "high", label: "High waste", tone: "border-red-400/30 bg-red-500/15 text-red-100", icon: ShieldAlert },
  { key: "medium", label: "Medium", tone: "border-amber-400/30 bg-amber-500/15 text-amber-100", icon: AlertTriangle },
  { key: "healthy", label: "Healthy", tone: "border-emerald-400/30 bg-emerald-500/15 text-emerald-100", icon: CheckCircle2 },
];

export default function WasteFilterBar({
  counts,
  active,
  onChange,
}: {
  counts: { high: number; medium: number; healthy: number; total: number };
  active: WasteFilter;
  onChange: (filter: WasteFilter) => void;
}) {
  const valueFor = (key: WasteFilter) => {
    if (key === "high") return counts.high;
    if (key === "medium") return counts.medium;
    if (key === "healthy") return counts.healthy;
    return counts.total;
  };

  return (
    <div className="flex flex-wrap gap-2 rounded-2xl border border-white/10 bg-[#11131a]/90 p-2 shadow-2xl backdrop-blur">
      {FILTERS.map((filter) => {
        const Icon = filter.icon;
        const selected = active === filter.key;
        return (
          <button
            className={[
              "flex h-10 items-center gap-2 rounded-xl border px-3 text-xs font-semibold transition",
              selected ? filter.tone : "border-white/10 bg-transparent text-slate-500 hover:bg-white/[0.06] hover:text-slate-200",
            ].join(" ")}
            key={filter.key}
            onClick={() => onChange(filter.key)}
            type="button"
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{filter.label}</span>
            <span className="rounded-full bg-black/25 px-2 py-0.5 tabular-nums">{valueFor(filter.key)}</span>
          </button>
        );
      })}
    </div>
  );
}
