import { RefreshCw } from "lucide-react";

// Rendered instantly by Next.js during the route transition into the Cost &
// Waste Report (before the page component mounts and its own data loads), so a
// click on "View Cost Report" gives immediate feedback instead of a silent lag.
export default function TopologyLoading() {
  return (
    <div className="min-h-[calc(100vh-4rem)] overflow-hidden rounded-3xl bg-[#07080c] text-slate-100 shadow-[0_30px_120px_rgba(0,0,0,0.34)]">
      <header className="flex items-center justify-between gap-4 border-b border-white/10 bg-[#0a0a0f]/95 px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="h-8 w-32 animate-pulse rounded-lg bg-white/[0.06]" />
          <div className="hidden h-8 w-px bg-white/10 sm:block" />
          <div className="space-y-2">
            <div className="h-3 w-40 animate-pulse rounded bg-white/[0.06]" />
            <div className="h-5 w-56 animate-pulse rounded bg-white/[0.06]" />
          </div>
        </div>
        <div className="hidden gap-3 sm:flex">
          <div className="h-10 w-24 animate-pulse rounded-2xl bg-white/[0.06]" />
          <div className="h-10 w-24 animate-pulse rounded-2xl bg-white/[0.06]" />
        </div>
      </header>

      <div className="flex h-[calc(100vh-9rem)] min-h-[680px] items-center justify-center px-6">
        <div className="flex max-w-md flex-col items-center gap-3 rounded-3xl border border-white/10 bg-white/[0.04] p-8 text-center shadow-2xl">
          <RefreshCw className="h-9 w-9 animate-spin text-[#8bd80b]" />
          <p className="text-lg font-semibold text-white">Opening cost &amp; waste report…</p>
          <p className="text-sm leading-6 text-slate-400">
            Loading the resource tree, per-resource spend and waste signals from the ICCC cost cache.
          </p>
        </div>
      </div>
    </div>
  );
}
