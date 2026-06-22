import type { StatsCard as StatsCardData } from "@/lib/api";

type Props = {
  card: StatsCardData;
};

export function StatsCard({ card }: Props) {
  return (
    <div className="rounded-[22px] border border-slate-200/90 bg-white/96 p-4 shadow-[0_14px_34px_-28px_rgba(15,23,42,0.18)]">
      <p className="text-sm font-semibold text-slate-950">{card.title}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {card.metrics.map((metric) => (
          <div key={metric.label} className="rounded-2xl border border-slate-200 bg-slate-50/80 px-3 py-2.5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">{metric.label}</p>
            <p className="mt-1.5 text-xl font-semibold text-slate-950">{metric.value}</p>
            {metric.detail ? <p className="mt-1 text-sm text-slate-500">{metric.detail}</p> : null}
          </div>
        ))}
      </div>
    </div>
  );
}
