"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { CalendarClock, CalendarDays, Database, Globe, Layers, ListChecks, Plus, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { InlineLoading, Spinner } from "@/components/ui/spinner";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ScheduledReviewsTab } from "@/components/app-review/scheduled-reviews-tab";
import { SecurityChecklistTab } from "@/components/app-review/security-checklist-tab";
import { cn } from "@/lib/utils";
import { api, formatDateTime, type AppReviewCampaignSummary, type AppReviewScope } from "@/lib/api";

type AppReviewTab = "campaigns" | "scheduled" | "checklist";

const TABS: Array<{ key: AppReviewTab; label: string; icon: typeof ListChecks }> = [
  { key: "campaigns", label: "Campaigns", icon: ListChecks },
  { key: "scheduled", label: "Scheduled reviews", icon: CalendarClock },
  { key: "checklist", label: "Security checklist", icon: ShieldCheck },
];

const SCOPE_LABEL: Record<AppReviewScope, string> = {
  sso_enabled: "SSO-enabled apps",
  all_applications: "All applications",
};

function formatSsoBreakdown(breakdown: Record<string, number> | undefined): string {
  if (!breakdown) return "";
  const order: Array<[string, string]> = [
    ["saml", "SAML"],
    ["oidc", "OIDC"],
    ["password", "Password"],
  ];
  const parts = order
    .filter(([key]) => (breakdown[key] ?? 0) > 0)
    .map(([key, label]) => `${label} ${breakdown[key]}`);
  return parts.join(" / ");
}

function statusBadge(status: string): "green" | "gray" | "indigo" | "yellow" | "red" {
  if (status === "completed") return "green";
  if (status === "building") return "yellow";
  if (status === "failed") return "red";
  if (status === "active") return "indigo";
  return "gray";
}

