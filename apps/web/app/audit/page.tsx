"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  CheckCircle,
  ClipboardList,
  FolderOpen,
  ShieldAlert,
  ShieldCheck,
  ShieldMinus,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import {
  api,
  formatRelativeTime,
  toTitleLabel,
  type AuditActionType,
  type AuditLogsResponse,
  type AuditRiskLevel,
  type AuditStatsResponse,
  type AuditTimelineLog,
} from "@/lib/api";
import { DEMO_MODE } from "@/lib/runtime-config";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;

const ACTION_OPTIONS = [
  { label: "All Actions", value: "" },
  { label: "Access Granted", value: "access_granted" },
  { label: "Access Removed", value: "access_removed" },
  { label: "Case Created", value: "case_created" },
  { label: "Case Approved", value: "case_approved" },
  { label: "Case Rejected", value: "case_rejected" },
  { label: "Notification", value: "notification" },
  { label: "Config Change", value: "config_change" },
  { label: "Other", value: "other" },
];

// Human labels for the module a log came from (falls back to a title-cased key).
const SOURCE_LABELS: Record<string, string> = {
  requests: "Requests",
  approvals: "Approvals",
  application_review: "Application Review",
  scheduled_review: "Scheduled Reviews",
  security_checklist: "Security Checklist",
  cost_optimization: "Cost Optimization",
  assistant: "AI Assistant",
  system: "System",
};

function sourceLabel(source: string) {
  return SOURCE_LABELS[source] ?? toTitleLabel(source);
}

const RISK_OPTIONS = [
  { label: "All Levels", value: "" },
  { label: "High", value: "high" },
  { label: "Medium", value: "medium" },
  { label: "Low", value: "low" },
];

const EMPTY_STATS: AuditStatsResponse = {
  total_actions_today: 0,
  access_granted_today: 0,
  access_removed_today: 0,
  high_risk_events: 0,
  pending_reviews: 0,
  sources: {},
};

const DEMO_STATS: AuditStatsResponse = {
  total_actions_today: 3,
  access_granted_today: 1,
  access_removed_today: 1,
  high_risk_events: 1,
  pending_reviews: 2,
  sources: { requests: 2, approvals: 2, application_review: 1 },
};

type AuditFilters = {
  search?: string;
  action_type?: string;
  risk_level?: string;
  source?: string;
  date_from?: string;
  date_to?: string;
};

function buildDemoLogs(): AuditTimelineLog[] {
  const now = Date.now();
  return [
    {
      id: "1",
      timestamp: new Date(now - 3_600_000).toISOString(),
      source: "approvals",
      action: "approved",
      action_type: "case_approved",
      actor: "demo.manager@example.com",
      target_user: "demo.user1@example.com",
      resource: "GitHub",
      case_number: "CASE-001",
      risk_level: "low",
      status: "success",
      details: "Access to GitHub approved for nazish@example.com",
    },
    {
      id: "2",
      timestamp: new Date(now - 7_200_000).toISOString(),
      source: "requests",
      action: "access_granted",
      action_type: "access_granted",
      actor: "System",
      target_user: "demo.user2@example.com",
      resource: "Microsoft Teams",
      case_number: "CASE-002",
      risk_level: "low",
      status: "success",
      details: "Microsoft Teams access provisioned for ahmed@example.com",
    },
    {
      id: "3",
      timestamp: new Date(now - 86_400_000).toISOString(),
      source: "approvals",
      action: "rejected",
      action_type: "case_rejected",
      actor: "demo.manager@example.com",
      target_user: "demo.user3@example.com",
      resource: "Azure DevOps",
      case_number: "CASE-003",
      risk_level: "high",
      status: "failed",
      details: "Access to Azure DevOps rejected for sara@example.com - policy violation",
    },
    {
      id: "4",
      timestamp: new Date(now - 90_000_000).toISOString(),
      source: "requests",
      action: "request_created",
      action_type: "case_created",
      actor: "demo.manager@example.com",
      target_user: "demo.user4@example.com",
      resource: "Salesforce",
      case_number: "CASE-004",
      risk_level: "medium",
      status: "pending",
      details: "New access request created for khalid@example.com - Salesforce",
    },
    {
      id: "5",
      timestamp: new Date(now - 172_800_000).toISOString(),
      source: "cost_optimization",
      action: "access_removed",
      action_type: "access_removed",
      actor: "demo.manager@example.com",
      target_user: "demo.user5@example.com",
      resource: "Adobe Creative Cloud",
      case_number: "CASE-005",
      risk_level: "low",
      status: "success",
      details: "Adobe Creative Cloud access removed for fatima@example.com - license reclaimed",
    },
  ];
}

