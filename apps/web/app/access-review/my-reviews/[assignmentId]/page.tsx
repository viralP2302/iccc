"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, RefreshCw, Send, Sparkles, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import {
  api,
  type AccessReviewAssignmentDetail,
  type AccessReviewDecision,
  type AccessReviewItem,
  type AccessReviewRevieweeGroup,
} from "@/lib/api";
import { cn } from "@/lib/utils";

type LocalDecision = {
  decision: AccessReviewDecision;
  note?: string;
};

const decisionStyles: Record<AccessReviewDecision, string> = {
  keep: "border-emerald-200 bg-emerald-50 text-emerald-700",
  revoke: "border-rose-200 bg-rose-50 text-rose-700",
  escalate: "border-amber-200 bg-amber-50 text-amber-700",
};

export default function AccessReviewAssignmentPage({ params }: { params: { assignmentId: string } }) {
  const [assignment, setAssignment] = useState<AccessReviewAssignmentDetail | null>(null);
  const [selectedEmail, setSelectedEmail] = useState<string | null>(null);
  const [localDecisions, setLocalDecisions] = useState<Record<string, LocalDecision>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAssignment = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.getAccessReviewAssignment(params.assignmentId);
      setAssignment(result);
      setSelectedEmail((current) => current || result.reviewees[0]?.reviewee_email || null);
      const existing: Record<string, LocalDecision> = {};
      result.reviewees.forEach((reviewee) => {
        reviewee.items.forEach((item) => {
          if (item.decision === "keep" || item.decision === "revoke" || item.decision === "escalate") {
            existing[item.id] = { decision: item.decision, note: item.decision_note || "" };
          }
        });
      });
      setLocalDecisions(existing);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load review assignment.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAssignment();
  }, [params.assignmentId]);

  const selectedReviewee = useMemo(() => {
    if (!assignment) return null;
    return assignment.reviewees.find((reviewee) => reviewee.reviewee_email === selectedEmail) || assignment.reviewees[0] || null;
  }, [assignment, selectedEmail]);

  const setDecision = (item: AccessReviewItem, decision: AccessReviewDecision) => {
    setLocalDecisions((current) => ({
      ...current,
      [item.id]: {
        decision,
        note: current[item.id]?.note || "",
      },
    }));
  };

  const setNote = (itemId: string, note: string) => {
    setLocalDecisions((current) => ({
      ...current,
      [itemId]: {
        decision: current[itemId]?.decision || "escalate",
        note,
      },
    }));
  };

  const acceptAiSuggestions = () => {
    if (!selectedReviewee) return;
    setLocalDecisions((current) => {
      const next = { ...current };
      selectedReviewee.items.forEach((item) => {
        const suggestion = item.ai_suggestion === "revoke" || item.ai_suggestion === "escalate" ? item.ai_suggestion : "keep";
        next[item.id] = { decision: suggestion, note: next[item.id]?.note || "" };
      });
      return next;
    });
  };

  const submitSelectedReviewee = async () => {
    if (!assignment || !selectedReviewee) return;
    const decisions = selectedReviewee.items
      .map((item) => {
        const local = localDecisions[item.id];
        if (!local) return null;
        return {
          item_id: item.id,
          decision: local.decision,
          note: local.note || null,
        };
      })
      .filter(Boolean) as Array<{ item_id: string; decision: AccessReviewDecision; note?: string | null }>;

    if (decisions.length !== selectedReviewee.items.length) {
      setError("Please choose Keep, Revoke, or Escalate for every item for this user before submitting.");
      return;
    }

    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const result = await api.submitAccessReviewDecisions(assignment.id, { decisions });
      setAssignment(result.assignment);
      const nextPending = result.assignment.reviewees.find((reviewee) => reviewee.decided_count < reviewee.item_count);
      setSelectedEmail(nextPending?.reviewee_email || selectedReviewee.reviewee_email);
      setMessage(`Submitted ${decisions.length} decision(s) for ${selectedReviewee.reviewee_name}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to submit decisions.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return <div className="rounded-2xl border border-white/70 bg-white/80 p-8 text-sm text-slate-500">Loading review workspace...</div>;
  }

  if (!assignment) {
    return <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-sm text-rose-700">{error || "Review assignment not found."}</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <Link href="/access-review/my-reviews" className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 hover:text-[#2f4700]">
            <ArrowLeft className="h-4 w-4" />
            Back to my reviews
          </Link>
          <h2 className="mt-4 text-2xl font-semibold text-slate-950">{assignment.campaign.name}</h2>
          <p className="mt-2 text-sm text-slate-600">
            Reviewer: {assignment.reviewer_name} · {assignment.item_count} access items · {assignment.progress_pct}% complete
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]"
            onClick={loadAssignment}
            variant="outline"
          >
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Button variant="outline" onClick={acceptAiSuggestions} disabled={!selectedReviewee}>
            <Sparkles className="mr-2 h-4 w-4" />
            Accept All AI Suggestions
          </Button>
          <Button onClick={submitSelectedReviewee} disabled={submitting || !selectedReviewee}>
            <Send className="mr-2 h-4 w-4" />
            {submitting ? "Submitting..." : "Submit User"}
          </Button>
        </div>
      </div>

      {message ? <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</div> : null}
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

      <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Reviewees</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {assignment.reviewees.map((reviewee) => (
              <RevieweeButton
                key={reviewee.reviewee_email}
                reviewee={reviewee}
                selected={selectedReviewee?.reviewee_email === reviewee.reviewee_email}
                onSelect={() => setSelectedEmail(reviewee.reviewee_email)}
              />
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>{selectedReviewee?.reviewee_name || "Select a user"}</CardTitle>
              <p className="mt-1 text-sm text-slate-500">{selectedReviewee?.reviewee_email}</p>
            </div>
            {selectedReviewee ? (
              <Badge variant={selectedReviewee.decided_count === selectedReviewee.item_count ? "green" : "yellow"}>
                {selectedReviewee.decided_count}/{selectedReviewee.item_count} decided
              </Badge>
            ) : null}
          </CardHeader>
          <CardContent>
            {!selectedReviewee ? (
              <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Choose a user from the left.</div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Access</TableHead>
                      <TableHead>AI suggestion</TableHead>
                      <TableHead>Decision</TableHead>
                      <TableHead className="min-w-64">Notes</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {selectedReviewee.items.map((item) => {
                      const local = localDecisions[item.id];
                      return (
                        <TableRow key={item.id}>
                          <TableCell className="min-w-56">
                            <p className="font-semibold text-slate-950">{item.application}</p>
                            <p className="mt-1 text-xs text-slate-500">{item.permission_level || "Assigned access"}</p>
                            {item.revoke_case_number ? (
                              <Link className="mt-2 inline-flex text-xs font-medium text-[#5f9200] hover:text-[#2f4700]" href={`/cases/${item.revoke_case_number}`}>
                                {item.revoke_case_number}
                              </Link>
                            ) : null}
                          </TableCell>
                          <TableCell className="max-w-sm">
                            <Badge variant={item.ai_suggestion === "revoke" ? "red" : item.ai_suggestion === "escalate" ? "yellow" : "green"}>
                              {item.ai_suggestion}
                            </Badge>
                            <p className="mt-2 text-xs leading-5 text-slate-500">{item.ai_reason}</p>
                          </TableCell>
                          <TableCell>
                            <div className="flex flex-wrap gap-2">
                              {(["keep", "revoke", "escalate"] as AccessReviewDecision[]).map((decision) => (
                                <button
                                  key={decision}
                                  type="button"
                                  className={cn(
                                    "inline-flex h-9 items-center rounded-lg border px-3 text-xs font-semibold capitalize transition",
                                    local?.decision === decision
                                      ? decisionStyles[decision]
                                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50",
                                  )}
                                  onClick={() => setDecision(item, decision)}
                                >
                                  {decision === "keep" ? <Check className="mr-1.5 h-3.5 w-3.5" /> : null}
                                  {decision === "revoke" ? <XCircle className="mr-1.5 h-3.5 w-3.5" /> : null}
                                  {decision}
                                </button>
                              ))}
                            </div>
                          </TableCell>
                          <TableCell>
                            {local?.decision === "revoke" || local?.decision === "escalate" ? (
                              <Textarea
                                aria-label={`Decision note for ${item.application}`}
                                className="min-h-20"
                                placeholder="Add reviewer note"
                                value={local.note || ""}
                                onChange={(event) => setNote(item.id, event.target.value)}
                              />
                            ) : (
                              <span className="text-sm text-slate-400">Optional for keep decisions</span>
                            )}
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
      </div>
    </div>
  );
}

function RevieweeButton({
  reviewee,
  selected,
  onSelect,
}: {
  reviewee: AccessReviewRevieweeGroup;
  selected: boolean;
  onSelect: () => void;
}) {
  const progress = reviewee.item_count ? Math.round((reviewee.decided_count / reviewee.item_count) * 100) : 0;
  return (
    <button
      type="button"
      className={cn(
        "w-full rounded-xl border p-3 text-left transition",
        selected ? "border-[#bfe56f] bg-[#effad8]/80" : "border-slate-100 bg-slate-50/70 hover:bg-white",
      )}
      onClick={onSelect}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-950">{reviewee.reviewee_name}</p>
          <p className="truncate text-xs text-slate-500">{reviewee.reviewee_email}</p>
        </div>
        {reviewee.suggested_revoke_count ? <Badge variant="red">{reviewee.suggested_revoke_count} revoke</Badge> : null}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Progress value={progress} className="h-2" />
        <span className="w-10 text-right text-xs font-medium text-slate-500">{progress}%</span>
      </div>
    </button>
  );
}
