import { useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";

import type { ApprovalCard as ApprovalCardData } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatRelativeTime } from "@/lib/api";

type Props = {
  card: ApprovalCardData;
  loading?: boolean;
  onApprove: (caseNumber: string) => Promise<void>;
  onReject: (caseNumber: string, reason: string) => Promise<void>;
};

export function ApprovalCard({ card, loading, onApprove, onReject }: Props) {
  const [reason, setReason] = useState("");

  return (
    <div className="rounded-[22px] border border-amber-200 bg-amber-50/70 p-4 shadow-[0_14px_34px_-28px_rgba(180,83,9,0.18)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-950">{card.title}</p>
          <p className="mt-1 text-sm text-slate-600">
            {card.employee_name || "Employee"} · {card.application || "Application"} · {card.permission_level || "Permission"}
          </p>
        </div>
        {card.sla_due_at ? <Badge variant="yellow">{formatRelativeTime(card.sla_due_at)}</Badge> : null}
      </div>
      {card.justification ? (
        <div className="mt-3 rounded-2xl border border-white bg-white px-3 py-3 text-sm text-slate-600 shadow-sm">
          {card.justification}
        </div>
      ) : null}
      <div className="mt-3 flex flex-col gap-3">
        <Input className="rounded-2xl" placeholder="Reason if rejecting" value={reason} onChange={(event) => setReason(event.target.value)} />
        <div className="flex flex-wrap gap-2">
          <Button className="gap-2" disabled={loading} onClick={() => void onApprove(card.case_number)} size="sm">
            <CheckCircle2 className="h-4 w-4" />
            Approve
          </Button>
          <Button
            className="gap-2"
            disabled={loading}
            onClick={() => void onReject(card.case_number, reason)}
            size="sm"
            variant="outline"
          >
            <XCircle className="h-4 w-4" />
            Reject
          </Button>
        </div>
      </div>
    </div>
  );
}
