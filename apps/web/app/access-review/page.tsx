"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { CalendarDays, ClipboardCheck, Plus, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, formatDateTime, type AccessReviewCampaignSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

const scopeOptions = [
  { label: "All approved access", value: "all" },
  { label: "Single user", value: "user" },
  { label: "Manager scope", value: "manager" },
  { label: "Group/department keyword", value: "group" },
];

function statusBadge(status: string) {
  if (status === "completed") return "green";
  if (status === "draft") return "gray";
  return "indigo";
}

export default function AccessReviewPage() {
  const [campaigns, setCampaigns] = useState<AccessReviewCampaignSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "Q2 2026 Access Recertification",
    scope_type: "all",
    scope_value: "",
    due_date: "",
  });

  const loadCampaigns = async () => {
    setLoading(true);
    setError(null);
    try {
      setCampaigns(await api.getAccessReviewCampaigns());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load access review campaigns.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCampaigns();
  }, []);

  const activeCampaigns = useMemo(() => campaigns.filter((item) => item.status !== "completed"), [campaigns]);
  const completedCampaigns = useMemo(() => campaigns.filter((item) => item.status === "completed"), [campaigns]);
  const totals = useMemo(
    () => ({
      campaigns: campaigns.length,
      reviewers: campaigns.reduce((sum, item) => sum + item.assignment_count, 0),
      items: campaigns.reduce((sum, item) => sum + item.item_count, 0),
      revokes: campaigns.reduce((sum, item) => sum + item.pending_revoke_count, 0),
    }),
    [campaigns],
  );

  const submitCampaign = async () => {
    setCreating(true);
    setError(null);
    try {
      const created = await api.createAccessReviewCampaign({
        name: form.name,
        scope_type: form.scope_type as "all" | "user" | "manager" | "group",
        scope_value: form.scope_value || null,
        due_date: form.due_date ? new Date(form.due_date).toISOString() : null,
        status: "active",
      });
      setCreateOpen(false);
      setCampaigns((current) => [created, ...current]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create campaign.");
    } finally {
      setCreating(false);
    }
  };

  const seedDemo = async () => {
    setError(null);
    try {
      await api.seedAccessReviewDemo();
      await loadCampaigns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo seed failed. Confirm DEMO_MODE=true on the API.");
    }
  };

  const deleteDraft = async (campaignId: string) => {
    setError(null);
    try {
      await api.deleteAccessReviewCampaign(campaignId);
      setCampaigns((current) => current.filter((item) => item.id !== campaignId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Only draft campaigns can be deleted.");
    }
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#5f9200]">Security governance</p>
          <h2 className="mt-2 text-2xl font-semibold text-slate-950">Access Reviews</h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
            Launch manager recertification campaigns, track review progress, and convert revoke decisions into standard IAM cases.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={seedDemo}>
            <ShieldCheck className="mr-2 h-4 w-4" />
            Seed Demo
          </Button>
          <Button
            className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]"
            onClick={loadCampaigns}
            variant="outline"
          >
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="mr-2 h-4 w-4" />
            New Campaign
          </Button>
        </div>
      </section>

      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

      <div className="grid gap-4 md:grid-cols-4">
        {[
          ["Campaigns", totals.campaigns, "Active and historical reviews"],
          ["Reviewers", totals.reviewers, "Managers assigned"],
          ["Items", totals.items, "Access records in scope"],
          ["Pending Revokes", totals.revokes, "Ready for case creation"],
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

      <CampaignTable
        title="Active campaigns"
        campaigns={activeCampaigns}
        loading={loading}
        onDeleteDraft={deleteDraft}
      />
      <CampaignTable
        title="Completed campaigns"
        campaigns={completedCampaigns}
        loading={loading}
        onDeleteDraft={deleteDraft}
      />

      {createOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 px-4 backdrop-blur-sm">
          <div className="w-full max-w-xl rounded-2xl border border-white/70 bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-slate-950">Create access review campaign</h3>
                <p className="mt-1 text-sm text-slate-500">Builds reviewer assignments from approved access requests.</p>
              </div>
              <Button variant="ghost" onClick={() => setCreateOpen(false)}>Cancel</Button>
            </div>
            <div className="mt-5 space-y-4">
              <label className="block text-sm font-medium text-slate-700">
                Campaign name
                <Input className="mt-2" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
              </label>
              <label className="block text-sm font-medium text-slate-700">
                Scope
                <Select
                  className="mt-2"
                  options={scopeOptions}
                  value={form.scope_type}
                  onChange={(event) => setForm({ ...form, scope_type: event.target.value })}
                />
              </label>
              <label className="block text-sm font-medium text-slate-700">
                Scope value
                <Input
                  className="mt-2"
                  placeholder="Optional email, manager UPN, department, or group keyword"
                  value={form.scope_value}
                  onChange={(event) => setForm({ ...form, scope_value: event.target.value })}
                />
              </label>
              <label className="block text-sm font-medium text-slate-700">
                Due date
                <Input
                  className="mt-2"
                  type="date"
                  value={form.due_date}
                  onChange={(event) => setForm({ ...form, due_date: event.target.value })}
                />
              </label>
            </div>
            <div className="mt-6 flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCreateOpen(false)}>Close</Button>
              <Button disabled={creating || form.name.trim().length < 3} onClick={submitCampaign}>
                {creating ? "Creating..." : "Create Campaign"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function CampaignTable({
  title,
  campaigns,
  loading,
  onDeleteDraft,
}: {
  title: string;
  campaigns: AccessReviewCampaignSummary[];
  loading: boolean;
  onDeleteDraft: (campaignId: string) => void;
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-3">
        <CardTitle>{title}</CardTitle>
        <Badge variant="outline">{campaigns.length} campaigns</Badge>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Loading campaigns...</div>
        ) : campaigns.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">No campaigns in this section.</div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Campaign</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Progress</TableHead>
                  <TableHead>Reviewers</TableHead>
                  <TableHead>Items</TableHead>
                  <TableHead>Due</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {campaigns.map((campaign) => (
                  <TableRow key={campaign.id}>
                    <TableCell>
                      <Link className="font-semibold text-slate-950 hover:text-[#2f4700]" href={`/access-review/${campaign.id}`}>
                        {campaign.name}
                      </Link>
                      <p className="mt-1 text-xs text-slate-500">{campaign.scope_type}{campaign.scope_value ? ` - ${campaign.scope_value}` : ""}</p>
                    </TableCell>
                    <TableCell>
                      <Badge variant={statusBadge(campaign.status) as "green" | "gray" | "indigo"}>{campaign.status}</Badge>
                    </TableCell>
                    <TableCell className="min-w-40">
                      <div className="flex items-center gap-2">
                        <Progress value={campaign.progress_pct} />
                        <span className="w-10 text-right text-xs font-medium text-slate-500">{campaign.progress_pct}%</span>
                      </div>
                    </TableCell>
                    <TableCell>{campaign.assignment_count}</TableCell>
                    <TableCell>{campaign.item_count}</TableCell>
                    <TableCell>
                      <span className="inline-flex items-center gap-1 text-sm text-slate-600">
                        <CalendarDays className="h-4 w-4 text-slate-400" />
                        {formatDateTime(campaign.due_date)}
                      </span>
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Link
                          href={`/access-review/${campaign.id}`}
                          className="inline-flex h-9 items-center justify-center rounded-lg border border-gray-200 bg-white px-3 text-sm font-medium text-slate-700 transition hover:bg-gray-50"
                        >
                          Open
                        </Link>
                        {campaign.status === "draft" ? (
                          <Button
                            aria-label={`Delete draft ${campaign.name}`}
                            size="icon"
                            variant="ghost"
                            onClick={() => onDeleteDraft(campaign.id)}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        ) : null}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
