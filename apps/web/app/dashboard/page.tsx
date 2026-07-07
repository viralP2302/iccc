"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpDown,
  CircleDollarSign,
  Clock,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Users,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, formatCurrency, type DashboardIntelligence, type DashboardTeamMember } from "@/lib/api";
import { ASSISTANT_ENABLED, DEFAULT_MANAGER_UPN, DEMO_MODE } from "@/lib/runtime-config";
import { cn } from "@/lib/utils";

const DEMO_TEAM: DashboardTeamMember[] = [
  {
    upn: "demo.nazish@example.com",
    display_name: "Nazish Baliyan",
    job_title: "Researcher",
    department: "AI Research",
    apps_count: 23,
    groups_count: 5,
    risk_level: "high",
    risk_score: 82,
    cost_monthly: 120,
    waste_monthly: 40,
    last_sign_in: null,
    days_since_signin: null,
  },
  {
    upn: "demo.ahmed@example.com",
    display_name: "Ahmed Al-Mansoori",
    job_title: "Engineer",
    department: "Engineering",
    apps_count: 12,
    groups_count: 3,
    risk_level: "medium",
    risk_score: 45,
    cost_monthly: 80,
    waste_monthly: 10,
    last_sign_in: "2026-06-09",
    days_since_signin: 2,
  },
  {
    upn: "demo.sara@example.com",
    display_name: "Sara Ibrahim",
    job_title: "Analyst",
    department: "Operations",
    apps_count: 8,
    groups_count: 2,
    risk_level: "low",
    risk_score: 18,
    cost_monthly: 40,
    waste_monthly: 0,
    last_sign_in: "2026-06-10",
    days_since_signin: 1,
  },
  {
    upn: "demo.khalid@example.com",
    display_name: "Khalid Hassan",
    job_title: "Manager",
    department: "Finance",
    apps_count: 15,
    groups_count: 4,
    risk_level: "medium",
    risk_score: 55,
    cost_monthly: 95,
    waste_monthly: 20,
    last_sign_in: "2026-05-20",
    days_since_signin: 22,
  },
  {
    upn: "demo.fatima@example.com",
    display_name: "Fatima Al-Zaabi",
    job_title: "Coordinator",
    department: "HR",
    apps_count: 6,
    groups_count: 2,
    risk_level: "low",
    risk_score: 12,
    cost_monthly: 30,
    waste_monthly: 0,
    last_sign_in: "2026-06-11",
    days_since_signin: 0,
  },
];

const DEMO_DASHBOARD: DashboardIntelligence = {
  briefing:
    "Your team has 3 members with unused licenses totalling $70/month. Nazish Baliyan is flagged high-risk with 23 app assignments and no recent sign-in. 4 access requests are pending your review.",
  generated_at: "",
  stats: {
    total_reports: 5,
    high_risk_count: 1,
    waste_monthly: 70,
    pending_approvals: 4,
  },
  team: DEMO_TEAM,
  data_source: "configured_fallback",
  source_note: "Demo data is enabled.",
};

const EMPTY_DASHBOARD: DashboardIntelligence = {
  briefing: "",
  generated_at: "",
  stats: {
    total_reports: 0,
    high_risk_count: 0,
    waste_monthly: 0,
    pending_approvals: 0,
  },
  team: [],
};

type SortKey = "name" | "risk" | "apps" | "cost";
type SortDirection = "asc" | "desc";

const RISK_ORDER: Record<DashboardTeamMember["risk_level"], number> = {
  high: 3,
  medium: 2,
  low: 1,
};

function getRiskColor(riskLevel: string) {
  if (riskLevel === "high") return "#ef4444";
  if (riskLevel === "medium") return "#f59e0b";
  return "#22c55e";
}

function shortName(name: string) {
  return name.length > 10 ? `${name.slice(0, 10)}...` : name;
}