export default function AppReviewPage() {
  const router = useRouter();
  const [campaigns, setCampaigns] = useState<AppReviewCampaignSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [createScope, setCreateScope] = useState<AppReviewScope | null>(null);
  const [chooserScope, setChooserScope] = useState<AppReviewScope | null>(null);
  const [form, setForm] = useState({ name: "", due_date: "" });
  const [activeTab, setActiveTab] = useState<AppReviewTab>("campaigns");
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadCampaigns = async () => {
    setError(null);
    try {
      setCampaigns(await api.getAppReviewCampaigns());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load application review campaigns.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCampaigns();
  }, []);

  // While any campaign is building its snapshot from Graph, poll so the UI advances.
  const hasBuilding = useMemo(() => campaigns.some((c) => c.status === "building"), [campaigns]);
  useEffect(() => {
    if (hasBuilding && !pollRef.current) {
      pollRef.current = setInterval(() => void loadCampaigns(), 4000);
    }
    if (!hasBuilding && pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [hasBuilding]);

  const totals = useMemo(
    () => ({
      campaigns: campaigns.length,
      apps: campaigns.reduce((sum, c) => sum + c.app_count, 0),
      pending: campaigns.reduce((sum, c) => sum + c.pending_remediation_count, 0),
    }),
    [campaigns],
  );

  // Most recently synced campaign for a scope — the "cached" view target.
  const latestForScope = (scope: AppReviewScope): AppReviewCampaignSummary | undefined =>
    campaigns
      .filter((c) => c.app_scope === scope && !!c.snapshot_completed_at)
      .sort(
        (a, b) => new Date(b.snapshot_completed_at ?? 0).getTime() - new Date(a.snapshot_completed_at ?? 0).getTime(),
      )[0];

  const openCreate = (scope: AppReviewScope) => {
    const month = new Date().toLocaleString("en-US", { month: "long", year: "numeric" });
    setChooserScope(null);
    setCreateScope(scope);
    setForm({ name: `${month} ${SCOPE_LABEL[scope]} review`, due_date: "" });
  };

  const handleStart = (scope: AppReviewScope) => {
    // Offer cached vs fresh only when a prior synced snapshot exists; otherwise go straight to fresh.
    if (latestForScope(scope)) setChooserScope(scope);
    else openCreate(scope);
  };

  const submitCampaign = async () => {
    if (!createScope) return;
    setCreating(true);
    setError(null);
    try {
      const created = await api.createAppReviewCampaign({
        name: form.name,
        app_scope: createScope,
        due_date: form.due_date ? new Date(form.due_date).toISOString() : null,
      });
      setCreateScope(null);
      setCampaigns((current) => [created, ...current]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start campaign.");
    } finally {
      setCreating(false);
    }
  };

  const deleteCampaign = async (campaignId: string) => {
    setError(null);
    try {
      await api.deleteAppReviewCampaign(campaignId);
      setCampaigns((current) => current.filter((c) => c.id !== campaignId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to delete campaign.");
    }
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#5f9200]">Security governance</p>
          <h2 className="mt-2 text-2xl font-semibold text-slate-950">Application Review</h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
            Certify who can reach each enterprise application. Start a campaign to snapshot apps, their owners, and the
            users &amp; groups assigned to them, then approve, reject, or move direct access.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {activeTab === "campaigns" ? (
            <Button variant="outline" onClick={() => void loadCampaigns()}>
              <RefreshCw className="mr-2 h-4 w-4" />
              Refresh
            </Button>
          ) : null}
        </div>
      </section>

      <div className="flex flex-wrap gap-1 rounded-xl border border-gray-200 bg-white p-1">
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              className={cn(
                "inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition",
                active ? "bg-[#eef7dc] text-[#2f4700]" : "text-slate-500 hover:bg-slate-50 hover:text-slate-800",
              )}
            >
              <Icon className="h-4 w-4" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "scheduled" ? <ScheduledReviewsTab /> : null}
      {activeTab === "checklist" ? <SecurityChecklistTab /> : null}

      {activeTab === "campaigns" ? (
      <>
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

      <div className="grid gap-4 md:grid-cols-2">
        <StartCard
          headline
          icon={<Globe className="h-5 w-5" />}
          title="SSO-enabled apps"
          description="Every app people sign into via Entra - SAML plus OIDC/OAuth apps. This is the recommended monthly scope."
          onStart={() => handleStart("sso_enabled")}
        />
        <StartCard
          icon={<Layers className="h-5 w-5" />}
          title="All applications"
          description="Broader scope: every enterprise application in the tenant, including those without SSO."
          onStart={() => handleStart("all_applications")}
        />
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        {[
          ["Campaigns", totals.campaigns, "Application reviews run"],
          ["Apps reviewed", totals.apps, "Across all campaigns"],
          ["Pending remediations", totals.pending, "Direct-access cases to create"],
        ].map(([label, value, detail]) => (
          <Card key={String(label)}>
            <CardContent className="p-5">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">{label}</p>
              <p className="mt-3 text-3xl font-semibold text-slate-950">{value}</p>
              <p className="mt-1 text-xs text-slate-500">{detail}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-3">
          <CardTitle>Campaigns</CardTitle>
          <Badge variant="outline">{campaigns.length} total</Badge>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex justify-center rounded-xl border border-dashed border-slate-200 p-8">
              <InlineLoading label="Loading campaigns…" />
            </div>
          ) : campaigns.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
              No campaigns yet. Start one from a scope card above.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Campaign</TableHead>
                    <TableHead>Scope</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Apps</TableHead>
                    <TableHead>Progress</TableHead>
                    <TableHead>Due</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {campaigns.map((campaign) => {
                    const building = campaign.status === "building";
                    return (
                      <TableRow key={campaign.id}>
                        <TableCell>
                          <Link className="font-semibold text-slate-950 hover:text-[#2f4700]" href={`/app-review/${campaign.id}`}>
                            {campaign.name}
                          </Link>
                          <p className="mt-1 text-xs text-slate-500">by {campaign.created_by_name}</p>
                          {campaign.snapshot_completed_at ? (
                            <p className="mt-0.5 text-[11px] text-slate-400">Last synced {formatDateTime(campaign.snapshot_completed_at)}</p>
                          ) : null}
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline">{SCOPE_LABEL[campaign.app_scope] ?? campaign.app_scope}</Badge>
                        </TableCell>
                        <TableCell>
                          <span className="inline-flex items-center gap-1.5">
                            {building ? <Spinner size={14} className="text-amber-600" /> : null}
                            <Badge variant={statusBadge(campaign.status)}>{campaign.status}</Badge>
                          </span>
                          {campaign.status === "failed" && campaign.snapshot_error ? (
                            <p className="mt-1 max-w-[220px] truncate text-xs text-rose-600" title={campaign.snapshot_error}>
                              {campaign.snapshot_error}
                            </p>
                          ) : null}
                        </TableCell>
                        <TableCell>
                          {building ? (
                            <span className="text-slate-400">building…</span>
                          ) : (
                            <div>
                              <span className="font-medium text-slate-800">{campaign.app_count}</span>
                              {formatSsoBreakdown(campaign.sso_type_breakdown) ? (
                                <p className="mt-0.5 text-[11px] text-slate-400">{formatSsoBreakdown(campaign.sso_type_breakdown)}</p>
                              ) : null}
                            </div>
                          )}
                        </TableCell>
                        <TableCell className="min-w-40">
                          <div className="flex items-center gap-2">
                            <Progress value={campaign.progress_pct} />
                            <span className="w-10 text-right text-xs font-medium text-slate-500">{campaign.progress_pct}%</span>
                          </div>
                        </TableCell>
                        <TableCell>
                          <span className="inline-flex items-center gap-1 text-sm text-slate-600">
                            <CalendarDays className="h-4 w-4 text-slate-400" />
                            {formatDateTime(campaign.due_date)}
                          </span>
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-2">
                            <Link
                              href={`/app-review/${campaign.id}`}
                              className="inline-flex h-9 items-center justify-center rounded-lg border border-gray-200 bg-white px-3 text-sm font-medium text-slate-700 transition hover:bg-gray-50"
                            >
                              Open
                            </Link>
                            <Button aria-label={`Delete ${campaign.name}`} size="icon" variant="ghost" onClick={() => void deleteCampaign(campaign.id)}>
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {chooserScope ? (
        (() => {
          const latest = latestForScope(chooserScope);
          return (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 px-4 backdrop-blur-sm">
              <div className="w-full max-w-2xl rounded-2xl border border-white/70 bg-white p-6 shadow-2xl">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <h3 className="text-lg font-semibold text-slate-950">{SCOPE_LABEL[chooserScope]}</h3>
                    <p className="mt-1 text-sm text-slate-500">View the last synced snapshot instantly, or pull fresh data from Microsoft Graph.</p>
                  </div>
                  <Button variant="ghost" onClick={() => setChooserScope(null)}>Cancel</Button>
                </div>
                <div className="mt-5 grid gap-4 sm:grid-cols-2">
                  <button
                    type="button"
                    onClick={() => latest && router.push(`/app-review/${latest.id}`)}
                    className="flex flex-col items-start gap-3 rounded-xl border border-gray-200 bg-white p-5 text-left transition hover:border-[#a9d466] hover:bg-[#f7fce9]"
                  >
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#eef7dc] text-[#2f4700]">
                      <Database className="h-5 w-5" />
                    </span>
                    <span className="text-base font-semibold text-slate-950">View last synced</span>
                    <span className="text-sm leading-6 text-slate-600">Opens the cached snapshot — no waiting.</span>
                    <span className="mt-auto text-xs font-medium text-slate-400">
                      {latest?.snapshot_completed_at ? `Synced ${formatDateTime(latest.snapshot_completed_at)} · ${latest.app_count} apps` : "No snapshot yet"}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => openCreate(chooserScope)}
                    className="flex flex-col items-start gap-3 rounded-xl border border-gray-200 bg-white p-5 text-left transition hover:border-[#a9d466] hover:bg-[#f7fce9]"
                  >
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#eef7dc] text-[#2f4700]">
                      <RefreshCw className="h-5 w-5" />
                    </span>
                    <span className="text-base font-semibold text-slate-950">Sync latest</span>
                    <span className="text-sm leading-6 text-slate-600">Starts a new campaign with a fresh Graph pull.</span>
                    <span className="mt-auto text-xs font-medium text-slate-400">Takes a few minutes · runs in the background</span>
                  </button>
                </div>
              </div>
            </div>
          );
        })()
      ) : null}

      {createScope ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 px-4 backdrop-blur-sm">
          <div className="w-full max-w-xl rounded-2xl border border-white/70 bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-slate-950">Start {SCOPE_LABEL[createScope].toLowerCase()} review</h3>
                <p className="mt-1 text-sm text-slate-500">
                  We&apos;ll snapshot the apps, owners, and assignments from Microsoft Graph in the background.
                </p>
              </div>
              <Button variant="ghost" onClick={() => setCreateScope(null)}>Cancel</Button>
            </div>
            <div className="mt-5 space-y-4">
              <label className="block text-sm font-medium text-slate-700">
                Campaign name
                <Input className="mt-2" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
              </label>
              <label className="block text-sm font-medium text-slate-700">
                Due date
                <Input className="mt-2" type="date" value={form.due_date} onChange={(event) => setForm({ ...form, due_date: event.target.value })} />
              </label>
            </div>
            <div className="mt-6 flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCreateScope(null)}>Close</Button>
              <Button disabled={creating || form.name.trim().length < 3} onClick={() => void submitCampaign()}>
                {creating ? "Starting..." : "Start campaign"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}
      </>
      ) : null}
    </div>
  );
}

function StartCard({
  icon,
  title,
  description,
  onStart,
  headline,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  onStart: () => void;
  headline?: boolean;
}) {
  return (
    <Card className={headline ? "border-[#d4ec9d] bg-[#f7fce9]" : ""}>
      <CardContent className="flex h-full flex-col p-5">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-white text-[#2f4700] shadow-sm">{icon}</span>
          <div className="flex items-center gap-2">
            <h3 className="text-base font-semibold text-slate-950">{title}</h3>
            {headline ? <Badge variant="indigo">Recommended</Badge> : null}
          </div>
        </div>
        <p className="mt-3 flex-1 text-sm leading-6 text-slate-600">{description}</p>
        <Button className="mt-4 self-start" onClick={onStart}>
          <Plus className="mr-2 h-4 w-4" />
          Start review
        </Button>
      </CardContent>
    </Card>
  );
}
