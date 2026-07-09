import { redirect } from "next/navigation";

// Add Access and Remove Access were merged into a single view at /add-access. This
// route is kept only so existing deep-links keep landing on the Remove Access tab.
export default function RemoveAccessRedirect({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const params = new URLSearchParams();
  params.set("tab", "remove");

  for (const [key, value] of Object.entries(searchParams)) {
    if (key === "tab") continue;
    if (typeof value === "string" && value) params.set(key, value);
  }

  redirect(`/add-access?${params.toString()}`);
}
