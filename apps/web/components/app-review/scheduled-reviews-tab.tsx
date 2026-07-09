"use client";

import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { Bell, CalendarClock, ChevronDown, ChevronRight, Download, FileText, Pause, Play, Plus, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineLoading, Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CreateScheduleModal } from "@/components/app-review/create-schedule-modal";
import { cn } from "@/lib/utils";
import {
  api,
  formatDateTime,
  type ReviewCadence,
  type ReviewScheduleDetail,
  type ReviewScheduleRun,
  type ReviewScheduleSummary,
} from "@/lib/api";

const CADENCE_LABEL: Record<ReviewCadence, string> = {
  one_time: "One-time",
  every_2_days: "Every 2 days",
  monthly: "Monthly",
  every_3_months: "Every 3 months",
  every_6_months: "Every 6 months",
  yearly: "Yearly",
};

function statusBadge(status: string): "green" | "gray" | "indigo" | "yellow" | "red" {
  if (status === "active") return "green";
  if (status === "paused") return "yellow";
  if (status === "completed") return "gray";
  return "gray";
}

function NextRunCell({ schedule }: { schedule: ReviewScheduleSummary }) {
  if (!schedule.next_run_at) {
    return <span className="text-sm text-slate-400">—</span>;
  }
  // An active schedule whose next run is already in the past means the run was
  // missed (service was down at the scheduled time). It is NOT auto-run; surface
  // it as "Overdue" so the admin can trigger it with "Run now".
  const isOverdue = schedule.status === "active" && new Date(schedule.next_run_at).getTime() <= Date.now();
  return (
    <span className="inline-flex flex-col gap-1 text-sm text-slate-600">
      <span className="inline-flex items-center gap-1">
        <CalendarClock className={cn("h-4 w-4", isOverdue ? "text-amber-500" : "text-slate-400")} />
        {formatDateTime(schedule.next_run_at)}
      </span>
      {isOverdue ? (
        <Badge variant="yellow" title="This run was missed (service was down at the scheduled time). Click 'Run now' to run it.">
          Overdue · run now
        </Badge>
      ) : null}
    </span>
  );
}

function RunStatusBadge({ status }: { status: string }) {
  if (status === "completed") return <Badge variant="green">Completed</Badge>;
  if (status === "failed") return <Badge variant="red">Failed</Badge>;
  if (status === "building") return <Badge variant="yellow">Running</Badge>;
  return <Badge variant="gray">{status}</Badge>;
}

function VerdictPills({ run }: { run: ReviewScheduleRun | null }) {
  if (!run) return <span className="text-xs text-slate-400">Not run yet</span>;
  if (run.status === "building") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-amber-600">
        <Spinner size={12} className="text-amber-600" /> running…
      </span>
    );
  }
  if (run.status === "failed") return <Badge variant="red">failed</Badge>;
  return (
    <div className="flex flex-wrap gap-1">
      <span className="inline-flex items-center rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">{run.safe_count} safe</span>
      <span className="inline-flex items-center rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">{run.flag_count} flag</span>
      <span className="inline-flex items-center rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700">{run.manual_count} manual</span>
    </div>
  );
}

