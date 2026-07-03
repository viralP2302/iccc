"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { api, type CaseRecord, formatDateTime, formatRequestLabel, toTitleLabel } from "@/lib/api";
import { ApprovalsInbox } from "@/components/cases/approvals-inbox";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const statusOptions = [
  { label: "All statuses", value: "" },
  { label: "Pending", value: "pending" },
  { label: "In Review", value: "in_review" },
  { label: "Approved", value: "approved" },
  { label: "Rejected", value: "rejected" },
  { label: "Draft", value: "draft" },
];

const accessTypeOptions = [
  { label: "All access types", value: "" },
  { label: "Salesforce", value: "salesforce" },
  { label: "GitHub", value: "github" },
  { label: "Jira", value: "jira" },
  { label: "AWS", value: "aws" },
  { label: "Adobe", value: "adobe" },
];

function CasesContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const createdCaseNumber = searchParams.get("caseNumber") || "";
  const jiraUrl = searchParams.get("jiraUrl") || "";
  const successType = searchParams.get("success") || "";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState(searchParams.get("status") || "");
  const [accessType, setAccessType] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [cases, setCases] = useState<CaseRecord[]>([]);
  const [loadingCases, setLoadingCases] = useState(true);
  const [casesError, setCasesError] = useState<string | null>(null);

  useEffect(() => {
    const statusParam = searchParams.get("status") || "";
    setStatus(statusParam);
  }, [searchParams]);

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setLoadingCases(true);
      setCasesError(null);
      api
        .getCases({ status: status || undefined, search: search || undefined })
        .then((payload) => {
          setCases(payload);
        })
        .catch((error) => {
          console.error(error);
          setCases([]);
          setCasesError("Unable to load cases from the workflow database.");
        })
        .finally(() => setLoadingCases(false));
    }, 250);

    return () => window.clearTimeout(timeout);
  }, [search, status]);

  const filteredCases = useMemo(() => {
    return cases.filter((item) => {
      const matchesAccessType = accessType ? (item.application || "").toLowerCase().includes(accessType) : true;
      const createdDate = item.created_at.slice(0, 10);
      const matchesFrom = fromDate ? createdDate >= fromDate : true;
      const matchesTo = toDate ? createdDate <= toDate : true;
      return matchesAccessType && matchesFrom && matchesTo;
    });
  }, [accessType, cases, fromDate, toDate]);

  const initialTab = searchParams.get("tab") === "approvals" ? "approvals" : "queue";

  return (
    <section className="space-y-6">
      <Tabs defaultValue={initialTab} className="space-y-6">
        <TabsList>
          <TabsTrigger value="queue">Request Queue</TabsTrigger>
          <TabsTrigger value="approvals">Approvals</TabsTrigger>
        </TabsList>

        <TabsContent value="queue" className="space-y-6">
      {successType ? (
        <Card className="border-emerald-200 bg-[linear-gradient(135deg,#ecfdf5,white)]">
          <CardContent className="flex flex-col gap-4 p-6 md:flex-row md:items-center md:justify-between">
            <div>
              <p className="text-sm font-semibold uppercase tracking-wide text-emerald-700">Request Created</p>
              <h2 className="mt-1 text-2xl font-semibold text-slate-900">Request {createdCaseNumber || "created"} is now in the pending queue.</h2>
              <p className="mt-2 text-sm text-slate-600">
                {successType === "removal_created" ? "The removal request" : "The access request"} was saved to the workflow database and is ready for review.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              {createdCaseNumber ? (
                <Button onClick={() => router.push(`/cases/${createdCaseNumber}`)}>Open Case</Button>
              ) : null}
              {jiraUrl ? (
                <Link className={buttonVariants({ variant: "outline" })} href={jiraUrl} rel="noreferrer" target="_blank">
                  Open Jira Ticket
                </Link>
              ) : null}
            </div>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Request Queue</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 lg:grid-cols-5">
            <Input placeholder="Search by case, name, or email" value={search} onChange={(event) => setSearch(event.target.value)} />
            <Select defaultValue="" options={statusOptions} value={status} onChange={(event) => setStatus(event.target.value)} />
            <Select
              defaultValue=""
              options={accessTypeOptions}
              value={accessType}
              onChange={(event) => setAccessType(event.target.value)}
            />
            <Input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} />
            <Input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} />
          </div>

          <div className="overflow-x-auto">
            {casesError ? (
              <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                {casesError}
              </div>
            ) : null}
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case #</TableHead>
                  <TableHead>Employee</TableHead>
                  <TableHead>Dept</TableHead>
                  <TableHead>Access Requested</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Priority</TableHead>
                  <TableHead>Submitted</TableHead>
                  <TableHead>SLA Due</TableHead>
                  <TableHead>Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {loadingCases ? (
                  Array.from({ length: 5 }).map((_, index) => (
                    <TableRow key={index}>
                      {Array.from({ length: 9 }).map((__, cellIndex) => (
                        <TableCell key={cellIndex}>
                          <div className="h-4 animate-pulse rounded bg-slate-100" />
                        </TableCell>
                      ))}
                    </TableRow>
                  ))
                ) : filteredCases.length > 0 ? filteredCases.map((request) => (
                  <TableRow
                    key={request.case_number}
                    className={`cursor-pointer hover:bg-slate-50 ${
                      createdCaseNumber === request.case_number ? "bg-emerald-50/70" : ""
                    }`}
                    onClick={() => router.push(`/cases/${request.case_number}`)}
                  >
                    <TableCell className="font-medium text-slate-900">{request.case_number}</TableCell>
                    <TableCell>{request.employee_name}</TableCell>
                    <TableCell>{request.employee_department || "Unknown"}</TableCell>
                    <TableCell>{formatRequestLabel(request)}</TableCell>
                    <TableCell>
                      <StatusBadge status={toTitleLabel(request.status)} />
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={toTitleLabel(request.priority)} />
                    </TableCell>
                    <TableCell>{formatDateTime(request.created_at)}</TableCell>
                    <TableCell>{formatDateTime(request.sla_due_at)}</TableCell>
                    <TableCell onClick={(event) => event.stopPropagation()}>
                      <Button size="sm" onClick={() => router.push(`/cases/${request.case_number}`)}>
                        View
                      </Button>
                    </TableCell>
                  </TableRow>
                )) : (
                  <TableRow>
                    <TableCell className="py-10 text-center text-sm text-slate-500" colSpan={9}>
                      No cases found.
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
        </TabsContent>

        <TabsContent value="approvals">
          <ApprovalsInbox />
        </TabsContent>
      </Tabs>
    </section>
  );
}

export default function CasesPage() {
  return (
    <Suspense fallback={<section className="p-6 text-sm text-slate-500">Loading requests...</section>}>
      <CasesContent />
    </Suspense>
  );
}
