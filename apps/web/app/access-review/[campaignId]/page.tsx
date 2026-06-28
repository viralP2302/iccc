"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Bell, ExternalLink, PlayCircle, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, formatDateTime, type AccessReviewCampaignDetail } from "@/lib/api";

function badgeForStatus(status: string) {
  if (status === "submitted" || status === "completed") return "green";
  if (status === "in_progress" || status === "active") return "indigo";
  return "gray";
}

export default function AccessReviewCampaignPage({ params }: { params: { campaignId: string } }) {
  const [campaign, setCampaign] = useState<AccessReviewCampaignDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadCampaign = async () => {
    setLoading(true);
    setError(null);
    try {
      setCampaign(await api.getAccessReviewCampaign(params.campaignId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load campaign.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCampaign();
  }, [params.campaignId]);

  const stats = useMemo(() => {
    if (!campaign) return null;
    return [
      ["Managers", campaign.assignment_count, "Review assignments"],
      ["Access Items", campaign.item_count, "Apps and licences"],
      ["Decided", campaign.decided_count, `${campaign.progress_pct}% complete`],
      ["Pending Revokes", campaign.pending_revoke_count, "Ready for case creation"],
    ];
  }, [campaign]);

  const remind = async (assignmentId: string) => {
    setMessage(null);
    setError(null);
    try {
      const result = await api.remindAccessReviewAssignment(assignmentId);
      setMessage(result.message);
      await loadCampaign();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to record reminder.");
    }
  };

  const executeRevokes = async () => {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await api.executeAccessReviewRevokes(params.campaignId);
      setCampaign(result.campaign);
      setMessage(
        result.created_cases.length
          ? `Created revoke cases: ${result.created_cases.join(", ")}`
          : "No pending revoke decisions were waiting for execution.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to execute revokes.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <div className="rounded-2xl border border-white/70 bg-white/80 p-8 text-sm text-slate-500">Loading access review campaign...</div>;
  }

  if (!campaign) {
    return <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-sm text-rose-700">{error || "Campaign not found."}</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <Link href="/access-review" className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 hover:text-[#2f4700]">
            <ArrowLeft className="h-4 w-4" />
            Back to campaigns
          </Link>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <h2 className="text-2xl font-semibold text-slate-950">{campaign.name}</h2>
            <Badge variant={badgeForStatus(campaign.status) as "green" | "indigo" | "gray"}>{campaign.status}</Badge>
          </div>
          <p className="mt-2 text-sm text-slate-600">
            Scope: {campaign.scope_type}{campaign.scope_value ? ` - ${campaign.scope_value}` : ""} · Due {formatDateTime(campaign.due_date)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]"
            onClick={loadCampaign}
            variant="outline"
          >
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Button disabled={busy || campaign.pending_revoke_count === 0} onClick={executeRevokes}>
            <PlayCircle className="mr-2 h-4 w-4" />
            Execute Revokes
          </Button>
        </div>
      </div>

      {message ? <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</div> : null}
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

      {stats ? (
        <div className="grid gap-4 md:grid-cols-4">
          {stats.map(([label, value, detail]) => (
            <Card key={String(label)}>
              <CardContent className="p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">{label}</p>
                <p className="mt-3 text-3xl font-semibold text-slate-950">{value}</p>
                <p className="mt-1 text-xs text-slate-500">{detail}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Manager progress</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Reviewer</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Progress</TableHead>
                  <TableHead>Reviewees</TableHead>
                  <TableHead>Revokes</TableHead>
                  <TableHead>Reminder</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {campaign.assignments.map((assignment) => (
                  <TableRow key={assignment.id}>
                    <TableCell>
                      <p className="font-semibold text-slate-950">{assignment.reviewer_name}</p>
                      <p className="text-xs text-slate-500">{assignment.reviewer_email}</p>
                    </TableCell>
                    <TableCell>
                      <Badge variant={badgeForStatus(assignment.status) as "green" | "indigo" | "gray"}>{assignment.status}</Badge>
                    </TableCell>
                    <TableCell className="min-w-44">
                      <div className="flex items-center gap-2">
                        <Progress value={assignment.progress_pct} />
                        <span className="w-10 text-right text-xs font-medium text-slate-500">{assignment.progress_pct}%</span>
                      </div>
                    </TableCell>
                    <TableCell>{assignment.reviewee_count}</TableCell>
                    <TableCell>{assignment.revoke_count}</TableCell>
                    <TableCell>{assignment.reminder_count ? `${assignment.reminder_count} sent` : "Not sent"}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button variant="outline" size="sm" onClick={() => remind(assignment.id)}>
                          <Bell className="mr-2 h-4 w-4" />
                          Remind
                        </Button>
                        <Link
                          href={`/access-review/my-reviews/${assignment.id}`}
                          className="inline-flex h-9 items-center justify-center rounded-lg bg-[#1b1b1a] px-3 text-sm font-medium text-white transition hover:bg-[#292927]"
                        >
                          Open <ExternalLink className="ml-2 h-4 w-4" />
                        </Link>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Revoke execution queue</CardTitle>
        </CardHeader>
        <CardContent>
          {campaign.revoke_queue.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
              No revoke decisions are waiting for execution.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>User</TableHead>
                    <TableHead>Application</TableHead>
                    <TableHead>Reviewer note</TableHead>
                    <TableHead>AI reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {campaign.revoke_queue.map((item) => (
                    <TableRow key={item.id}>
                      <TableCell>
                        <p className="font-semibold text-slate-950">{item.reviewee_name}</p>
                        <p className="text-xs text-slate-500">{item.reviewee_email}</p>
                      </TableCell>
                      <TableCell>{item.application}</TableCell>
                      <TableCell>{item.decision_note || "No note provided"}</TableCell>
                      <TableCell className="max-w-md text-slate-600">{item.ai_reason}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
