"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api, type CaseRecord, formatDateTime, formatRequestLabel, formatRelativeTime, toTitleLabel } from "@/lib/api";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME } from "@/lib/runtime-config";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { StatusBadge } from "@/components/ui/status-badge";

// Temporary until Entra SSO session is enforced.
const ACTOR = {
  actor_email: DEFAULT_OPERATOR_EMAIL,
  actor_name: DEFAULT_OPERATOR_NAME,
};

export default function CaseDetailPage({ params }: { params: { caseNumber: string } }) {
  const [caseData, setCaseData] = useState<CaseRecord | null>(null);
  const [allCases, setAllCases] = useState<CaseRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setLoadError(null);
    Promise.all([api.getCase(params.caseNumber), api.getCases()])
      .then(([detail, cases]) => {
        setCaseData(detail);
        setAllCases(cases);
      })
      .catch((error: Error) => {
        console.error(error);
        setCaseData(null);
        setAllCases([]);
        setLoadError(error.message || "Unable to load this case from the workflow database.");
      })
      .finally(() => setLoading(false));
  }, [params.caseNumber]);

  // Computed before any early return so the hook order stays stable across
  // renders (rules-of-hooks); guards for the not-yet-loaded / error state.
  const relatedCases = useMemo(
    () =>
      caseData
        ? allCases
            .filter((item) => item.employee_department === caseData.employee_department && item.case_number !== caseData.case_number)
            .slice(0, 3)
        : [],
    [allCases, caseData],
  );

  if (loading) {
    return (
      <Card>
        <CardContent className="p-8 text-sm text-slate-500">Loading case from the workflow database...</CardContent>
      </Card>
    );
  }

  if (loadError || !caseData) {
    return (
      <Card>
        <CardContent className="space-y-4 p-8">
          <div>
            <h1 className="text-xl font-semibold text-slate-950">Case not available</h1>
            <p className="mt-2 text-sm text-slate-500">{loadError || "This case was not returned by the backend."}</p>
          </div>
          <Link className={buttonVariants({ size: "sm", variant: "outline" })} href="/cases">
            Back to cases
          </Link>
        </CardContent>
      </Card>
    );
  }

  const timeline = [
    { title: "Submitted", detail: `${caseData.requested_by_name} submitted the request`, time: formatDateTime(caseData.created_at) },
    {
      title: "Assigned",
      detail: `Assigned to ${caseData.assigned_to_name || "IAM queue"}`,
      time: formatDateTime(caseData.updated_at),
    },
    { title: "Under Review", detail: "Policy checks and approval routing started", time: formatDateTime(caseData.updated_at) },
    {
      title: "Awaiting Decision",
      detail: "Pending approver input",
      time: caseData.completed_at ? formatDateTime(caseData.completed_at) : formatRelativeTime(caseData.sla_due_at),
    },
  ];

  const hoursRemaining = caseData.sla_due_at ? (new Date(caseData.sla_due_at).getTime() - Date.now()) / (1000 * 60 * 60) : null;
  const slaUrgency = caseData.sla_breached || (hoursRemaining !== null && hoursRemaining < 24) ? "Rejected" : "Pending";
  const requestSummary =
    caseData.request_type === "remove_access"
      ? `Request to remove ${caseData.application || "workflow package"} access submitted by ${caseData.requested_by_name}.`
      : `Request for ${caseData.application || "workflow package"} access submitted by ${caseData.requested_by_name}.`;

  const handleStatusAction = async (action: "approve" | "reject") => {
    if (!ACTOR.actor_email) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    try {
      const updated = await api.updateCaseStatus(caseData.case_number, { action, ...ACTOR });
      setCaseData(updated);
      const refreshed = await api.getCases();
      setAllCases(refreshed);
    } catch (error) {
      console.error(error);
    }
  };

  return (
    <section className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(320px,1fr)]">
      <div className="space-y-6">
        <Card>
          <CardHeader className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
            <div>
              <CardTitle className="text-2xl">{caseData.case_number}</CardTitle>
              <p className="mt-2 text-sm text-slate-500">
                {requestSummary}
              </p>
            </div>
            <div className="flex gap-2">
              <StatusBadge status={toTitleLabel(caseData.status)} />
              <StatusBadge status={toTitleLabel(caseData.priority)} />
            </div>
          </CardHeader>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Employee details</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <Info label="Name" value={caseData.employee_name} />
            <Info label="Email" value={caseData.employee_email} />
            <Info label="Department" value={caseData.employee_department || "Unknown"} />
            <Info label="Job Title" value={caseData.employee_job_title || "Not available"} />
            <Info label="Manager" value="Not available" />
            <Info label="Assignee" value={caseData.assigned_to_name || "Unassigned"} />
            <Info label="Request Type" value={toTitleLabel(caseData.request_type)} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Request details</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <Info label="Access Type" value={formatRequestLabel(caseData)} />
            <Info label="System / App" value={caseData.application || "Workflow package"} />
            <Info label="Permission Level" value={caseData.permission_level || "Pending detail"} />
            <Info label="Requested By" value={caseData.requested_by_name} />
            <Info label="Submitted" value={formatDateTime(caseData.created_at)} />
            <Info label="Jira Ticket" value={caseData.jira_ticket_id || "Not created"} />
            <div className="sm:col-span-2">
              <p className="text-sm font-medium text-slate-500">Business Justification</p>
              <p className="mt-1 text-sm text-slate-800">{caseData.business_justification || "No justification captured yet."}</p>
            </div>
            {caseData.jira_ticket_url ? (
              <div className="sm:col-span-2">
                <Link
                  className={buttonVariants({ size: "sm", variant: "outline" })}
                  href={caseData.jira_ticket_url}
                  rel="noreferrer"
                  target="_blank"
                >
                  Open Jira Ticket
                </Link>
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Activity timeline</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {timeline.map((event, index) => (
              <div key={event.title} className="flex gap-4">
                <div className="flex flex-col items-center">
                  <span className="h-3 w-3 rounded-full bg-[#1b1b1a]" />
                  {index < timeline.length - 1 ? <span className="mt-2 h-full w-px bg-gray-200" /> : null}
                </div>
                <div className="pb-4">
                  <p className="font-medium text-slate-900">{event.title}</p>
                  <p className="text-sm text-slate-600">{event.detail}</p>
                  <p className="mt-1 text-xs text-slate-400">{event.time}</p>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Approval actions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Button className="w-full" onClick={() => void handleStatusAction("approve")}>
              Approve
            </Button>
            <Button className="w-full" variant="destructive" onClick={() => void handleStatusAction("reject")}>
              Reject
            </Button>
            <Button className="w-full" variant="outline">
              Request More Info
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Assignee</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-3">
              <div>
                <p className="font-medium text-slate-900">{caseData.assigned_to_name || "Unassigned"}</p>
                <p className="text-sm text-slate-500">IAM Operations</p>
              </div>
              <Badge variant="indigo">Current</Badge>
            </div>
            <Button className="w-full" variant="outline">
              Reassign
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>SLA</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Info label="Due Date" value={formatDateTime(caseData.sla_due_at)} />
            <Separator />
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-500">Time Remaining</span>
              <StatusBadge status={slaUrgency} />
            </div>
            <p className="text-sm font-semibold text-slate-900">{formatRelativeTime(caseData.sla_due_at)}</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Related cases</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {relatedCases.map((item) => (
              <Link
                key={item.case_number}
                href={`/cases/${item.case_number}`}
                className="flex items-center justify-between rounded-xl border border-gray-200 px-4 py-3 transition hover:border-[#bfe56f] hover:bg-[#effad8]"
              >
                <div>
                  <p className="font-medium text-slate-900">{item.case_number}</p>
                  <p className="text-sm text-slate-500">{formatRequestLabel(item)}</p>
                </div>
                <StatusBadge status={toTitleLabel(item.status)} />
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>
    </section>
  );
}

function Info({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-900">{value || "Not set"}</p>
    </div>
  );
}