export function ScheduledReviewsTab() {
  const [schedules, setSchedules] = useState<ReviewScheduleSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);

  const load = async () => {
    setError(null);
    try {
      setSchedules(await api.listReviewSchedules());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load schedules.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  // Poll while any schedule has a run building so verdict counts fill in.
  const hasBuilding = schedules.some((s) => s.latest_run?.status === "building");
  useEffect(() => {
    if (!hasBuilding) return;
    const t = setInterval(() => void load(), 4000);
    return () => clearInterval(t);
  }, [hasBuilding]);

  const runNow = async (id: string) => {
    setBusyId(id);
    setError(null);
    try {
      await api.runReviewScheduleNow(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to run schedule.");
    } finally {
      setBusyId(null);
    }
  };

  const sendTest = async (s: ReviewScheduleSummary) => {
    setBusyId(s.id);
    setError(null);
    setNotice(null);
    try {
      const res = await api.sendReviewScheduleTestNotification(s.id);
      const ok = res.teams.ok || res.email.ok;
      setNotice({
        tone: ok ? "ok" : "warn",
        text: ok
          ? `Test notification sent to ${res.owner_email} — Teams: ${res.teams.ok ? "sent" : "skipped"}, Email: ${res.email.ok ? "sent" : "skipped"}.`
          : `Could not deliver to ${res.owner_email}. Teams: ${res.teams.message}. Email: ${res.email.message}.`,
      });
    } catch (err) {
      setNotice({ tone: "warn", text: err instanceof Error ? err.message : "Unable to send test notification." });
    } finally {
      setBusyId(null);
    }
  };

  const togglePause = async (s: ReviewScheduleSummary) => {
    setBusyId(s.id);
    setError(null);
    try {
      await api.updateReviewSchedule(s.id, { status: s.status === "paused" ? "active" : "paused" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update schedule.");
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (id: string) => {
    setBusyId(id);
    setError(null);
    try {
      await api.deleteReviewSchedule(id);
      setSchedules((cur) => cur.filter((s) => s.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to delete schedule.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}
      {notice ? (
        <div
          className={cn(
            "rounded-xl border px-4 py-3 text-sm",
            notice.tone === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-amber-200 bg-amber-50 text-amber-800",
          )}
        >
          {notice.text}
        </div>
      ) : null}

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <CardTitle>Scheduled reviews</CardTitle>
            <Badge variant="outline">{schedules.length} total</Badge>
          </div>
          <Button size="sm" onClick={() => setShowCreate(true)}>
            <Plus className="mr-1.5 h-4 w-4" /> Schedule a review
          </Button>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex justify-center rounded-xl border border-dashed border-slate-200 p-8">
              <InlineLoading label="Loading schedules…" />
            </div>
          ) : schedules.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
              No scheduled reviews yet. Click &ldquo;Schedule a review&rdquo; to automate app reviews on a cadence.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-8"></TableHead>
                    <TableHead>Schedule</TableHead>
                    <TableHead>Owner</TableHead>
                    <TableHead>Apps</TableHead>
                    <TableHead>Cadence</TableHead>
                    <TableHead>Next run</TableHead>
                    <TableHead>Latest result</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {schedules.map((s) => (
                    <Fragment key={s.id}>
                      <TableRow>
                        <TableCell>
                          <button type="button" onClick={() => setExpanded(expanded === s.id ? null : s.id)} className="text-slate-400 hover:text-slate-700">
                            {expanded === s.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                          </button>
                        </TableCell>
                        <TableCell>
                          <span className="font-semibold text-slate-900">{s.name}</span>
                          <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                            <span>by {s.created_by_name}</span>
                            {(s.run_count ?? 0) > 0 ? (
                              <>
                                <span aria-hidden>·</span>
                                <button
                                  type="button"
                                  onClick={() => setExpanded(expanded === s.id ? null : s.id)}
                                  className="inline-flex items-center gap-1 font-medium text-[#4f7800] hover:underline"
                                  title="View all reports for this schedule"
                                >
                                  <FileText className="h-3 w-3" />
                                  {s.run_count} {s.run_count === 1 ? "report" : "reports"}
                                </button>
                              </>
                            ) : null}
                          </p>
                        </TableCell>
                        <TableCell>
                          <span className="text-sm text-slate-700">{s.owner_name}</span>
                          <p className="text-[11px] text-slate-400">{s.owner_email}</p>
                        </TableCell>
                        <TableCell className="text-sm text-slate-700">{s.app_count}</TableCell>
                        <TableCell>
                          <Badge variant="outline">{CADENCE_LABEL[s.cadence] ?? s.cadence}</Badge>
                        </TableCell>
                        <TableCell>
                          <NextRunCell schedule={s} />
                        </TableCell>
                        <TableCell><VerdictPills run={s.latest_run} /></TableCell>
                        <TableCell><Badge variant={statusBadge(s.status)}>{s.status}</Badge></TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-1">
                            <Button size="sm" variant="outline" disabled={busyId === s.id} onClick={() => void runNow(s.id)}>
                              {busyId === s.id ? <Spinner size={14} /> : "Run now"}
                            </Button>
                            <Button size="icon" variant="ghost" aria-label="Send test notification" title="Send test notification to owner" disabled={busyId === s.id} onClick={() => void sendTest(s)}>
                              <Bell className="h-4 w-4" />
                            </Button>
                            {s.status !== "completed" ? (
                              <Button size="icon" variant="ghost" aria-label="Pause/Resume" disabled={busyId === s.id} onClick={() => void togglePause(s)}>
                                {s.status === "paused" ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
                              </Button>
                            ) : null}
                            <Button size="icon" variant="ghost" aria-label="Delete" disabled={busyId === s.id} onClick={() => void remove(s.id)}>
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                      {expanded === s.id ? (
                        <TableRow>
                          <TableCell colSpan={9} className="bg-slate-50/60">
                            <ScheduleDetailPanel scheduleId={s.id} />
                          </TableCell>
                        </TableRow>
                      ) : null}
                    </Fragment>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate ? (
        <CreateScheduleModal
          onClose={() => setShowCreate(false)}
          onCreated={() => {
            setShowCreate(false);
            void load();
          }}
        />
      ) : null}
    </div>
  );
}

function ScheduleDetailPanel({ scheduleId }: { scheduleId: string }) {
  const [detail, setDetail] = useState<ReviewScheduleDetail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getReviewSchedule(scheduleId)
      .then((d) => active && setDetail(d))
      .catch(() => active && setDetail(null))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [scheduleId]);

  if (loading) return <div className="py-4"><InlineLoading label="Loading detail…" className="text-xs" size={14} /></div>;
  if (!detail) return <p className="py-3 text-xs text-slate-500">Unable to load detail.</p>;

  return (
    <div className="grid gap-6 py-3 lg:grid-cols-2">
      <div>
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Applications ({detail.apps.length})</p>
        <ul className="flex flex-wrap gap-1.5">
          {detail.apps.map((a) => (
            <li key={a.sp_object_id} className="rounded-md border border-gray-200 bg-white px-2 py-1 text-xs text-slate-600">
              {a.display_name}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
          Run history{detail.runs.length ? ` (${detail.runs.length})` : ""}
        </p>
        {detail.runs.length === 0 ? (
          <p className="text-xs text-slate-500">No runs yet.</p>
        ) : (
          <ul className="space-y-1.5">
            {detail.runs.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-2 rounded-md border border-gray-200 bg-white px-3 py-1.5 text-xs">
                <span className="flex items-center gap-2 text-slate-500">
                  <RunStatusBadge status={r.status} />
                  <span>{formatDateTime(r.triggered_at)} · {r.trigger_type}</span>
                </span>
                <span className="flex items-center gap-2">
                  <VerdictPills run={r} />
                  {r.campaign_id ? (
                    <>
                      <Link href={`/app-review/${r.campaign_id}`} className="font-medium text-[#2f4700] hover:underline">
                        Open
                      </Link>
                      {r.status === "completed" ? (
                        <a
                          href={api.reviewCampaignExportUrl(r.campaign_id)}
                          className="inline-flex items-center gap-1 font-medium text-slate-500 hover:text-slate-800 hover:underline"
                        >
                          <Download className="h-3.5 w-3.5" /> CSV
                        </a>
                      ) : null}
                    </>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
