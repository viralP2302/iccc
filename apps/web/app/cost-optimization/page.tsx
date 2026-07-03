"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRightLeft,
  Bot,
  Building2,
  CircleDollarSign,
  Cloud,
  DollarSign,
  FolderKanban,
  Gauge,
  Github,
  Globe,
  KeyRound,
  MessageSquare,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Video,
} from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";

import { InfrastructureCostView } from "@/components/cost/InfrastructureCostView";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, formatCurrency, formatDateTime, type CostOptimizationApp, type CostTenant, type GraphUserResult, type UserCostOptimization } from "@/lib/api";
import { cn } from "@/lib/utils";

function getItemIcon(name: string) {
  const lower = name.toLowerCase();
  if (lower.includes("jira")) return FolderKanban;
  if (lower.includes("github")) return Github;
  if (lower.includes("slack") || lower.includes("teams")) return MessageSquare;
  if (lower.includes("zoom") || lower.includes("webex")) return Video;
  if (lower.includes("aws") || lower.includes("oracle") || lower.includes("azure")) return Cloud;
  if (lower.includes("chatgpt") || lower.includes("cursor") || lower.includes("copilot") || lower.includes("claude")) return Bot;
  if (lower.includes("microsoft") || lower.includes("license")) return KeyRound;
  return Globe;
}

function formatInactive(value: number | null) {
  if (value == null) return "Usage unavailable";
  if (value === 0) return "Active today";
  return `${value} day${value === 1 ? "" : "s"} inactive`;
}

function getPriorityTone(priority: string) {
  if (priority === "High") return "text-rose-600 bg-rose-50 border-rose-100";
  if (priority === "Medium") return "text-amber-700 bg-amber-50 border-amber-100";
  return "text-emerald-700 bg-emerald-50 border-emerald-100";
}

function getCardAccent(item: CostOptimizationApp) {
  if (item.status === "Inactive Candidate") return "border-rose-200 bg-rose-50/60";
  if (item.status === "Needs Review") return "border-amber-200 bg-amber-50/60";
  if (item.status === "Unpriced Assignment") return "border-slate-200 bg-slate-50";
  return "border-emerald-200 bg-emerald-50/40";
}

function sourceTypeLabel(sourceType: string | null) {
  if (sourceType === "direct_app_assignment") return "Direct assignment";
  if (sourceType === "group_membership") return "Group access";
  if (sourceType === "license_bundle") return "License bundle";
  if (sourceType === "platform_access") return "Platform access";
  if (sourceType === "directory_role") return "Directory role";
  return "Graph evidence";
}

function serviceLabel(service: Record<string, unknown>) {
  return String(service.friendly_name || service.service_plan_name || "Microsoft service");
}

function usageEvidenceLabel(item: CostOptimizationApp) {
  if (item.usage_source === "m365_report") return "Usage verified by Microsoft 365 reports";
  if (item.usage_source === "entra_signin") {
    return item.matched_app_name ? `Matched Entra sign-in: ${item.matched_app_name}` : "Usage verified by Entra sign-in logs";
  }
  if (item.matched_app_sign_in === true) {
    return item.matched_app_name ? `Matched app sign-in: ${item.matched_app_name}` : "Matched app sign-in found";
  }
  if (item.matched_app_sign_in === false) {
    return "No matching app sign-in found in the audit window";
  }
  return item.usage_source || "Usage signal unavailable";
}

function usageEvidenceTone(item: CostOptimizationApp) {
  if (item.matched_app_sign_in === true) return "border-emerald-100 bg-emerald-50 text-emerald-800";
  if (item.matched_app_sign_in === false) return "border-amber-100 bg-amber-50 text-amber-800";
  return "border-slate-200 bg-slate-50 text-slate-700";
}

function pricingBadge(item: CostOptimizationApp) {
  if (item.pricing_source === "finance_approved") return { label: "Finance Approved", className: "border-emerald-100 bg-emerald-50 text-emerald-700" };
  if (item.pricing_source === "estimated") return { label: "Estimated", className: "border-amber-100 bg-amber-50 text-amber-700" };
  return { label: "Unpriced", className: "border-slate-200 bg-slate-50 text-slate-600" };
}

