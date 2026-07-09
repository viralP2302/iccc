import { redirect } from "next/navigation";

// Requests and Approvals were merged into a single view at /cases. This route is
// kept only so existing Teams/Outlook deep-links (?case=...&action=approve) keep
// landing on the Approvals tab.
export default function ApprovalsRedirect({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const params = new URLSearchParams();
  params.set("tab", "approvals");

  const caseParam = searchParams.case;
  const actionParam = searchParams.action;
  if (typeof caseParam === "string" && caseParam) params.set("case", caseParam);
  if (typeof actionParam === "string" && actionParam) params.set("action", actionParam);

  redirect(`/cases?${params.toString()}`);
}
