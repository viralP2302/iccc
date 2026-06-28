"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ClipboardCheck, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, formatDateTime, type AccessReviewAssignmentSummary } from "@/lib/api";

function statusVariant(status: string) {
  if (status === "submitted") return "green";
  if (status === "in_progress") return "indigo";
  return "yellow";
}

export default function MyAccessReviewsPage() {
  const [assignments, setAssignments] = useState<AccessReviewAssignmentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAssignments = async () => {
    setLoading(true);
    setError(null);
    try {
      setAssignments(await api.getMyAccessReviews());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load assigned reviews.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAssignments();
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#5f9200]">Manager workspace</p>
          <h2 className="mt-2 text-2xl font-semibold text-slate-950">My Access Reviews</h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
            Certify access by employee, accept AI suggestions when appropriate, and submit reviewer decisions.
          </p>
        </div>
        <Button
          className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]"
          onClick={loadAssignments}
          variant="outline"
        >
          <RefreshCw className="mr-2 h-4 w-4" />
          Refresh
        </Button>
      </div>

      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

      <Card>
        <CardHeader>
          <CardTitle>Assigned reviews</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Loading reviews...</div>
          ) : assignments.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center">
              <ClipboardCheck className="mx-auto h-8 w-8 text-slate-300" />
              <p className="mt-3 text-sm font-medium text-slate-700">No reviews assigned.</p>
              <p className="mt-1 text-sm text-slate-500">New campaigns will appear here when you are assigned as a reviewer.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Reviewer</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Progress</TableHead>
                    <TableHead>Users</TableHead>
                    <TableHead>Items</TableHead>
                    <TableHead>Due</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {assignments.map((assignment) => (
                    <TableRow key={assignment.id}>
                      <TableCell>
                        <p className="font-semibold text-slate-950">{assignment.reviewer_name}</p>
                        <p className="text-xs text-slate-500">{assignment.reviewer_email}</p>
                      </TableCell>
                      <TableCell>
                        <Badge variant={statusVariant(assignment.status) as "green" | "indigo" | "yellow"}>
                          {assignment.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="min-w-44">
                        <div className="flex items-center gap-2">
                          <Progress value={assignment.progress_pct} />
                          <span className="w-10 text-right text-xs font-medium text-slate-500">{assignment.progress_pct}%</span>
                        </div>
                      </TableCell>
                      <TableCell>{assignment.reviewee_count}</TableCell>
                      <TableCell>{assignment.item_count}</TableCell>
                      <TableCell>{formatDateTime(assignment.due_at)}</TableCell>
                      <TableCell className="text-right">
                        <Link
                          href={`/access-review/my-reviews/${assignment.id}`}
                          className="inline-flex h-9 items-center justify-center rounded-lg bg-[#1b1b1a] px-3 text-sm font-medium text-white transition hover:bg-[#292927]"
                        >
                          Review
                        </Link>
                      </TableCell>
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