function actionMeta(actionType: AuditActionType) {
  switch (actionType) {
    case "access_granted":
      return { label: "Access Granted", icon: ShieldCheck, badge: "green" as const, dot: "bg-emerald-500" };
    case "access_removed":
      return { label: "Access Removed", icon: ShieldMinus, badge: "blue" as const, dot: "bg-sky-500" };
    case "case_approved":
      return { label: "Approved", icon: CheckCircle, badge: "green" as const, dot: "bg-emerald-500" };
    case "case_rejected":
      return { label: "Rejected", icon: XCircle, badge: "red" as const, dot: "bg-rose-500" };
    case "notification":
      return { label: "Notification", icon: Activity, badge: "gray" as const, dot: "bg-slate-400" };
    case "config_change":
      return { label: "Config Change", icon: Activity, badge: "yellow" as const, dot: "bg-amber-500" };
    case "other":
      return { label: "Event", icon: Activity, badge: "gray" as const, dot: "bg-slate-400" };
    case "case_created":
    default:
      return { label: "Case Created", icon: FolderOpen, badge: "indigo" as const, dot: "bg-[#8bd80b]" };
  }
}

function riskDot(riskLevel: AuditRiskLevel) {
  if (riskLevel === "high") return "bg-rose-500";
  if (riskLevel === "medium") return "bg-amber-500";
  return "bg-emerald-500";
}

function sameDay(first: Date, second: Date) {
  return first.getFullYear() === second.getFullYear()
    && first.getMonth() === second.getMonth()
    && first.getDate() === second.getDate();
}

