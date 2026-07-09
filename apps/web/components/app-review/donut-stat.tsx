"use client";

import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";

import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export type DonutSegment = {
  label: string;
  value: number;
  color: string;
};

// Theme-aligned palette (lime/olive primary, plus status colors).
export const DONUT_COLORS = {
  primary: "#8bd80b",
  olive: "#2f4700",
  slate: "#cbd5e1",
  emerald: "#10b981",
  amber: "#f59e0b",
  rose: "#f43f5e",
  sky: "#0ea5e9",
  violet: "#8b5cf6",
} as const;

export function DonutStat({
  title,
  centerValue,
  centerCaption,
  segments,
  footnote,
}: {
  title: string;
  centerValue: string | number;
  centerCaption?: string;
  segments: DonutSegment[];
  footnote?: string;
}) {
  const total = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0);
  // recharts needs a non-empty dataset; show a neutral ring when there is no data.
  const data = total > 0 ? segments.filter((s) => s.value > 0) : [{ label: "None", value: 1, color: DONUT_COLORS.slate }];

  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">{title}</p>
        <div className="mt-2 flex items-center gap-4">
          <div className="relative h-[92px] w-[92px] shrink-0">
            <ResponsiveContainer height="100%" width="100%">
              <PieChart>
                <Pie
                  data={data}
                  dataKey="value"
                  nameKey="label"
                  cx="50%"
                  cy="50%"
                  innerRadius={30}
                  outerRadius={44}
                  paddingAngle={total > 0 ? 2 : 0}
                  stroke="none"
                  isAnimationActive={false}
                >
                  {data.map((entry, index) => (
                    <Cell key={`${entry.label}-${index}`} fill={entry.color} />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-xl font-semibold leading-none text-slate-950">{centerValue}</span>
              {centerCaption ? <span className="mt-0.5 text-[10px] text-slate-400">{centerCaption}</span> : null}
            </div>
          </div>
          <ul className="flex-1 space-y-1">
            {segments.map((segment) => (
              <li key={segment.label} className="flex items-center justify-between gap-2 text-xs">
                <span className="inline-flex items-center gap-1.5 text-slate-600">
                  <span className={cn("h-2.5 w-2.5 rounded-full")} style={{ backgroundColor: segment.color }} />
                  {segment.label}
                </span>
                <span className="font-semibold tabular-nums text-slate-800">{segment.value}</span>
              </li>
            ))}
          </ul>
        </div>
        {footnote ? <p className="mt-3 text-[11px] text-slate-400">{footnote}</p> : null}
      </CardContent>
    </Card>
  );
}
