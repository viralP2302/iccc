import { redirect } from "next/navigation";

// Onboarding and Offboarding were merged into a single view at /onboarding. This
// route is kept only so existing deep-links keep landing on the Offboarding tab.
export default function OffboardingRedirect({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const params = new URLSearchParams();
  params.set("tab", "offboarding");

  for (const [key, value] of Object.entries(searchParams)) {
    if (key === "tab") continue;
    if (typeof value === "string" && value) params.set(key, value);
  }

  redirect(`/onboarding?${params.toString()}`);
}
