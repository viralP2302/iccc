import { useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Building2, ChevronDown, Laptop, ShieldCheck, TrendingDown, Users } from "lucide-react";

import { formatCurrency, type PersonCard as PersonCardData } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type Props = {
  card: PersonCardData;
  onSelectPerson?: (email: string) => void;
};

export function PersonCard({ card, onSelectPerson }: Props) {
  const router = useRouter();
  const singlePerson = card.people.length === 1 ? card.people[0] : null;
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [microsoftExpanded, setMicrosoftExpanded] = useState(false);

  if (singlePerson) {
    const initials = singlePerson.display_name
      .split(" ")
      .slice(0, 2)
      .map((part) => part[0])
      .join("")
      .toUpperCase();

    const visibleApps = previewOpen ? singlePerson.application_preview : singlePerson.application_preview.slice(0, 5);
    const visibleLicenses = previewOpen ? singlePerson.license_preview : singlePerson.license_preview.slice(0, 4);
    const hasPreviewOverflow = singlePerson.application_preview.length > 5 || singlePerson.license_preview.length > 4;
    const monthlyCostLabel = singlePerson.monthly_license_cost != null ? formatCurrency(singlePerson.monthly_license_cost) : null;
    const microsoftSummary = buildMicrosoftSummary(singlePerson.application_preview, singlePerson.license_preview);
    const visibleUngroupedApps = filterGroupedItems(visibleApps, microsoftSummary);
    const visibleUngroupedLicenses = filterGroupedItems(visibleLicenses, microsoftSummary);
    const riskBadge = riskBadgeFor(card.risk_score);
    const hasSecondaryDetails = Boolean(
      singlePerson.application_preview.length
      || singlePerson.license_preview.length
      || singlePerson.warnings.length
      || singlePerson.evidence.length
      || singlePerson.monthly_license_cost != null
      || singlePerson.office_location
      || singlePerson.department,
    );

    return (
      <div className="rounded-[24px] border border-slate-200/90 bg-white/95 p-4 shadow-[0_18px_42px_-32px_rgba(15,23,42,0.24)] transition-all duration-200 hover:border-indigo-100 hover:shadow-[0_22px_46px_-34px_rgba(79,70,229,0.22)]">
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-50 text-sm font-semibold text-indigo-700 ring-1 ring-indigo-100">
                {initials}
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-[15px] font-semibold text-slate-950">{singlePerson.display_name}</p>
                  {singlePerson.account_enabled === false ? <Badge variant="red">Inactive</Badge> : <Badge variant="indigo">Directory</Badge>}
                </div>
                <p className="mt-1 break-all text-sm text-slate-600">{singlePerson.email}</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {singlePerson.job_title ? <Badge variant="outline">{singlePerson.job_title}</Badge> : null}
                  {singlePerson.department ? <Badge variant="outline">{singlePerson.department}</Badge> : null}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 sm:justify-end">
              {riskBadge ? <Badge variant={riskBadge.variant}>{riskBadge.label}</Badge> : null}
              {hasSecondaryDetails ? (
                <button
                  className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:border-slate-300 hover:bg-white"
                  onClick={() => setDetailsOpen((current) => !current)}
                  type="button"
                >
                  {detailsOpen ? "Hide profile" : "View Profile"}
                  <ChevronDown className={`h-4 w-4 transition-transform ${detailsOpen ? "rotate-180" : ""}`} />
                </button>
              ) : null}
              {onSelectPerson ? (
                <button
                  className="rounded-full border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-sm font-semibold text-indigo-700 transition hover:border-indigo-300 hover:bg-indigo-100"
                  onClick={() => onSelectPerson(singlePerson.email)}
                  type="button"
                >
                  Full Entitlements
                </button>
              ) : null}
            </div>
          </div>

          {card.prompt ? (
            <div className="rounded-2xl border border-slate-200 bg-slate-50/85 px-3.5 py-3 text-sm text-slate-600">
              {card.prompt}
            </div>
          ) : null}

          <div className={cn("grid gap-2.5 sm:grid-cols-2", monthlyCostLabel ? "xl:grid-cols-5" : "xl:grid-cols-4")}>
            <SummaryStat label="Apps" value={singlePerson.app_count ?? "-"} />
            <SummaryStat label="Licences" value={singlePerson.license_count ?? "-"} />
            {monthlyCostLabel ? <SummaryStat label="Monthly Cost" value={monthlyCostLabel} /> : null}
            <SummaryStat label="Groups" value={singlePerson.group_count ?? "-"} />
            <SummaryStat label="Devices" value={singlePerson.device_count ?? "-"} />
          </div>

          {singlePerson.application_preview.length > 0 || singlePerson.license_preview.length > 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-slate-50/85 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-slate-950">Access highlights</p>
                  <p className="mt-1 text-xs text-slate-500">Most relevant apps and licence assignments.</p>
                </div>
                {hasPreviewOverflow ? (
                  <button
                    className="text-sm font-medium text-indigo-700 transition hover:text-indigo-800"
                    onClick={() => setPreviewOpen((current) => !current)}
                    type="button"
                  >
                    {previewOpen ? "Show less" : "Show all"}
                  </button>
                ) : null}
              </div>

              <div className="mt-4 grid gap-3 lg:grid-cols-2">
                {microsoftSummary ? (
                  <div className="lg:col-span-2">
                    <button
                      className="flex w-full items-center justify-between gap-3 rounded-2xl border border-indigo-100 bg-white px-3.5 py-3 text-left shadow-sm transition hover:border-indigo-200 hover:bg-indigo-50/45"
                      onClick={() => setMicrosoftExpanded((current) => !current)}
                      type="button"
                    >
                      <span>
                        <span className="block text-sm font-semibold text-slate-900">{microsoftSummary.label}</span>
                        <span className="mt-1 block text-xs text-slate-500">Grouped Microsoft licence and app access</span>
                      </span>
                      <ChevronDown className={`h-4 w-4 shrink-0 text-indigo-600 transition-transform ${microsoftExpanded ? "rotate-180" : ""}`} />
                    </button>
                    {microsoftExpanded ? (
                      <div className="mt-2 flex flex-wrap gap-2 rounded-2xl border border-indigo-100 bg-indigo-50/35 p-3">
                        {microsoftSummary.items.map((item) => (
                          <Badge key={item} variant="outline">{item}</Badge>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}
                {visibleUngroupedApps.length > 0 ? (
                  <SectionBlock
                    icon={<ShieldCheck className="h-4 w-4" />}
                    title="Assigned Applications"
                    items={visibleUngroupedApps}
                    totalItems={singlePerson.application_preview.length}
                    visibleCount={visibleUngroupedApps.length}
                    tone="indigo"
                  />
                ) : null}
                {visibleUngroupedLicenses.length > 0 ? (
                  <SectionBlock
                    icon={<Laptop className="h-4 w-4" />}
                    title="Licences"
                    items={visibleUngroupedLicenses}
                    totalItems={singlePerson.license_preview.length}
                    visibleCount={visibleUngroupedLicenses.length}
                    tone="blue"
                  />
                ) : null}
              </div>
            </div>
          ) : null}

          <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-3">
            <button
              className="rounded-full border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-sm font-semibold text-indigo-700 transition hover:border-indigo-300 hover:bg-indigo-100"
              onClick={() => router.push(accessUrl("/add-access", singlePerson.email, singlePerson.display_name))}
              type="button"
            >
              Add Access
            </button>
            <button
              className="rounded-full border border-rose-200 bg-white px-3.5 py-1.5 text-sm font-semibold text-rose-700 transition hover:border-rose-300 hover:bg-rose-50"
              onClick={() => router.push(accessUrl("/remove-access", singlePerson.email, singlePerson.display_name, { step: "2" }))}
              type="button"
            >
              Remove Access
            </button>
            <a
              href={`/cost-optimization?email=${encodeURIComponent(singlePerson.email)}`}
              className="inline-flex items-center gap-1.5 px-1.5 py-1.5 text-xs font-medium text-blue-600 transition-colors hover:text-blue-800 hover:underline"
            >
              <TrendingDown className="h-3.5 w-3.5" />
              Cost Optimization
            </a>
          </div>

          {detailsOpen ? (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.92fr)]">
              <div className="rounded-2xl border border-slate-200 bg-slate-50/85 p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">Profile</p>
                <div className="mt-3 grid gap-3 text-sm text-slate-600">
                  <InfoRow icon={<Building2 className="h-4 w-4" />} label="Department" value={singlePerson.department || "Unknown"} />
                  <InfoRow icon={<Users className="h-4 w-4" />} label="Location" value={singlePerson.office_location || "Unknown"} />
                  {singlePerson.monthly_license_cost != null ? (
                    <InfoRow label="Monthly cost" value={formatCurrency(singlePerson.monthly_license_cost)} />
                  ) : null}
                </div>
              </div>

              <div className="space-y-4">
                {singlePerson.warnings.length > 0 ? (
                  <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.2em] text-amber-700">Attention</p>
                    <div className="mt-3 space-y-2">
                      {singlePerson.warnings.map((warning) => (
                        <p key={warning} className="text-sm text-amber-800">{warning}</p>
                      ))}
                    </div>
                  </div>
                ) : null}

                {singlePerson.evidence.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {singlePerson.evidence.map((item) => (
                      <Badge key={item} variant="outline">
                        {item}
                      </Badge>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="rounded-[26px] border border-slate-200/90 bg-white/96 p-4 shadow-[0_18px_45px_-32px_rgba(15,23,42,0.24)]">
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <p className="text-sm font-semibold text-slate-900">{card.title}</p>
            <Badge variant="indigo">{card.people.length} matches</Badge>
          </div>
          {card.prompt ? <p className="mt-1 text-sm text-slate-500">{card.prompt}</p> : null}
        </div>
        <Badge variant="outline">Directory candidates</Badge>
      </div>

      <div className="space-y-2.5">
        {card.people.map((person) => (
          <button
            key={`${person.email}-${person.id ?? "local"}`}
            className={cn(
              "w-full rounded-[22px] border border-slate-200 bg-slate-50/72 p-3 text-left transition-all duration-200",
              onSelectPerson ? "hover:border-indigo-200 hover:bg-white hover:shadow-[0_16px_30px_-24px_rgba(79,70,229,0.26)]" : "",
            )}
            onClick={() => onSelectPerson?.(person.email)}
            type="button"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex min-w-0 items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-indigo-50 text-sm font-semibold text-indigo-700 ring-1 ring-indigo-100">
                  {person.display_name
                    .split(" ")
                    .slice(0, 2)
                    .map((part) => part[0])
                    .join("")
                    .toUpperCase()}
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate text-[15px] font-semibold text-slate-900">{person.display_name}</p>
                    <Badge
                      variant={
                        person.account_enabled === false
                          ? "red"
                          : person.account_enabled === true
                            ? "green"
                            : "gray"
                      }
                    >
                      {person.account_enabled === false ? "Inactive" : person.account_enabled === true ? "Active" : "Directory"}
                    </Badge>
                  </div>
                  <p className="mt-1 truncate text-sm text-slate-600">{person.email}</p>
                  <div className="mt-1.5 flex flex-wrap gap-2 text-xs text-slate-500">
                    {person.department ? (
                      <span className="inline-flex items-center gap-1">
                        <Building2 className="h-3.5 w-3.5" />
                        {person.department}
                      </span>
                    ) : null}
                    {person.job_title ? (
                      <span className="inline-flex items-center gap-1">
                        <Users className="h-3.5 w-3.5" />
                        {person.job_title}
                      </span>
                    ) : null}
                    {person.office_location ? <span>{person.office_location}</span> : null}
                  </div>
                  {(person.app_count != null || person.license_count != null || person.group_count != null) ? (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {person.app_count != null ? <CompactMetricPill label="Apps" value={person.app_count} /> : null}
                      {person.license_count != null ? <CompactMetricPill label="Licences" value={person.license_count} /> : null}
                      {person.group_count != null ? <CompactMetricPill label="Groups" value={person.group_count} /> : null}
                    </div>
                  ) : null}
                </div>
              </div>

              {onSelectPerson ? (
                <span className="shrink-0 rounded-full border border-indigo-200 bg-white px-3 py-1.5 text-sm font-semibold text-indigo-700 shadow-sm">
                  Choose
                </span>
              ) : null}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

type MicrosoftSummary = {
  label: string;
  items: string[];
};

function accessUrl(path: "/add-access" | "/remove-access", email: string, displayName: string, extra?: Record<string, string>) {
  const params = new URLSearchParams({ email, name: displayName, ...(extra || {}) });
  return `${path}?${params.toString()}`;
}

function riskBadgeFor(score: number | null | undefined): { label: string; variant: "green" | "yellow" | "red" } | null {
  if (typeof score !== "number" || Number.isNaN(score)) return null;
  if (score < 40) return { label: "Low", variant: "green" };
  if (score <= 70) return { label: "Medium", variant: "yellow" };
  return { label: "High", variant: "red" };
}

function isMicrosoftItem(value: string) {
  return /(microsoft|m365|office|a3|a5|teams|sharepoint|onedrive|exchange|copilot|enterprisepremium|enterprise premium|studentusebenefit|student use benefit)/i.test(value);
}

function buildMicrosoftSummary(apps: string[], licenses: string[]): MicrosoftSummary | null {
  const microsoftApps = apps.filter(isMicrosoftItem);
  const microsoftLicenses = licenses.filter(isMicrosoftItem);
  const items = Array.from(new Set([...microsoftLicenses, ...microsoftApps]));
  if (!items.length) return null;

  const tierSource = microsoftLicenses.find((item) => /\ba[35]\b/i.test(item)) || items.find((item) => /\ba[35]\b/i.test(item));
  const tierMatch = tierSource?.match(/\b(A[35])\b/i);
  const inferredTier = tierMatch?.[1] || (/enterprisepremium|studentusebenefit|student use benefit/i.test(tierSource || "") ? "A5" : "");
  const tier = inferredTier ? ` ${inferredTier.toUpperCase()}` : "";
  const count = microsoftApps.length || items.length;
  return {
    label: `Microsoft 365${tier} (${count} apps)`,
    items,
  };
}

function filterGroupedItems(items: string[], microsoftSummary: MicrosoftSummary | null) {
  if (!microsoftSummary) return items;
  const grouped = new Set(microsoftSummary.items.map((item) => item.toLowerCase()));
  return items.filter((item) => !grouped.has(item.toLowerCase()));
}

function SummaryStat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50/85 px-3 py-2.5">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">{label}</p>
      <p className="mt-1.5 text-lg font-semibold text-slate-950">{value}</p>
    </div>
  );
}

function SectionBlock({
  icon,
  title,
  items,
  totalItems,
  visibleCount,
  tone,
}: {
  icon: ReactNode;
  title: string;
  items: string[];
  totalItems: number;
  visibleCount: number;
  tone: "indigo" | "blue";
}) {
  const toneClass = tone === "indigo" ? "bg-indigo-50 text-indigo-700" : "bg-sky-50 text-sky-700";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
      <div className="flex items-center gap-2">
        <div className={cn("rounded-xl p-2", toneClass)}>{icon}</div>
        <div>
          <p className="text-sm font-semibold text-slate-900">{title}</p>
          {totalItems > visibleCount ? (
            <p className="text-xs text-slate-500">{visibleCount} of {totalItems} shown</p>
          ) : null}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {items.map((item) => (
          <Badge key={item} variant="outline">{item}</Badge>
        ))}
      </div>
    </div>
  );
}

function CompactMetricPill({ label, value }: { label: string; value: number }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 shadow-sm">
      <span className="uppercase tracking-[0.14em] text-slate-400">{label}</span>
      <span className="font-semibold text-slate-900">{value}</span>
    </span>
  );
}

function InfoRow({
  icon,
  label,
  value,
}: {
  icon?: ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="flex items-start gap-2">
      {icon ? <span className="mt-0.5 text-slate-400">{icon}</span> : null}
      <div>
        <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-400">{label}</p>
        <p className="mt-1 text-sm text-slate-700">{value}</p>
      </div>
    </div>
  );
}
