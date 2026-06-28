"use client";

import { useCallback, useEffect, useRef, useState, useTransition } from "react";
import type { ReactNode } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, LayoutList, Network, RefreshCw, Share2 } from "lucide-react";

import TopologyCanvas from "@/components/cost/topology/TopologyCanvas";
import WasteSavingsReport from "@/components/cost/topology/WasteSavingsReport";
import { Button } from "@/components/ui/button";
import { api, formatRelativeTime, type SubscriptionTopology, type TopologyResource } from "@/lib/api";
import { cn } from "@/lib/utils";

function money(value: number | null | undefined) {
  return `$${Math.round(Number(value || 0)).toLocaleString()}`;
}

function extractErrorMessage(error: unknown) {
  if (error instanceof Error) return error.message;
  return "Unable to load topology.";
}

function isTopologyMissing(message: string) {
  return message.includes("Topology not yet synced") || message.includes("404");
}

export default function TopologyPage() {
  const params = useParams<{ subscription_id: string }>();
  const router = useRouter();
  const subscriptionId = decodeURIComponent(params.subscription_id);
  const [isLeaving, startLeaving] = useTransition();
  const [topology, setTopology] = useState<SubscriptionTopology | null>(null);
  const [subscriptionName, setSubscriptionName] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [noData, setNoData] = useState(false);
  const [emptyAfterSync, setEmptyAfterSync] = useState(false);
  const [viewMode, setViewMode] = useState<"report" | "map">("report");
  const pollAttempts = useRef(0);
  const autoSyncTriggered = useRef(false);
  // Completion timestamp captured when a sync is kicked off. Polling treats the
  // sync as "done" only once the server's analyzed_at advances past this
  // baseline. analyzed_at is written at the FINAL commit (after enrichment +
  // waste analysis), so the lock holds until costs AND waste signals are ready -
  // not the early cost-only commit (which would release the lock prematurely and
  // show stale/partial waste data).
  const syncBaseline = useRef<string | null>(null);

  const fetchTopology = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      setNoData(false);
      setEmptyAfterSync(false);
      const data = await api.getSubscriptionTopology(subscriptionId);
      setTopology(data);
    } catch (err) {
      const message = extractErrorMessage(err);
      if (isTopologyMissing(message)) {
        // First visit with no cached topology: kick off the sync automatically
        // so the user does not hit a dead-end empty state. The manual "Sync Now"
        // button remains available for re-syncs.
        if (!autoSyncTriggered.current) {
          autoSyncTriggered.current = true;
          try {
            pollAttempts.current = 0;
            // First visit: no prior topology, so any committed result is "new".
            syncBaseline.current = null;
            setSyncing(true);
            await api.triggerTopologySync(subscriptionId);
          } catch (syncErr) {
            setSyncing(false);
            setError(extractErrorMessage(syncErr));
          }
        } else {
          setNoData(true);
        }
      } else {
        setError(message);
      }
    } finally {
      setLoading(false);
    }
  }, [subscriptionId]);

  useEffect(() => {
    void fetchTopology();
  }, [fetchTopology]);

  useEffect(() => {
    let active = true;
    api
      .getInfrastructureSubscription(subscriptionId)
      .then((detail) => {
        if (active) setSubscriptionName(detail.subscription?.name ?? null);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [subscriptionId]);

  useEffect(() => {
    if (!syncing) return undefined;
    pollAttempts.current = 0;
    // Allow up to ~5 minutes: a large subscription's sync re-fetches costs
    // (now paced through the rate gate) plus per-VM enrichment.
    const maxAttempts = 60;
    const interval = window.setInterval(async () => {
      try {
        pollAttempts.current += 1;
        const data = await api.getSubscriptionTopology(subscriptionId);
        const advanced = (data.analyzed_at ?? null) !== syncBaseline.current;
        if (advanced) {
          // The background sync has committed fresh data - show it and stop.
          setTopology(data);
          setNoData(false);
          setEmptyAfterSync(false);
          setError(null);
          setSyncing(false);
          setLoading(false);
        } else if (pollAttempts.current >= maxAttempts) {
          // Sync never advanced the timestamp - it likely errored/rolled back.
          // Show whatever we have plus a hint to check the API logs.
          setTopology(data);
          setSyncing(false);
          setEmptyAfterSync(true);
          setLoading(false);
        }
      } catch {
        if (pollAttempts.current >= maxAttempts) {
          setSyncing(false);
          setNoData(true);
          setEmptyAfterSync(true);
        }
        setLoading(false);
      }
    }, 5000);
    return () => window.clearInterval(interval);
  }, [syncing, subscriptionId]);

  const handleResourceUpdated = useCallback((updated: TopologyResource) => {
    setTopology((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        resource_groups: prev.resource_groups.map((group) => ({
          ...group,
          resources: group.resources.map((resource) => (resource.id === updated.id ? updated : resource)),
        })),
      };
    });
  }, []);

  const handleSync = async () => {
    try {
      setSyncing(true);
      setNoData(false);
      setEmptyAfterSync(false);
      setError(null);
      pollAttempts.current = 0;
      syncBaseline.current = topology?.analyzed_at ?? null;
      await api.triggerTopologySync(subscriptionId);
    } catch (err) {
      setSyncing(false);
      setError(extractErrorMessage(err));
    }
  };

  return (
    <div className="min-h-[calc(100vh-4rem)] overflow-hidden rounded-3xl bg-[#07080c] text-slate-100 shadow-[0_30px_120px_rgba(0,0,0,0.34)]">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 bg-[#0a0a0f]/95 px-5 py-4 backdrop-blur">
        <div className="flex min-w-0 items-center gap-4">
          <Button
            className="border-white/10 bg-white/[0.04] text-slate-200 hover:bg-white/[0.08]"
            disabled={isLeaving}
            onClick={() => startLeaving(() => router.push("/cost-optimization?view=org"))}
            size="sm"
            type="button"
            variant="outline"
          >
            {isLeaving ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <ArrowLeft className="mr-2 h-4 w-4" />}
            Back to Overview
          </Button>
          <div className="hidden h-8 w-px bg-white/10 sm:block" />
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.22em] text-[#8bd80b]">
              <Network className="h-4 w-4" />
              Cost &amp; Waste Report
            </p>
            <h1 className="mt-1 truncate text-xl font-semibold text-white">
              {topology?.subscription_name || subscriptionName || subscriptionId}
            </h1>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {topology ? (
            <div className="flex items-center rounded-xl border border-white/10 bg-white/[0.04] p-0.5">
              <button
                className={cn(
                  "flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition",
                  viewMode === "report" ? "bg-[#8bd80b]/20 text-[#e7ffbd]" : "text-slate-400 hover:text-slate-200",
                )}
                onClick={() => setViewMode("report")}
                type="button"
              >
                <LayoutList className="h-3.5 w-3.5" />
                Report
              </button>
              <button
                className={cn(
                  "flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition",
                  viewMode === "map" ? "bg-[#8bd80b]/20 text-[#e7ffbd]" : "text-slate-400 hover:text-slate-200",
                )}
                onClick={() => setViewMode("map")}
                type="button"
              >
                <Share2 className="h-3.5 w-3.5" />
                Map
              </button>
            </div>
          ) : null}
          {topology ? (
            <>
              <div className="rounded-2xl border border-white/10 bg-white/[0.04] px-4 py-2 text-right">
                <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">Spend MTD</p>
                <p className="text-sm font-bold text-white">{money(topology.cost_mtd)}</p>
              </div>
              <div className="rounded-2xl border border-white/10 bg-white/[0.04] px-4 py-2 text-right">
                <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">Forecast</p>
                <p className="text-sm font-bold text-amber-200">{topology.cost_forecast_eom ? money(topology.cost_forecast_eom) : "-"}</p>
              </div>
              <p
                className="text-xs text-slate-500"
                title={topology.last_synced ? new Date(topology.last_synced).toLocaleString() : undefined}
              >
                Synced {formatRelativeTime(topology.last_synced)}
              </p>
            </>
          ) : null}
          <Button
            className={cn(
              "border-[#8bd80b]/30 bg-[#8bd80b]/10 text-[#e7ffbd] hover:bg-[#8bd80b]/20",
              syncing && "cursor-wait opacity-80",
            )}
            disabled={syncing}
            onClick={handleSync}
            size="sm"
            type="button"
            variant="outline"
          >
            <RefreshCw className={cn("mr-2 h-4 w-4", syncing && "animate-spin")} />
            {syncing ? "Syncing" : "Sync Now"}
          </Button>
        </div>
      </header>

      <main className="relative h-[calc(100vh-9rem)] min-h-[680px] overflow-hidden">
        {loading ? (
          <CenteredState
            icon={<RefreshCw className="h-9 w-9 animate-spin text-[#8bd80b]" />}
            title="Loading topology"
            message="Reading the latest resource tree from the ICCC cost cache."
          />
        ) : null}

        {error && !loading ? (
          <CenteredState
            icon={<Network className="h-10 w-10 text-red-300" />}
            title="Topology failed to load"
            message={error}
            action={<Button onClick={() => void fetchTopology()} variant="outline">Retry</Button>}
          />
        ) : null}

        {noData && !syncing && !loading ? (
          <CenteredState
            icon={<Network className="h-12 w-12 text-slate-500" />}
            title={emptyAfterSync ? "No resource groups to map" : "No topology data yet"}
            message={
              emptyAfterSync
                ? "The latest sync finished without any resource groups. This subscription may simply have none, or the sync may still be running - try Sync Now again. If it keeps coming back empty, check the API logs for the sync error."
                : "Run a topology sync to discover resource groups, resources, ownership, and waste signals for this subscription."
            }
            action={
              <Button className="bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]" onClick={handleSync}>
                <RefreshCw className="mr-2 h-4 w-4" />
                Sync Now
              </Button>
            }
          />
        ) : null}

        {syncing && !topology && !loading ? (
          <CenteredState
            icon={<RefreshCw className="h-10 w-10 animate-spin text-[#8bd80b]" />}
            title="Syncing resources from Azure"
            message="Large subscriptions can take a minute or two. This page will refresh when topology data is available."
          />
        ) : null}

        {topology && !loading ? (
          <div
            aria-busy={syncing && topology != null}
            className={cn(
              "h-full transition",
              syncing && "pointer-events-none select-none blur-[2px]",
            )}
          >
            {viewMode === "report" ? (
              <WasteSavingsReport onResourceUpdated={handleResourceUpdated} topology={topology} />
            ) : (
              <TopologyCanvas topology={topology} syncing={syncing} />
            )}
          </div>
        ) : null}

        {/* While a re-sync runs it is rewriting the very rows shown below, so we
            lock interaction (no opening panels / per-resource refresh mid-sync)
            and surface clear progress. Scoped to the content - the header's Back
            button stays usable. */}
        {syncing && topology && !loading ? (
          <div className="absolute inset-0 z-20 flex items-center justify-center bg-[#07080c]/55 backdrop-blur-sm">
            <div className="flex max-w-sm flex-col items-center gap-3 rounded-3xl border border-[#8bd80b]/25 bg-[#0a0a0f]/90 px-8 py-7 text-center shadow-2xl">
              <RefreshCw className="h-8 w-8 animate-spin text-[#8bd80b]" />
              <p className="text-sm font-semibold text-white">Refreshing cost &amp; waste data…</p>
              <p className="text-xs leading-5 text-slate-400">
                Re-reading Azure Cost Management and resource state. This can take a minute on large
                subscriptions — the view is locked until it finishes so the numbers stay consistent.
              </p>
            </div>
          </div>
        ) : null}
      </main>

      {isLeaving ? (
        <div
          aria-busy="true"
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/55 backdrop-blur-sm"
          role="status"
        >
          <div className="flex max-w-sm flex-col items-center gap-3 rounded-3xl border border-white/10 bg-[#11111a] px-8 py-7 text-center shadow-2xl">
            <RefreshCw className="h-8 w-8 animate-spin text-[#8bd80b]" />
            <p className="text-sm font-semibold text-white">Returning to overview…</p>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function CenteredState({
  icon,
  title,
  message,
  action,
}: {
  icon: ReactNode;
  title: string;
  message: string;
  action?: ReactNode;
}) {
  return (
    <div className="absolute inset-0 z-10 flex items-center justify-center bg-[#07080c] px-6">
      <div className="max-w-md rounded-3xl border border-white/10 bg-white/[0.04] p-8 text-center shadow-2xl">
        <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04]">
          {icon}
        </div>
        <h2 className="mt-5 text-xl font-semibold text-white">{title}</h2>
        <p className="mt-2 text-sm leading-6 text-slate-400">{message}</p>
        {action ? <div className="mt-5">{action}</div> : null}
      </div>
    </div>
  );
}