function usageBadge(item: CostOptimizationApp) {
  const source = item.usage_source || "unavailable";
  const labels: Record<string, string> = {
    m365_report: "M365 Report",
    entra_signin: "Entra Sign-In",
    user_signin_proxy: "User Sign-In Proxy",
    device_proxy: "Device Proxy",
    unavailable: "Usage Unknown",
  };
  const className =
    source === "m365_report" || source === "entra_signin"
      ? "border-emerald-100 bg-emerald-50 text-emerald-700"
      : source === "unavailable"
        ? "border-slate-200 bg-slate-50 text-slate-600"
        : "border-amber-100 bg-amber-50 text-amber-700";
  return { label: labels[source] || source.replace(/_/g, " "), className };
}

function CostOptimizationContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [query, setQuery] = useState("");
  const [inactivePreset, setInactivePreset] = useState("7");
  const [customInactiveDays, setCustomInactiveDays] = useState("");
  const [hasSearched, setHasSearched] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchResults, setSearchResults] = useState<GraphUserResult[]>([]);
  const [selectedEmployee, setSelectedEmployee] = useState<GraphUserResult | null>(null);
  const [costData, setCostData] = useState<UserCostOptimization | null>(null);
  const [costError, setCostError] = useState<string | null>(null);
  const [loadingCost, setLoadingCost] = useState(false);
  const [activeItem, setActiveItem] = useState<CostOptimizationApp | null>(null);
  const [tenants, setTenants] = useState<CostTenant[]>([]);
  const [multiTenant, setMultiTenant] = useState(false);
  // The active view (org vs personal "user") is persisted in the URL (?view=)
  // so deep links, browser back/forward, and the report page's "Back to Overview"
  // all return to the same view the user was in. Org is the default (first) tab;
  // a ?email= deep link (e.g. from a person card) opens the User tab.
  const [viewMode, setViewMode] = useState<"user" | "org">(() => {
    const raw = searchParams.get("view");
    if (raw === "user" || raw === "org") return raw;
    return searchParams.get("email") ? "user" : "org";
  });

  // Keep state in sync with the URL (handles browser back/forward + deep links).
  useEffect(() => {
    const raw = searchParams.get("view");
    if (raw === "user" || raw === "org") {
      setViewMode((prev) => (prev === raw ? prev : raw));
    }
  }, [searchParams]);

  // Connected-tenant indicator data (shown across both User and Org views).
  useEffect(() => {
    api
      .getCostTenants()
      .then((res) => {
        setTenants(res.tenants);
        setMultiTenant(res.multi_tenant);
      })
      .catch(() => {
        setTenants([]);
        setMultiTenant(false);
      });
  }, []);

  const selectView = useCallback(
    (mode: "user" | "org") => {
      setViewMode(mode);
      const params = new URLSearchParams(Array.from(searchParams.entries()));
      params.set("view", mode);
      router.replace(`/cost-optimization?${params.toString()}`, { scroll: false });
    },
    [router, searchParams],
  );

  const thresholdDays = useMemo(() => {
    const rawValue = inactivePreset === "custom" ? customInactiveDays : inactivePreset;
    const parsed = Number.parseInt(rawValue, 10);
    if (Number.isNaN(parsed)) return 30;
    return Math.max(1, Math.min(730, parsed));
  }, [customInactiveDays, inactivePreset]);

  const showingLikelyMatches =
    hasSearched &&
    searchResults.length > 0 &&
    !searchResults.some((profile) => {
      const q = query.trim().toLowerCase();
      return profile.display_name.toLowerCase().startsWith(q) || profile.email.toLowerCase().startsWith(q);
    });

  useEffect(() => {
    if (!selectedEmployee?.email) {
      setCostData(null);
      setCostError(null);
      return;
    }

    let cancelled = false;
    setLoadingCost(true);
    setCostError(null);

    api
      .getUserCostOptimization(selectedEmployee.email, thresholdDays)
      .then((payload) => {
        if (!cancelled) {
          setCostData(payload);
        }
      })
      .catch((error: Error) => {
        if (!cancelled) {
          console.error(error);
          setCostData(null);
          setCostError(error.message || "Unable to load cost optimization data.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingCost(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEmployee?.email, thresholdDays]);

  useEffect(() => {
    if (!activeItem) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActiveItem(null);
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [activeItem]);

  const handleSearch = async (value = query) => {
    const cleanedValue = value.trim();
    setHasSearched(Boolean(cleanedValue));
    if (!cleanedValue) {
      setSearchResults([]);
      setSelectedEmployee(null);
      setSearchError(null);
      return;
    }

    setIsSearching(true);
    try {
      const results = await api.searchUser(cleanedValue);
      setSearchResults(results);
      setSelectedEmployee(results[0] ?? null);
      setSearchError(null);
    } catch (error) {
      console.error(error);
      setSearchResults([]);
      setSelectedEmployee(null);
      setSearchError(error instanceof Error ? error.message : "Directory lookup failed.");
    } finally {
      setIsSearching(false);
    }
  };

  useEffect(() => {
    const email = searchParams.get("email");
    if (!email) return;
    const cleanedEmail = email.trim();
    if (!cleanedEmail) return;
    setQuery(cleanedEmail);
    setHasSearched(true);
    setSearchError(null);
    void handleSearch(cleanedEmail);
  }, [searchParams]);

  const launchRemovalRequest = (item: CostOptimizationApp) => {
    if (!selectedEmployee) return;
    const noteParts = [
      item.notes,
      item.monthly_cost_usd != null ? `Estimated monthly cost: ${formatCurrency(item.monthly_cost_usd)}.` : "Pricing not mapped.",
      item.days_inactive != null ? `${item.days_inactive} days inactive against a ${thresholdDays}-day threshold.` : "Usage inactivity could not be verified from current Graph evidence.",
      `Source type: ${sourceTypeLabel(item.source_type)}.`,
      item.assignment_type ? `Assignment type: ${item.assignment_type}.` : null,
      item.pricing_source ? `Pricing source: ${item.pricing_source}.` : null,
      item.usage_source ? `Usage source: ${item.usage_source}.` : null,
      item.cleanup_route ? `Safe cleanup route: ${item.cleanup_route}.` : null,
    ].filter(Boolean);

    const params = new URLSearchParams({
      tab: "remove",
      email: selectedEmployee.email,
      app: item.app,
      reason: "Unused access",
      notes: noteParts.join(" "),
      step: "2",
    });
    router.push(`/add-access?${params.toString()}`);
  };

  const summary = costData?.summary;
  const cards = costData?.apps ?? [];

  return (
    <section className="space-y-6">
      <Tabs defaultValue={viewMode} value={viewMode} onValueChange={(value) => selectView(value as "user" | "org")} className="space-y-6">
        <TabsList>
          <TabsTrigger value="org">Org View</TabsTrigger>
          <TabsTrigger value="user">User View</TabsTrigger>
        </TabsList>

        <TabsContent value="org">
          <InfrastructureCostView />
        </TabsContent>

        <TabsContent value="user" className="space-y-6">
      {tenants.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[#d4ec9d] bg-white/80 px-4 py-3 text-sm shadow-sm backdrop-blur-sm">
          <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Building2 className="h-3.5 w-3.5" />
            {multiTenant ? "Connected tenants" : "Connected tenant"}
          </span>
          {tenants.map((t) => (
            <span
              key={t.key}
              className="inline-flex items-center gap-1.5 rounded-full border border-gray-200 bg-white px-3 py-1 text-xs font-semibold text-slate-700"
              title={t.subscription_count > 0 ? `Connected · ${t.subscription_count} subscription(s)` : "Configured but no data synced yet"}
            >
              <span className={cn("h-2 w-2 rounded-full", t.subscription_count > 0 ? "bg-[#7bbf00]" : "bg-amber-400")} />
              {t.label}
              <span className="text-slate-400">
                {t.subscription_count > 0 ? `· ${t.subscription_count} subs` : "· no data yet"}
              </span>
            </span>
          ))}
          {!multiTenant ? (
            <span className="text-[11px] text-slate-400">
              Add a second tenant&apos;s service principal (AZURE_DEV_*) to track another billing account.
            </span>
          ) : null}
        </div>
      ) : null}
      {activeItem && selectedEmployee ? (
        <div
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/28 p-4 backdrop-blur-md"
          role="dialog"
          onClick={() => setActiveItem(null)}
        >
          <div
            className="max-h-[88vh] w-full max-w-4xl overflow-y-auto rounded-[28px] border border-[#d4ec9d] bg-white/95 p-6 shadow-[0_30px_120px_rgba(15,23,42,0.28)] backdrop-blur"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-white">
                  {(() => {
                    const Icon = getItemIcon(activeItem.app);
                    return <Icon className="h-5 w-5" />;
                  })()}
                </div>
                <div>
                  <p className="text-lg font-semibold text-slate-950">{activeItem.app}</p>
                  <p className="mt-1 text-sm text-slate-600">{activeItem.notes || "Review the pricing evidence and route this access for cleanup if needed."}</p>
                </div>
              </div>
              <button
                className="rounded-full border border-gray-200 px-3 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
                onClick={() => setActiveItem(null)}
                type="button"
              >
                Close
              </button>
            </div>

            <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              <InfoBox label="Employee" value={selectedEmployee.display_name} />
              <InfoBox label="Evidence Source" value={activeItem.source || "Graph evidence"} />
              <InfoBox label="Assigned To" value={activeItem.assigned_to || "Not returned by Graph"} />
              <InfoBox label="Recorded At" value={activeItem.recorded_at ? formatDateTime(activeItem.recorded_at) : "Not returned by Graph"} />
              <InfoBox label="Last Used" value={activeItem.last_used_at ? formatDateTime(activeItem.last_used_at) : "Usage unavailable"} />
              <InfoBox label="Days Inactive" value={activeItem.days_inactive != null ? String(activeItem.days_inactive) : "Unknown"} />
              <InfoBox label="App Sign-In Match" value={usageEvidenceLabel(activeItem)} />
              {activeItem.matched_app_name ? <InfoBox label="Matched App" value={activeItem.matched_app_name} /> : null}
              {activeItem.matched_resource_name ? <InfoBox label="Matched Resource" value={activeItem.matched_resource_name} /> : null}
              <InfoBox label="Monthly Cost" value={formatCurrency(activeItem.monthly_cost_usd)} />
              <InfoBox label="Monthly Waste" value={formatCurrency(activeItem.estimated_monthly_waste_usd)} />
              <InfoBox label="Source Type" value={sourceTypeLabel(activeItem.source_type)} />
              <InfoBox label="Pricing Source" value={activeItem.pricing_source || "unknown"} />
              <InfoBox label="Usage Source" value={activeItem.usage_source || "unavailable"} />
              <InfoBox label="Cleanup Route" value={activeItem.cleanup_route || "review"} />
              <InfoBox label="Approver" value={activeItem.approver_hint || "IAM operations"} />
              {activeItem.assignment_source ? <InfoBox label="Assignment Source" value={activeItem.assignment_source} /> : null}
            </div>

            <div className="mt-5 rounded-2xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={activeItem.status} />
                {activeItem.confidence ? <StatusBadge status={activeItem.confidence === "verified" ? "Healthy" : "Warning"} /> : null}
              </div>
              {activeItem.detail ? <p className="mt-3 text-sm text-slate-600">{activeItem.detail}</p> : null}
              <div className={cn("mt-3 rounded-xl border px-3 py-2 text-sm", usageEvidenceTone(activeItem))}>
                <p className="font-semibold">Usage evidence</p>
                <p className="mt-1">{usageEvidenceLabel(activeItem)}</p>
                {activeItem.matched_resource_name ? <p className="mt-1 text-xs opacity-80">Matched resource: {activeItem.matched_resource_name}</p> : null}
                {activeItem.usage_source ? <p className="mt-1 text-xs opacity-80">Source: {activeItem.usage_source}</p> : null}
              </div>
              {activeItem.reference_id ? (
                <p className="mt-3 break-all text-xs text-slate-500">
                  Reference ID: {activeItem.reference_id}
                </p>
              ) : null}
            </div>

            <div className="mt-5 rounded-2xl border border-[#d4ec9d] bg-[#effad8] p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#2f4700]">Cleanup path</p>
              <p className="mt-2 text-sm font-medium text-slate-900">
                {activeItem.cleanup_path || "Review this entitlement source before creating a removal request."}
              </p>
              {activeItem.impact_summary ? <p className="mt-2 text-sm leading-6 text-slate-600">{activeItem.impact_summary}</p> : null}
            </div>

            {activeItem.included_services.length > 0 ? (
              <div className="mt-5 rounded-2xl border border-blue-100 bg-blue-50 p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">Included Microsoft services</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {activeItem.included_services.map((service, index) => (
                    <span key={`${serviceLabel(service)}-${index}`} className="rounded-full border border-blue-100 bg-white px-3 py-1 text-xs font-medium text-blue-800">
                      {serviceLabel(service)}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="mt-6 flex flex-wrap justify-end gap-3">
              <Button variant="outline" onClick={() => setActiveItem(null)}>
                Close
              </Button>
              <Button onClick={() => launchRemovalRequest(activeItem)}>
                {activeItem.is_directly_removable ? "Create Removal Request" : "Review in Remove Access"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}

      <Card className="border-[#d4ec9d] bg-white/80 backdrop-blur-sm">
        <CardHeader>
          <CardTitle>Find Employee</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          <form
            className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_320px_120px]"
            onSubmit={(event) => {
              event.preventDefault();
              void handleSearch();
            }}
          >
            <Input placeholder="Search by employee name or email" value={query} onChange={(event) => setQuery(event.target.value)} />
            <label className="space-y-1.5">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <Select
                  className="sm:min-w-[180px]"
                  options={[
                    { label: "7 days", value: "7" },
                    { label: "1 month", value: "30" },
                    { label: "2 months", value: "60" },
                    { label: "6 months", value: "180" },
                    { label: "1 year", value: "365" },
                    { label: "2 years", value: "730" },
                    { label: "Custom", value: "custom" },
                  ]}
                  value={inactivePreset}
                  onChange={(event) => setInactivePreset(event.target.value)}
                />
                {inactivePreset === "custom" ? (
                  <div className="flex items-center gap-2">
                    <Input
                      className="w-full sm:w-28"
                      min="1"
                      max="730"
                      type="number"
                      value={customInactiveDays}
                      onChange={(event) => setCustomInactiveDays(event.target.value)}
                      placeholder="Days"
                    />
                    <span className="shrink-0 text-sm text-slate-500">days</span>
                  </div>
                ) : null}
                <span className="shrink-0 text-sm text-slate-500">{inactivePreset === "custom" ? "Custom" : `${thresholdDays} days`}</span>
              </div>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Unused for at least</p>
            </label>
            <Button className="w-full xl:w-auto" disabled={isSearching} type="submit">
              {isSearching ? "Searching..." : "Search"}
            </Button>
          </form>

          {isSearching ? (
            <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-500">
              Searching the live directory...
            </div>
          ) : null}
          {!hasSearched ? (
            <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-600">
              Enter an employee name or email to review assigned apps, monthly cost, and cleanup opportunities.
            </div>
          ) : null}
          {searchError ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
              Directory lookup failed. {searchError}
            </div>
          ) : null}
          {showingLikelyMatches ? (
            <p className="text-sm text-sky-700">
              Showing likely matches for <span className="font-medium">{query.trim()}</span>. If this is not the right person, try the full name or email.
            </p>
          ) : null}

          {!isSearching && searchResults.length > 0 ? (
            <div className="grid gap-4 md:grid-cols-2">
              {searchResults.map((profile) => (
                <button
                  key={profile.id}
                  className={cn(
                    "rounded-xl border p-4 text-left transition",
                    selectedEmployee?.email === profile.email ? "border-[#bfe56f] bg-[#effad8]" : "border-gray-200 bg-white hover:border-[#d4ec9d]",
                  )}
                  onClick={() => {
                    setQuery(profile.display_name);
                    setSelectedEmployee(profile);
                  }}
                  type="button"
                >
                  <p className="font-semibold text-slate-900">{profile.display_name}</p>
                  <p className="mt-1 text-sm text-slate-500">{profile.email}</p>
                  <p className="mt-3 text-sm text-slate-700">
                    {(profile.department || "Unknown department") + " - " + (profile.job_title || "Directory User")}
                  </p>
                </button>
              ))}
            </div>
          ) : hasSearched && !isSearching && !searchError ? (
            <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-600">
              No person found matching <span className="font-medium text-slate-900">{query.trim()}</span>. Check the spelling or try searching by email.
            </div>
          ) : null}
        </CardContent>
      </Card>

          {selectedEmployee ? (
        <div className="space-y-6">
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
            Monthly Cost shows finance-approved pricing where available. Unpriced assignments are excluded from savings until finance-approved pricing is mapped.
          </div>

          <Card className="overflow-hidden rounded-2xl border border-gray-100 bg-white shadow-sm">
            <CardContent className="grid gap-4 p-6 md:grid-cols-2 xl:grid-cols-4">
              <SummaryStat
                icon={CircleDollarSign}
                label="Monthly Cost"
                tone="indigo"
                value={summary ? formatCurrency(summary.monthly_cost_total) : "Loading..."}
                sublabel="Finance-approved mapped total"
              />
              <SummaryStat
                icon={DollarSign}
                label="Potential Savings"
                tone="rose"
                value={summary ? formatCurrency(summary.potential_monthly_savings) : "Loading..."}
                sublabel={summary ? `${formatCurrency(summary.potential_annual_savings)} annually from verified inactive items` : "Projected annual savings"}
              />
              <SummaryStat
                icon={ArrowRightLeft}
                label="Inactive Candidates"
                tone="amber"
                value={summary ? String(summary.inactive_app_count) : "Loading..."}
                sublabel={summary ? `${summary.assigned_app_count} total assignments reviewed` : "Assignments under review"}
              />
              <SummaryStat
                icon={summary?.optimization_priority === "High" ? ShieldAlert : ShieldCheck}
                label="Optimization Priority"
                tone={summary?.optimization_priority === "High" ? "rose" : summary?.optimization_priority === "Medium" ? "amber" : "emerald"}
                value={summary?.optimization_priority || "Loading..."}
                sublabel={
                  summary?.usage_signal === "app_sign_in"
                    ? "Using app sign-in logs"
                    : summary?.usage_signal === "device_proxy"
                      ? "Using device activity proxy"
                      : summary?.usage_signal === "unavailable"
                        ? "Usage signal unavailable"
                        : "Using user sign-in evidence"
                }
              />
            </CardContent>
          </Card>

          {loadingCost ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {Array.from({ length: 6 }).map((_, index) => (
                <div key={index} className="h-52 animate-pulse rounded-2xl border border-gray-200 bg-white/70" />
              ))}
            </div>
          ) : costError ? (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
              Failed to load cost insights. {costError}
            </div>
          ) : costData ? (
            <>
              {summary?.usage_signal !== "app_sign_in" ? (
                <div className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-sm text-sky-800">
                  <p className="font-semibold text-sky-950">Usage evidence note</p>
                  <p className="mt-2">
                    App-specific Microsoft Entra sign-in evidence is not available for this response. The page will keep costs visible,
                    but it will avoid marking individual apps as active or inactive unless Graph audit logs provide a matched app sign-in.
                  </p>
                </div>
              ) : null}
              {summary?.warnings.length ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
                  {summary.warnings.join(" ")}
                </div>
              ) : null}

              {cards.length ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {cards.map((item) => {
                    const Icon = getItemIcon(item.app);
                    return (
                      <div
                        key={`${item.app}-${item.reference_id ?? item.recorded_at ?? item.source}`}
                        className={cn(
                          "cursor-pointer rounded-2xl border p-5 text-left shadow-sm transition hover:-translate-y-0.5 hover:shadow-[0_20px_45px_rgba(15,23,42,0.08)]",
                          getCardAccent(item),
                        )}
                        onClick={() => setActiveItem(item)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            setActiveItem(item);
                          }
                        }}
                        role="button"
                        tabIndex={0}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-start gap-3">
                            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white text-slate-800 shadow-sm">
                              <Icon className="h-5 w-5" />
                            </div>
                            <div>
                              <p className="font-semibold text-slate-900">{item.app}</p>
                              <p className="mt-1 text-sm text-slate-500">{item.source || "Graph evidence"}</p>
                            </div>
                          </div>
                          <StatusBadge status={item.status} />
                        </div>

                        <div className="mt-5 grid gap-3 sm:grid-cols-2">
                          <Metric label="Monthly cost" value={formatCurrency(item.monthly_cost_usd)} />
                          <Metric label="Potential waste" value={formatCurrency(item.estimated_monthly_waste_usd)} />
                          <Metric label="Last used" value={item.last_used_at ? formatDateTime(item.last_used_at) : "Usage unavailable"} />
                          <Metric label="Inactive" value={formatInactive(item.days_inactive)} />
                        </div>

                        <div className={cn("mt-4 rounded-xl border px-3 py-2 text-xs leading-5", usageEvidenceTone(item))}>
                          <p className="font-semibold">{usageEvidenceLabel(item)}</p>
                          {item.matched_resource_name ? <p className="mt-1 opacity-80">Matched resource: {item.matched_resource_name}</p> : null}
                          {item.usage_source ? <p className="mt-1 opacity-80">Source: {item.usage_source}</p> : null}
                        </div>

                        <div className="mt-3 flex flex-wrap gap-2">
                          {(() => {
                            const badge = pricingBadge(item);
                            return <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${badge.className}`}>{badge.label}</span>;
                          })()}
                          {(() => {
                            const badge = usageBadge(item);
                            return <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${badge.className}`}>{badge.label}</span>;
                          })()}
                        </div>

                        <p className="mt-3 line-clamp-2 text-sm text-slate-600">{item.notes || item.detail || "Review this assignment for cleanup."}</p>
                        {item.recommendation ? <p className="mt-2 line-clamp-2 text-sm font-medium text-slate-700">{item.recommendation}</p> : null}

                        {item.cleanup_path ? (
                          <div className="mt-4 rounded-xl border border-[#d4ec9d] bg-white/75 px-3 py-3">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-full border border-[#d4ec9d] bg-[#effad8] px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-[#2f4700]">
                                {sourceTypeLabel(item.source_type)}
                              </span>
                              {!item.is_directly_removable ? (
                                <span className="rounded-full border border-amber-100 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-amber-700">
                                  Owner review
                                </span>
                              ) : null}
                            </div>
                            <p className="mt-2 line-clamp-2 text-xs leading-5 text-slate-600">{item.cleanup_path}</p>
                            {item.included_services.length > 0 ? (
                              <div className="mt-2 flex flex-wrap gap-1.5">
                                {item.included_services.slice(0, 4).map((service, index) => (
                                  <span key={`${serviceLabel(service)}-${index}`} className="rounded-full bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700">
                                    {serviceLabel(service)}
                                  </span>
                                ))}
                                {item.included_services.length > 4 ? (
                                  <span className="rounded-full bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-500">
                                    +{item.included_services.length - 4} more
                                  </span>
                                ) : null}
                              </div>
                            ) : null}
                          </div>
                        ) : null}

                        <div className="mt-5 flex items-center justify-between gap-3">
                          <div className="inline-flex items-center gap-2 text-xs font-medium text-slate-500">
                            <Sparkles className="h-3.5 w-3.5" />
                            Click for pricing rationale
                          </div>
                          <Button
                            size="sm"
                            onClick={(event) => {
                              event.stopPropagation();
                              launchRemovalRequest(item);
                            }}
                          >
                            {item.is_directly_removable ? "Create Removal Request" : "Review Path"}
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-2xl border border-dashed border-gray-300 bg-white/75 p-10 text-center">
                  <Gauge className="mx-auto h-10 w-10 text-slate-300" />
                  <p className="mt-4 font-semibold text-slate-900">No priced assignments found for {selectedEmployee.display_name}</p>
                  <p className="mt-2 text-sm text-slate-500">
                    The user has no mapped apps or licenses in the current pricing catalog, so there is no savings estimate yet.
                  </p>
                </div>
              )}
            </>
          ) : null}
        </div>
      ) : null}
        </TabsContent>
      </Tabs>
    </section>
  );
}

export default function CostOptimizationPage() {
  return (
    <Suspense fallback={<section className="p-6 text-sm text-slate-500">Loading cost optimization...</section>}>
      <CostOptimizationContent />
    </Suspense>
  );
}

function SummaryStat({
  icon: Icon,
  label,
  value,
  sublabel,
  tone,
}: {
  icon: typeof CircleDollarSign;
  label: string;
  value: string;
  sublabel: string;
  tone: "indigo" | "rose" | "amber" | "emerald";
}) {
  const toneClasses = {
    indigo: "bg-[#effad8] text-[#5f9200]",
    rose: "bg-rose-50 text-rose-600",
    amber: "bg-amber-50 text-amber-600",
    emerald: "bg-emerald-50 text-emerald-600",
  }[tone];

  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div className={cn("flex h-12 w-12 items-center justify-center rounded-2xl shadow-sm", toneClasses)}>
          <Icon className="h-5 w-5" />
        </div>
        <span className="rounded-full bg-slate-50 px-2.5 py-1 text-[11px] font-medium uppercase tracking-wide text-slate-500">
          Live
        </span>
      </div>
      <p className="mt-5 text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-4xl font-bold tracking-tight text-slate-900">{value}</p>
      <p className="mt-3 max-w-[22ch] text-sm leading-6 text-slate-500">{sublabel}</p>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-white/80 bg-white/80 px-3 py-3">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-medium text-slate-900">{value}</p>
    </div>
  );
}

function InfoBox({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-800">{value}</p>
    </div>
  );
}
