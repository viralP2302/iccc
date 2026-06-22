"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";

import { api, type CaseRecord, formatRelativeTime, formatRequestLabel, toTitleLabel } from "@/lib/api";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME } from "@/lib/runtime-config";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

type ApprovalItem = {
  id: string;
  caseNumber: string;
  employee: string;
  avatar: string;
  accessRequested: string;
  justificationSnippet: string;
  submittedTime: string;
  slaRemaining: string;
  bucket: "mine" | "pending" | "completed";
  status: string;
};

// Temporary until Entra SSO session is enforced.
const ACTOR = {
  actor_email: DEFAULT_OPERATOR_EMAIL,
  actor_name: DEFAULT_OPERATOR_NAME || DEFAULT_OPERATOR_EMAIL,
};

function mapCaseToApproval(item: CaseRecord): ApprovalItem {
  const assignedToCurrentOperator =
    Boolean(DEFAULT_OPERATOR_EMAIL && item.assigned_to_email?.toLowerCase() === DEFAULT_OPERATOR_EMAIL.toLowerCase())
    || Boolean(DEFAULT_OPERATOR_NAME && item.assigned_to_name?.toLowerCase() === DEFAULT_OPERATOR_NAME.toLowerCase());
  const bucket: ApprovalItem["bucket"] =
    item.status === "pending"
      ? assignedToCurrentOperator
        ? "mine"
        : "pending"
      : "completed";

  return {
    id: item.id,
    caseNumber: item.case_number,
    employee: item.employee_name,
    avatar: item.employee_name
      .split(" ")
      .slice(0, 2)
      .map((part) => part[0])
      .join("")
      .toUpperCase(),
    accessRequested: formatRequestLabel(item),
    justificationSnippet: item.business_justification || "No justification captured on this request yet.",
    submittedTime: formatRelativeTime(item.created_at),
    slaRemaining: item.sla_due_at ? formatRelativeTime(item.sla_due_at) : "Not set",
    bucket,
    status: toTitleLabel(item.status),
  };
}

export default function ApprovalsPage() {
  return (
    <Suspense fallback={<section className="p-6 text-sm text-slate-500">Loading approvals...</section>}>
      <ApprovalsContent />
    </Suspense>
  );
}

function ApprovalsContent() {
  const searchParams = useSearchParams();
  const [items, setItems] = useState<ApprovalItem[]>([]);
  const [activeTab, setActiveTab] = useState("mine");
  const [linkedCaseNumber, setLinkedCaseNumber] = useState<string | null>(null);
  const [linkedAction, setLinkedAction] = useState<"approve" | "reject" | null>(null);

  const refreshApprovals = async () => {
    try {
      const cases = await api.getCases();
      setItems(cases.map(mapCaseToApproval));
    } catch (error) {
      console.error(error);
    }
  };

  useEffect(() => {
    void refreshApprovals();
  }, []);

  useEffect(() => {
    const caseParam = searchParams.get("case");
    const actionParam = searchParams.get("action");
    const normalizedAction = actionParam === "approve" || actionParam === "reject" ? actionParam : null;
    if (!caseParam || items.length === 0) {
      return;
    }

    const matched = items.find((item) => item.caseNumber === caseParam || item.id === caseParam);
    if (!matched) {
      return;
    }

    setLinkedCaseNumber(matched.caseNumber);
    setLinkedAction(normalizedAction);
    if (matched.bucket === "completed" || matched.status !== "Pending") {
      setActiveTab("completed");
    } else {
      setActiveTab(matched.bucket === "mine" ? "mine" : "pending");
    }
  }, [items, searchParams]);

  const counts = useMemo(
    () => ({
      mine: items.filter((item) => item.bucket === "mine" && item.status === "Pending").length,
      pending: items.filter((item) => item.bucket !== "completed" && item.status === "Pending").length,
      completed: items.filter((item) => item.bucket === "completed" || item.status !== "Pending").length,
    }),
    [items],
  );

  const updateDecision = async (item: ApprovalItem, action: "approve" | "reject") => {
    if (!ACTOR.actor_email) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    try {
      await api.processApproval(item.caseNumber, { action, ...ACTOR });
      await refreshApprovals();
    } catch (error) {
      console.error(error);
    }
  };

  const visibleItems = items.filter((item) => {
    if (activeTab === "mine") return item.bucket === "mine" && item.status === "Pending";
    if (activeTab === "pending") return item.bucket !== "completed" && item.status === "Pending";
    return item.bucket === "completed" || item.status !== "Pending";
  });

  return (
    <section className="space-y-6">
      <Tabs className="space-y-6" defaultValue="mine" onValueChange={setActiveTab} value={activeTab}>
        <TabsList>
          <TabsTrigger value="mine">My Queue ({counts.mine})</TabsTrigger>
          <TabsTrigger value="pending">All Pending ({counts.pending})</TabsTrigger>
          <TabsTrigger value="completed">Completed ({counts.completed})</TabsTrigger>
        </TabsList>

        {["mine", "pending", "completed"].map((tab) => (
          <TabsContent key={tab} value={tab}>
            <div className="grid gap-4">
              {visibleItems.map((item) => (
                <Card
                  key={item.id}
                  className={
                    item.caseNumber === linkedCaseNumber
                      ? "border-indigo-300 bg-indigo-50/50 shadow-sm ring-1 ring-indigo-200"
                      : undefined
                  }
                >
                  <CardContent className="flex flex-col gap-4 p-6 lg:flex-row lg:items-center lg:justify-between">
                    <div className="flex gap-4">
                      <Avatar className="h-11 w-11">
                        <AvatarFallback>{item.avatar}</AvatarFallback>
                      </Avatar>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="font-semibold text-slate-900">{item.employee}</p>
                          <StatusBadge status={item.status} />
                          {item.caseNumber === linkedCaseNumber ? (
                            <span className="rounded-full border border-indigo-200 bg-white px-2 py-0.5 text-xs font-medium text-indigo-700">
                              Opened from Teams{linkedAction ? ` - ${linkedAction}` : ""}
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1 text-sm text-slate-700">{item.accessRequested}</p>
                        <p className="mt-2 max-w-2xl text-sm text-slate-500">{item.justificationSnippet}</p>
                        <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-400">
                          <span>Submitted {item.submittedTime}</span>
                          <span>SLA remaining {item.slaRemaining}</span>
                        </div>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {item.status === "Pending" ? (
                        <>
                          <Button size="sm" onClick={() => void updateDecision(item, "approve")}>
                            Approve
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => void updateDecision(item, "reject")}>
                            Reject
                          </Button>
                        </>
                      ) : null}
                      <Button size="sm" variant="ghost">
                        View Details
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </TabsContent>
        ))}
      </Tabs>
    </section>
  );
}