function formatGeneratedAt(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "just now";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function riskBadgeVariant(level: DashboardTeamMember["risk_level"]) {
  if (level === "high") return "red";
  if (level === "medium") return "yellow";
  return "green";
}

function RiskBadge({ member }: { member: DashboardTeamMember }) {
  return (
    <Badge className="capitalize" variant={riskBadgeVariant(member.risk_level)}>
      {member.risk_level} ({member.risk_score})
    </Badge>
  );
}

function LastActive({ member }: { member: DashboardTeamMember }) {
  if (member.days_since_signin == null) {
    return <span className="font-medium text-rose-600">Never</span>;
  }
  const tone = member.days_since_signin > 30 ? "text-amber-600" : "text-emerald-600";
  return <span className={cn("font-medium", tone)}>{member.days_since_signin}d ago</span>;
}

function DashboardSkeleton() {
  return (
    <div className="space-y-3">
      <div className="h-4 w-11/12 animate-pulse rounded bg-slate-200" />
      <div className="h-4 w-10/12 animate-pulse rounded bg-slate-200" />
      <div className="h-4 w-7/12 animate-pulse rounded bg-slate-200" />
    </div>
  );
}

function StatCard({
  label,
  value,
  helper,
  icon: Icon,
  tone,
  onClick,
}: {
  label: string;
  value: string | number;
  helper: string;
  icon: typeof Users;
  tone: string;
  onClick?: () => void;
}) {
  return (
    <Card
      className={cn(
        "rounded-lg transition-shadow",
        onClick ? "cursor-pointer hover:shadow-md" : "cursor-default",
      )}
      onClick={onClick}
    >
      <CardContent className="flex items-center justify-between p-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
          <p className={cn("mt-2 text-3xl font-semibold tabular-nums", tone)}>{value}</p>
          <p className="mt-1 text-sm text-slate-500">{helper}</p>
        </div>
        <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-slate-50 text-slate-500">
          <Icon className="h-5 w-5" />
        </div>
      </CardContent>
    </Card>
  );
}

function SortButton({
  active,
  children,
  onClick,
}: {
  active: boolean;
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      className={cn(
        "inline-flex min-h-11 items-center gap-1 rounded-md px-1 text-xs font-semibold uppercase tracking-wide transition-colors",
        active ? "text-[#2f4700]" : "text-slate-500 hover:text-slate-900",
      )}
      onClick={onClick}
      type="button"
    >
      {children}
      <ArrowUpDown className="h-3.5 w-3.5" />
    </button>
  );
}

export default function DashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<DashboardIntelligence | null>(null);
  const [loading, setLoading] = useState(true);
  const [usingDemoData, setUsingDemoData] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>("risk");
  const [sortDirection, setSortDirection] = useState<SortDirection>("desc");
  const [chartsMounted, setChartsMounted] = useState(false);
  const [clientReady, setClientReady] = useState(false);
  const [riskFilter, setRiskFilter] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    setChartsMounted(true);
    setClientReady(true);
    let cancelled = false;
    if (!DEFAULT_MANAGER_UPN) {
      setData(null);
      setError("Manager UPN is not configured. Set NEXT_PUBLIC_MANAGER_UPN until SSO is enabled.");
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    setError(null);
    api
      .getDashboardIntelligence(DEFAULT_MANAGER_UPN)
      .then((payload) => {
        if (cancelled) return;
        setData(payload);
        setUsingDemoData(false);
      })
      .catch((error) => {
        console.error(error);
        if (!cancelled) {
          if (DEMO_MODE) {
            setData({ ...DEMO_DASHBOARD, generated_at: new Date().toISOString() });
            setUsingDemoData(true);
            setError(null);
          } else {
            setData(null);
            setUsingDemoData(false);
            setError("Unable to load dashboard intelligence from the backend.");
          }
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const dashboardData = data ?? EMPTY_DASHBOARD;
  const usingFallbackScope = dashboardData.data_source === "configured_fallback";

  const filteredTeam = useMemo(
    () => (riskFilter ? dashboardData.team.filter((member) => member.risk_level === riskFilter) : dashboardData.team),
    [dashboardData.team, riskFilter],
  );

  const sortedTeam = useMemo(() => {
    const direction = sortDirection === "asc" ? 1 : -1;
    return [...filteredTeam].sort((a, b) => {
      if (sortKey === "name") return a.display_name.localeCompare(b.display_name) * direction;
      if (sortKey === "apps") return (a.apps_count - b.apps_count) * direction;
      if (sortKey === "cost") return (a.cost_monthly - b.cost_monthly) * direction;
      return (RISK_ORDER[a.risk_level] - RISK_ORDER[b.risk_level]) * direction;
    });
  }, [filteredTeam, sortDirection, sortKey]);

  const costChartData = useMemo(
    () =>
      dashboardData.team
        .filter((member) => member.cost_monthly > 0)
        .map((member) => ({
          name: member.display_name,
          value: member.cost_monthly,
          upn: member.upn,
        })),
    [dashboardData.team],
  );

  const totalCost = useMemo(() => dashboardData.team.reduce((sum, member) => sum + member.cost_monthly, 0), [dashboardData.team]);
  const highestCostMember = useMemo(
    () =>
      dashboardData.team
        .filter((member) => member.cost_monthly > 0)
        .sort((a, b) => b.cost_monthly - a.cost_monthly)[0] ?? null,
    [dashboardData.team],
  );

  const setSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDirection((current) => (current === "asc" ? "desc" : "asc"));
      return;
    }
    setSortKey(key);
    setSortDirection(key === "name" ? "asc" : "desc");
  };

  const handleRefresh = async () => {
    if (!DEFAULT_MANAGER_UPN) {
      setError("Manager UPN is not configured. Set NEXT_PUBLIC_MANAGER_UPN until SSO is enabled.");
      return;
    }
    setRefreshing(true);
    setError(null);
    try {
      const payload = await api.getDashboardIntelligence(DEFAULT_MANAGER_UPN, { forceRefresh: true });
      setData(payload);
      setUsingDemoData(false);
    } catch (error) {
      console.error("Refresh failed", error);
      if (DEMO_MODE) {
        setData({ ...DEMO_DASHBOARD, generated_at: new Date().toISOString() });
        setUsingDemoData(true);
      } else {
        setData(null);
        setError("Unable to refresh dashboard intelligence from the backend.");
      }
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <section className="space-y-6">
      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium text-slate-500">Manager dashboard</p>
        <h1 className="text-3xl font-semibold tracking-normal text-slate-950">Manager dashboard</h1>
        <p className="text-base text-slate-500">Here&apos;s your team overview for today.</p>
      </div>

      {error ? (
        <Card className="rounded-lg border-amber-200 bg-amber-50 shadow-none">
          <CardContent className="flex flex-col gap-3 p-5 md:flex-row md:items-center md:justify-between">
            <p className="text-sm font-medium text-amber-800">{error}</p>
            <button
              className="inline-flex h-10 items-center justify-center rounded-lg border border-amber-200 bg-white px-3 text-sm font-medium text-amber-800 transition hover:bg-amber-100"
              onClick={() => void handleRefresh()}
              type="button"
            >
              Retry
            </button>
          </CardContent>
        </Card>
      ) : null}

      <Card className="rounded-lg border-slate-200 bg-slate-50 shadow-none">
        <CardContent className="flex gap-4 p-5">
          <div className="mt-1 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white text-[#5f9200] shadow-sm">
            <Sparkles className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-3">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">AI Summary</p>
              <button
                className="ml-auto inline-flex min-h-11 items-center gap-1 rounded-md border border-transparent bg-[#8bd80b] px-2.5 text-xs font-semibold text-[#11130c] transition-colors hover:bg-[#a8f133] disabled:opacity-50"
                disabled={refreshing}
                onClick={() => void handleRefresh()}
                type="button"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", refreshing ? "animate-spin" : "")} />
                {refreshing ? "Refreshing..." : "Refresh"}
              </button>
            </div>
            <div className="mt-2 text-sm leading-6 text-slate-700">
              {loading ? <DashboardSkeleton /> : <p>{dashboardData.briefing || "No dashboard briefing is available yet."}</p>}
            </div>
            <p className="mt-3 text-xs text-slate-400">
              Generated at {clientReady ? formatGeneratedAt(dashboardData.generated_at) : "loading time"}
              {usingDemoData ? " - demo data" : ""}
            </p>
            {!loading && dashboardData.source_note ? (
              <p className="mt-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-500">
                {dashboardData.source_note}
              </p>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Users} label={usingFallbackScope ? "Users in Scope" : "Total Reports"} value={dashboardData.stats.total_reports} helper={usingFallbackScope ? "Configured live Graph scope" : "Direct reports in scope"} tone="text-slate-950" />
        <StatCard
          icon={ShieldAlert}
          label="High Risk"
          value={dashboardData.stats.high_risk_count}
          helper="Needs review"
          tone={dashboardData.stats.high_risk_count > 0 ? "text-rose-600" : "text-slate-950"}
          onClick={() => {
            setRiskFilter("high");
            document.getElementById("team-table")?.scrollIntoView({ behavior: "smooth" });
          }}
        />
        <StatCard
          icon={CircleDollarSign}
          label="License Waste"
          value={`${formatCurrency(dashboardData.stats.waste_monthly)}/mo`}
          helper="Recoverable estimate"
          tone={dashboardData.stats.waste_monthly > 0 ? "text-amber-600" : "text-slate-950"}
          onClick={() => router.push("/cost-optimization")}
        />
        <StatCard
          icon={Clock}
          label="Pending Approvals"
          value={dashboardData.stats.pending_approvals}
          helper="Waiting on manager"
          tone={dashboardData.stats.pending_approvals > 0 ? "text-orange-600" : "text-slate-950"}
          onClick={() => router.push("/cases?tab=approvals")}
        />
      </div>

      <Card className="rounded-lg">
        <CardHeader>
          <CardTitle>Team Access Review</CardTitle>
        </CardHeader>
        <CardContent>
          {riskFilter ? (
            <div className="mb-3 flex items-center gap-2">
              <span className="rounded-full border border-rose-100 bg-rose-50 px-3 py-1 text-sm text-rose-700">Filtered: High Risk</span>
              <button className="text-xs font-medium text-rose-600 hover:underline" onClick={() => setRiskFilter(null)} type="button">
                Clear
              </button>
            </div>
          ) : null}
          <div className="overflow-x-auto" id="team-table">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>
                    <SortButton active={sortKey === "name"} onClick={() => setSort("name")}>Name</SortButton>
                  </TableHead>
                  <TableHead>Department</TableHead>
                  <TableHead>Job Title</TableHead>
                  <TableHead className="text-right">
                    <SortButton active={sortKey === "apps"} onClick={() => setSort("apps")}>Apps</SortButton>
                  </TableHead>
                  <TableHead className="text-right">Groups</TableHead>
                  <TableHead>
                    <SortButton active={sortKey === "risk"} onClick={() => setSort("risk")}>Risk</SortButton>
                  </TableHead>
                  <TableHead>Last Active</TableHead>
                  <TableHead className="text-right">
                    <SortButton active={sortKey === "cost"} onClick={() => setSort("cost")}>Monthly Cost</SortButton>
                  </TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {loading
                  ? Array.from({ length: 5 }).map((_, index) => (
                      <TableRow key={index}>
                        {Array.from({ length: 9 }).map((__, cellIndex) => (
                          <TableCell key={cellIndex}>
                            <div className="h-4 animate-pulse rounded bg-slate-100" />
                          </TableCell>
                        ))}
                      </TableRow>
                    ))
                  : sortedTeam.length > 0 ? sortedTeam.map((member) => (
                      <TableRow
                        className={cn("transition-colors", ASSISTANT_ENABLED && "cursor-pointer hover:bg-slate-50")}
                        key={member.upn}
                        onClick={ASSISTANT_ENABLED ? () => router.push(`/assistant?user=${encodeURIComponent(member.upn)}`) : undefined}
                      >
                        <TableCell>
                          <div>
                            <p className="font-semibold text-slate-900">{member.display_name}</p>
                            <p className="text-xs text-slate-500">{member.upn}</p>
                          </div>
                        </TableCell>
                        <TableCell>{member.department}</TableCell>
                        <TableCell>{member.job_title}</TableCell>
                        <TableCell className="text-right tabular-nums">{member.apps_count}</TableCell>
                        <TableCell className="text-right tabular-nums">{member.groups_count}</TableCell>
                        <TableCell>
                          <RiskBadge member={member} />
                        </TableCell>
                        <TableCell>
                          <LastActive member={member} />
                        </TableCell>
                        <TableCell className={cn("text-right font-semibold tabular-nums", member.cost_monthly > 50 ? "text-amber-600" : "text-emerald-600")}>
                          {formatCurrency(member.cost_monthly)}
                        </TableCell>
                        <TableCell className="text-right">
                          {ASSISTANT_ENABLED && (
                            <Link
                              className="inline-flex h-9 items-center justify-center rounded-lg border border-gray-200 bg-white px-3 text-sm font-medium text-slate-700 transition-colors hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8bd80b] focus-visible:ring-offset-2"
                              href={`/assistant?user=${encodeURIComponent(member.upn)}`}
                              onClick={(event) => event.stopPropagation()}
                            >
                              Review
                            </Link>
                          )}
                        </TableCell>
                      </TableRow>
                    )) : (
                      <TableRow>
                        <TableCell className="py-10 text-center text-sm text-slate-500" colSpan={9}>
                          No direct reports or dashboard intelligence found.
                        </TableCell>
                      </TableRow>
                    )}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="rounded-lg">
          <CardHeader>
            <CardTitle>App Access by Team Member</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-80">
              {chartsMounted ? (
                <ResponsiveContainer height="100%" width="100%">
                  <BarChart data={dashboardData.team} margin={{ bottom: 16, left: 0, right: 8, top: 8 }}>
                    <XAxis dataKey="display_name" tickFormatter={shortName} tickLine={false} />
                    <YAxis allowDecimals={false} tickLine={false} width={36} />
                    <Tooltip formatter={(value, _name, item) => [`${value} apps`, item.payload.display_name]} />
                    <Bar dataKey="apps_count" radius={[6, 6, 0, 0]}>
                      {dashboardData.team.map((member) => (
                        <Cell fill={getRiskColor(member.risk_level)} key={member.upn} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full animate-pulse rounded-lg bg-slate-100" />
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="rounded-lg">
          <CardHeader className="flex-row items-center justify-between gap-3">
            <CardTitle>License Cost Breakdown</CardTitle>
            {highestCostMember ? (
              <Link
                className="inline-flex h-9 items-center justify-center rounded-lg border border-gray-200 bg-white px-3 text-sm font-medium text-slate-700 transition-colors hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8bd80b] focus-visible:ring-offset-2"
                href={`/cost-optimization?email=${encodeURIComponent(highestCostMember.upn)}`}
              >
                Open Cost Optimization
              </Link>
            ) : (
              <span className="inline-flex h-9 items-center rounded-lg border border-gray-200 bg-slate-50 px-3 text-sm font-medium text-slate-400">
                No cost data
              </span>
            )}
          </CardHeader>
          <CardContent>
            <div className="relative h-80">
              {chartsMounted ? (
                <ResponsiveContainer height="100%" width="100%">
                  <PieChart>
                    <Pie
                      data={costChartData}
                      dataKey="value"
                      innerRadius={78}
                      outerRadius={118}
                      paddingAngle={2}
                      stroke="#fff"
                      strokeWidth={2}
                    >
                      {costChartData.map((item, index) => (
                        <Cell
                          className="cursor-pointer focus:outline-none"
                          fill={["#4f46e5", "#0891b2", "#f59e0b", "#22c55e", "#ef4444"][index % 5]}
                          key={item.name}
                          onClick={() => {
                            window.location.href = `/cost-optimization?email=${encodeURIComponent(item.upn)}`;
                          }}
                        />
                      ))}
                    </Pie>
                    <Tooltip formatter={(value, _name, item) => [formatCurrency(Number(value)), `${item.payload.name}/mo`]} />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full animate-pulse rounded-lg bg-slate-100" />
              )}
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Total</p>
                <p className="mt-1 text-2xl font-semibold text-slate-950">{formatCurrency(totalCost)}/mo</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </section>
  );
}
