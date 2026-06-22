import Link from "next/link";
import { ArrowUpRight, Clock3, Ticket } from "lucide-react";

import type { CaseCard as CaseCardData } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { formatRelativeTime, toTitleLabel } from "@/lib/api";

type Props = {
  card: CaseCardData;
};

export function CaseCard({ card }: Props) {
  return (
    <div className="rounded-[22px] border border-slate-200/90 bg-white/96 p-4 shadow-[0_14px_34px_-28px_rgba(15,23,42,0.2)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-950">{card.title}</p>
          {card.summary ? <p className="mt-1 text-sm text-slate-500">{card.summary}</p> : null}
        </div>
        <Badge variant="indigo">{toTitleLabel(card.status)}</Badge>
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        <Info label="Case Number" value={card.case_number} />
        <Info label="Application" value={card.application || "Not specified"} />
        <Info label="Employee" value={card.employee_name || card.employee_email || "Not specified"} />
        <Info label="Permission" value={card.permission_level || "Not specified"} />
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        {card.sla_due_at ? (
          <Badge variant="yellow">
            <Clock3 className="mr-1 h-3 w-3" />
            {formatRelativeTime(card.sla_due_at)}
          </Badge>
        ) : null}
        <Link className="inline-flex items-center gap-2 rounded-full border border-indigo-200 bg-white px-3 py-1.5 text-sm font-medium text-indigo-700 transition hover:bg-indigo-50" href={`/cases/${card.case_number}`}>
          <Ticket className="h-4 w-4" />
          View case
        </Link>
        {card.jira_ticket_url ? (
          <a
            className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 transition hover:bg-slate-100"
            href={card.jira_ticket_url}
            rel="noreferrer"
            target="_blank"
          >
            Jira
            <ArrowUpRight className="h-4 w-4" />
          </a>
        ) : null}
      </div>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50/75 px-3 py-2">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
      <p className="mt-1 text-sm font-medium text-slate-900">{value}</p>
    </div>
  );
}
