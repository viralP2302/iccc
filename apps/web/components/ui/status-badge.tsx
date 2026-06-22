import { cn } from "@/lib/utils";

const statusStyles: Record<string, string> = {
  Pending: "border-amber-100 bg-amber-50 text-amber-700",
  Approved: "border-emerald-100 bg-emerald-50 text-emerald-700",
  Rejected: "border-rose-100 bg-rose-50 text-rose-700",
  "In Review": "border-sky-100 bg-sky-50 text-sky-700",
  Draft: "border-slate-200 bg-slate-100 text-slate-600",
  Low: "border-slate-200 bg-slate-100 text-slate-600",
  Medium: "border-amber-100 bg-amber-50 text-amber-700",
  High: "border-orange-100 bg-orange-50 text-orange-700",
  Critical: "border-rose-100 bg-rose-50 text-rose-700",
  Healthy: "border-emerald-100 bg-emerald-50 text-emerald-700",
  Warning: "border-amber-100 bg-amber-50 text-amber-700",
  Severe: "border-rose-100 bg-rose-50 text-rose-700",
  Queued: "border-indigo-100 bg-indigo-50 text-indigo-700",
  Active: "border-emerald-100 bg-emerald-50 text-emerald-700",
  Inactive: "border-slate-200 bg-slate-100 text-slate-600",
  "Inactive Candidate": "border-rose-100 bg-rose-50 text-rose-700",
  "Active or Recent": "border-emerald-100 bg-emerald-50 text-emerald-700",
  "Needs Review": "border-amber-100 bg-amber-50 text-amber-700",
  "Unpriced Assignment": "border-slate-200 bg-slate-100 text-slate-600",
};

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        statusStyles[status] ?? "border-slate-200 bg-slate-100 text-slate-600",
        className,
      )}
    >
      {status}
    </span>
  );
}