function dateGroupLabel(value: string) {
  const date = new Date(value);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (sameDay(date, today)) return "Today";
  if (sameDay(date, yesterday)) return "Yesterday";
  return new Intl.DateTimeFormat("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

function fullTimestamp(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toISOString();
}

function ClientRelativeTime({ value }: { value: string }) {
  const [label, setLabel] = useState("Loading time");

  useEffect(() => {
    const update = () => setLabel(formatRelativeTime(value));
    update();
    const timer = window.setInterval(update, 30_000);
    return () => window.clearInterval(timer);
  }, [value]);

  return <>{label}</>;
}

function filterDemoLogs(logs: AuditTimelineLog[], filters: AuditFilters): AuditTimelineLog[] {
  return logs.filter((log) => {
    const haystack = [
      log.actor,
      log.target_user,
      log.resource,
      log.case_number,
      log.action,
      log.source,
      log.status,
      log.details,
    ].join(" ").toLowerCase();
    const searchMatches = filters.search ? haystack.includes(filters.search.toLowerCase()) : true;
    const actionMatches = filters.action_type ? log.action_type === filters.action_type : true;
    const sourceMatches = filters.source ? log.source === filters.source : true;
    const riskMatches = filters.risk_level ? log.risk_level === filters.risk_level : true;
    const timestamp = new Date(log.timestamp).getTime();
    const fromMatches = filters.date_from ? timestamp >= new Date(`${filters.date_from}T00:00:00`).getTime() : true;
    const toMatches = filters.date_to ? timestamp <= new Date(`${filters.date_to}T23:59:59`).getTime() : true;
    return searchMatches && actionMatches && sourceMatches && riskMatches && fromMatches && toMatches;
  });
}

function demoResponse(logs: AuditTimelineLog[], filters: AuditFilters, page: number): AuditLogsResponse {
  const filtered = filterDemoLogs(logs, filters);
  const totalPages = filtered.length ? Math.ceil(filtered.length / PAGE_SIZE) : 0;
  const start = (page - 1) * PAGE_SIZE;
  return {
    logs: filtered.slice(start, start + PAGE_SIZE),
    total: filtered.length,
    page,
    page_size: PAGE_SIZE,
    total_pages: totalPages,
  };
}

function groupedLogs(logs: AuditTimelineLog[]) {
  return logs.reduce<Array<{ label: string; logs: AuditTimelineLog[] }>>((groups, log) => {
    const label = dateGroupLabel(log.timestamp);
    const existing = groups.find((group) => group.label === label);
    if (existing) {
      existing.logs.push(log);
      return groups;
    }
    groups.push({ label, logs: [log] });
    return groups;
  }, []);
}

function SkeletonTimeline() {
  return (
    <div className="space-y-4">
      {Array.from({ length: 6 }).map((_, index) => (
        <div className="flex gap-4" key={index}>
          <div className="mt-2 h-4 w-4 rounded-full bg-slate-200" />
          <div className="flex-1 rounded-lg border border-slate-100 bg-white p-4">
            <div className="h-4 w-1/3 animate-pulse rounded bg-slate-200" />
            <div className="mt-3 h-4 w-3/4 animate-pulse rounded bg-slate-100" />
            <div className="mt-3 h-3 w-1/2 animate-pulse rounded bg-slate-100" />
          </div>
        </div>
      ))}
    </div>
  );
}

function StatCard({
  label,
  value,
  icon: Icon,
  tone,
}: {
  label: string;
  value: number;
  icon: typeof Activity;
  tone: string;
}) {
  return (
    <Card className="rounded-lg border-slate-200 bg-white shadow-sm">
      <CardContent className="flex items-center justify-between p-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
          <p className={cn("mt-2 text-3xl font-semibold tabular-nums", tone)}>{value}</p>
        </div>
        <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-slate-50 text-slate-500">
          <Icon className="h-5 w-5" />
        </div>
      </CardContent>
    </Card>
  );
}

export default function AuditPage() {
  const [logsResponse, setLogsResponse] = useState<AuditLogsResponse>({
    logs: [],
    total: 0,
    page: 1,
    page_size: PAGE_SIZE,
    total_pages: 0,
  });
  const [stats, setStats] = useState<AuditStatsResponse>(EMPTY_STATS);
  const [loadingLogs, setLoadingLogs] = useState(true);
  const [loadingStats, setLoadingStats] = useState(true);
  const [usingFallback, setUsingFallback] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [actionType, setActionType] = useState("");
  const [source, setSource] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [demoLogs, setDemoLogs] = useState<AuditTimelineLog[]>([]);

  useEffect(() => {
    if (DEMO_MODE) {
      setDemoLogs(buildDemoLogs());
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const filters = useMemo<AuditFilters>(
    () => ({
      search: debouncedSearch || undefined,
      action_type: actionType || undefined,
      source: source || undefined,
      risk_level: riskLevel || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    }),
    [actionType, dateFrom, dateTo, debouncedSearch, riskLevel, source],
  );

  const sourceOptions = useMemo(() => {
    const keys = Object.keys(stats.sources ?? {}).sort();
    return [
      { label: "All Sources", value: "" },
      ...keys.map((key) => ({ label: sourceLabel(key), value: key })),
    ];
  }, [stats.sources]);

  useEffect(() => {
    setLoadingStats(true);
    api
      .getAuditStats()
      .then((payload) => {
        setStats(payload);
        setUsingFallback(false);
        setLoadError(null);
      })
      .catch((error) => {
        console.error("Failed to load audit stats", error);
        setStats(DEMO_MODE ? DEMO_STATS : EMPTY_STATS);
        setUsingFallback(DEMO_MODE);
        setLoadError("Unable to load audit stats from the backend.");
      })
      .finally(() => setLoadingStats(false));
  }, []);

  useEffect(() => {
    setLoadingLogs(true);
    api
      .getAuditLogs({ ...filters, page, page_size: PAGE_SIZE })
      .then((payload) => {
        setLogsResponse(payload);
        setUsingFallback(false);
        setLoadError(null);
      })
      .catch((error) => {
        console.error("Failed to load audit logs", error);
        if (DEMO_MODE) {
          setLogsResponse(demoResponse(demoLogs, filters, page));
          setUsingFallback(true);
        } else {
          setLogsResponse({
            logs: [],
            total: 0,
            page,
            page_size: PAGE_SIZE,
            total_pages: 0,
          });
          setUsingFallback(false);
        }
        setLoadError("Unable to load audit logs from the backend.");
      })
      .finally(() => setLoadingLogs(false));
  }, [demoLogs, filters, page]);

  const hasActiveFilters = Boolean(search || actionType || source || riskLevel || dateFrom || dateTo);
  const logGroups = useMemo(() => groupedLogs(logsResponse.logs), [logsResponse.logs]);

  const clearFilters = () => {
    setSearch("");
    setDebouncedSearch("");
    setActionType("");
    setSource("");
    setRiskLevel("");
    setDateFrom("");
    setDateTo("");
    setPage(1);
  };

  const exportCsv = async () => {
    let logs: AuditTimelineLog[];
    try {
      const payload = await api.getAuditLogs({ ...filters, page: 1, page_size: 1000 });
      logs = payload.logs;
    } catch (error) {
      console.error("Failed to export audit logs", error);
      setLoadError("Unable to export audit logs because the audit API is unavailable.");
      return;
    }

    const header = ["Timestamp", "Source", "Action", "Actor", "Target User", "Resource", "Case Number", "Risk Level", "Details"];
    const rows = logs.map((log) => [
      fullTimestamp(log.timestamp),
      sourceLabel(log.source),
      log.action || toTitleLabel(log.action_type),
      log.actor,
      log.target_user,
      log.resource || log.case_number,
      log.case_number,
      toTitleLabel(log.risk_level),
      log.details,
    ]);
    const csv = [header, ...rows]
      .map((row) => row.map((value) => `"${String(value).replace(/"/g, '""')}"`).join(","))
      .join("\n");

    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `audit-log-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-3xl font-semibold tracking-normal text-slate-950">Audit Log</h1>
          <p className="mt-2 text-base text-slate-500">Complete record of all access events and governance actions</p>
          {usingFallback ? <p className="mt-2 text-sm text-amber-600">Demo mode is enabled. Showing demo audit data while the API is unavailable.</p> : null}
          {loadError && !usingFallback ? <p className="mt-2 text-sm text-rose-600">{loadError}</p> : null}
        </div>
        <Button className="gap-2" onClick={() => void exportCsv()} variant="outline">
          <ClipboardList className="h-4 w-4" />
          Export CSV
        </Button>
      </div>

      {loadingStats ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <div className="h-28 animate-pulse rounded-lg bg-slate-100" key={index} />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <StatCard icon={Activity} label="Total Today" value={stats.total_actions_today} tone="text-slate-950" />
          <StatCard icon={ShieldCheck} label="Access Granted" value={stats.access_granted_today} tone="text-emerald-600" />
          <StatCard icon={ShieldMinus} label="Access Removed" value={stats.access_removed_today} tone="text-sky-600" />
          <StatCard
            icon={ShieldAlert}
            label="High Risk Events"
            value={stats.high_risk_events}
            tone={stats.high_risk_events > 0 ? "text-rose-600" : "text-slate-950"}
          />
        </div>
      )}

      <Card className="rounded-lg border-slate-200 bg-white shadow-sm">
        <CardContent className="p-4">
          <div className="flex flex-col gap-3 xl:flex-row xl:items-center">
            <Input
              className="xl:flex-1"
              placeholder="Search user, resource, action..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <Select className="xl:w-48" options={sourceOptions} value={source} onChange={(event) => {
              setSource(event.target.value);
              setPage(1);
            }} />
            <Select className="xl:w-52" options={ACTION_OPTIONS} value={actionType} onChange={(event) => {
              setActionType(event.target.value);
              setPage(1);
            }} />
            <Select className="xl:w-40" options={RISK_OPTIONS} value={riskLevel} onChange={(event) => {
              setRiskLevel(event.target.value);
              setPage(1);
            }} />
            <Input className="xl:w-40" type="date" value={dateFrom} onChange={(event) => {
              setDateFrom(event.target.value);
              setPage(1);
            }} />
            <Input className="xl:w-40" type="date" value={dateTo} onChange={(event) => {
              setDateTo(event.target.value);
              setPage(1);
            }} />
            {hasActiveFilters ? (
              <Button className="shrink-0" onClick={clearFilters} variant="ghost">
                Clear Filters
              </Button>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <Card className="rounded-lg border-slate-200 bg-white shadow-sm">
        <CardContent className="p-5">
          {loadingLogs ? (
            <SkeletonTimeline />
          ) : logsResponse.logs.length === 0 ? (
            <div className="flex min-h-[360px] flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-slate-50 px-6 text-center">
              <ClipboardList className="h-10 w-10 text-slate-400" />
              <h2 className="mt-4 text-xl font-semibold text-slate-950">No audit events found</h2>
              <p className="mt-2 text-sm text-slate-500">Try adjusting your filters or check back later</p>
            </div>
          ) : (
            <div className="space-y-8">
              {logGroups.map((group) => (
                <div key={group.label}>
                  <div className="mb-4 flex items-center gap-3">
                    <p className="text-sm font-semibold text-slate-500">{group.label}</p>
                    <div className="h-px flex-1 bg-slate-200" />
                  </div>
                  <div className="relative space-y-4 border-l-2 border-slate-200 pl-6">
                    {group.logs.map((log) => {
                      const meta = actionMeta(log.action_type);
                      const Icon = meta.icon;
                      return (
                        <div className="relative" key={log.id}>
                          <span className={cn("absolute -left-[33px] top-5 h-4 w-4 rounded-full border-4 border-white", meta.dot)} />
                          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm transition-colors hover:border-[#d4ec9d] hover:bg-slate-50/70">
                            <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                              <div className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <div className={cn("flex h-9 w-9 items-center justify-center rounded-lg text-white", meta.dot)}>
                                    <Icon className="h-4 w-4" />
                                  </div>
                                  <Badge variant={meta.badge}>{meta.label}</Badge>
                                  <Badge variant="outline" title="Where this event came from">{sourceLabel(log.source)}</Badge>
                                  <span
                                    aria-label={`${log.risk_level} risk`}
                                    className={cn("h-2.5 w-2.5 rounded-full", riskDot(log.risk_level))}
                                    title={`${toTitleLabel(log.risk_level)} risk`}
                                  />
                                </div>
                                <p className="mt-3 text-sm font-medium leading-6 text-slate-900">{log.details}</p>
                                <p className="mt-2 break-all text-sm text-slate-500">
                                  {log.actor}
                                  {log.target_user ? (
                                    <>
                                      {" "}
                                      <span className="text-slate-300">-&gt;</span> {log.target_user}
                                    </>
                                  ) : null}
                                  {log.resource ? <span className="text-slate-400"> · {log.resource}</span> : null}
                                </p>
                              </div>
                              <div className="shrink-0 text-left lg:text-right">
                                <p className="text-sm font-medium text-slate-500" title={fullTimestamp(log.timestamp)}>
                                  <ClientRelativeTime value={log.timestamp} />
                                </p>
                                {log.case_number ? (
                                  <Link className="mt-2 inline-flex text-xs font-medium text-blue-600 hover:underline" href={`/cases/${log.case_number}`}>
                                    {log.case_number}
                                  </Link>
                                ) : null}
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="mt-6 flex items-center justify-center gap-3">
            <Button disabled={page <= 1 || loadingLogs} onClick={() => setPage((current) => Math.max(1, current - 1))} size="sm" variant="outline">
              Previous
            </Button>
            <span className="text-sm text-slate-500">
              Page {logsResponse.total_pages === 0 ? 0 : logsResponse.page} of {logsResponse.total_pages}
            </span>
            <Button
              disabled={logsResponse.total_pages === 0 || page >= logsResponse.total_pages || loadingLogs}
              onClick={() => setPage((current) => current + 1)}
              size="sm"
              variant="outline"
            >
              Next
            </Button>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
