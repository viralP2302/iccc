"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { api, type GraphManagerResult, type GraphUserResult, type RemovalOption, type RemovalSourceType, type UserEntitlements, type UserRemovalOptions } from "@/lib/api";
import { EmployeeAccessOverview } from "@/components/employee-access-overview";
import { ManagerRoutingPanel } from "@/components/manager-routing-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME, DEMO_MODE } from "@/lib/runtime-config";

const reasonOptions = [
  { label: "Role change", value: "Role change" },
  { label: "Unused access", value: "Unused access" },
  { label: "Policy remediation", value: "Policy remediation" },
  { label: "Security remediation", value: "Security remediation" },
];

const stepLabels = ["Find Employee", "Select Access to Remove", "Reason & Confirm"];

export function RemoveAccessForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [step, setStep] = useState(1);
  const [query, setQuery] = useState("");
  const [selectedOptionIds, setSelectedOptionIds] = useState<string[]>([]);
  const [reason, setReason] = useState("Unused access");
  const [notes, setNotes] = useState("");
  const [selectedEmployee, setSelectedEmployee] = useState<GraphUserResult | null>(null);
  const [searchResults, setSearchResults] = useState<GraphUserResult[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [entitlements, setEntitlements] = useState<UserEntitlements | null>(null);
  const [entitlementsError, setEntitlementsError] = useState<string | null>(null);
  const [removalOptions, setRemovalOptions] = useState<UserRemovalOptions | null>(null);
  const [removalOptionsError, setRemovalOptionsError] = useState<string | null>(null);
  const [loadingEntitlements, setLoadingEntitlements] = useState(false);
  const [resolvedManager, setResolvedManager] = useState<GraphManagerResult | null>(null);
  const [manualManager, setManualManager] = useState<GraphManagerResult | null>(null);
  const [managerQuery, setManagerQuery] = useState("");
  const [managerResults, setManagerResults] = useState<GraphUserResult[]>([]);
  const [managerLoading, setManagerLoading] = useState(false);
  const [managerError, setManagerError] = useState<string | null>(null);

  const selectedOptions = (removalOptions?.options ?? []).filter((option) => selectedOptionIds.includes(option.id));
  const routingManager = manualManager || resolvedManager;
  const employee = selectedEmployee
    ? {
        name: selectedEmployee.display_name,
        email: selectedEmployee.email,
        department: selectedEmployee.department || "Unknown",
      }
    : {
        name: "",
        email: "",
        department: "",
      };

  const handleSearch = async (value = query, fallbackUser: GraphUserResult | null = null) => {
    const cleanedValue = value.trim();
    setHasSearched(Boolean(cleanedValue));
    if (!cleanedValue) {
      setSearchResults([]);
      setSearchError(null);
      setSelectedEmployee(fallbackUser);
      return;
    }

    setIsSearching(true);
    try {
      const results = await api.searchUser(cleanedValue);
      setSearchResults(results);
      setSearchError(null);
      setSelectedEmployee(results[0] ?? fallbackUser);
    } catch (error) {
      console.error(error);
      setSearchResults(fallbackUser ? [fallbackUser] : []);
      setSearchError(error instanceof Error ? error.message : "I could not verify this employee in Entra ID.");
      setSelectedEmployee(fallbackUser);
    } finally {
      setIsSearching(false);
    }
  };

  const displayedProfiles = searchResults;
  const showingLikelyMatches =
    hasSearched &&
    searchResults.length > 0 &&
    !searchResults.some((profile) => {
      const q = query.trim().toLowerCase();
      return profile.display_name.toLowerCase().startsWith(q) || profile.email.toLowerCase().startsWith(q);
    });

  useEffect(() => {
    const email = searchParams.get("email");
    const name = searchParams.get("name");
    const presetReason = searchParams.get("reason");
    const presetNotes = searchParams.get("notes");
    const presetStep = searchParams.get("step");

    if (presetReason) {
      setReason(presetReason);
    }
    if (presetNotes) {
      setNotes(presetNotes);
    }
    if (email || name) {
      const fallbackUser: GraphUserResult = {
        id: `url-prefill-${email || name}`,
        display_name: name || email || "Selected user",
        email: email || "",
        job_title: null,
        department: null,
        office_location: null,
        phone: null,
        account_enabled: null,
      };
      const queryValue = email || name || "";
      setQuery(queryValue);
      void handleSearch(queryValue, DEMO_MODE ? fallbackUser : null);
    }
    if (presetStep) {
      const stepValue = Number.parseInt(presetStep, 10);
      if (!Number.isNaN(stepValue)) {
        setStep(Math.max(1, Math.min(3, stepValue)));
      }
    }
  }, [searchParams]);

  useEffect(() => {
    const options = removalOptions?.options ?? [];
    const requestedApp = searchParams.get("app");
    setSelectedOptionIds((current) => {
      const validIds = new Set(options.map((option) => option.id));
      const retained = current.filter((item) => validIds.has(item));
      if (requestedApp) {
        const requestedMatches = options.filter(
          (option) =>
            option.source_type === "direct_app_assignment"
            && (option.label === requestedApp || option.label.toLowerCase().includes(requestedApp.toLowerCase())),
        );
        if (requestedMatches.length > 0) {
          return requestedMatches.map((option) => option.id);
        }
      }
      if (retained.length > 0) {
        return retained;
      }
      return [];
    });
  }, [removalOptions?.options, searchParams]);

  useEffect(() => {
    if (!selectedEmployee?.email) {
      setEntitlements(null);
      setEntitlementsError(null);
      setRemovalOptions(null);
      setRemovalOptionsError(null);
      return;
    }

    let cancelled = false;
    setLoadingEntitlements(true);
    setEntitlementsError(null);
    setRemovalOptionsError(null);

    Promise.all([
      api.getUserEntitlements(selectedEmployee.email),
      api.getUserRemovalOptions(selectedEmployee.email),
    ])
      .then(([entitlementsPayload, removalPayload]) => {
        if (!cancelled) {
          setEntitlements(entitlementsPayload);
          setRemovalOptions(removalPayload);
        }
      })
      .catch((error: Error) => {
        if (!cancelled) {
          console.error(error);
          setEntitlements(null);
          setRemovalOptions(null);
          setEntitlementsError(error.message || "Unable to load current access details.");
          setRemovalOptionsError(error.message || "Unable to load removal options.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingEntitlements(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEmployee?.email]);

  useEffect(() => {
    if (!selectedEmployee?.email) {
      setResolvedManager(null);
      setManualManager(null);
      setManagerQuery("");
      setManagerResults([]);
      setManagerError(null);
      return;
    }

    let cancelled = false;
    setManagerLoading(true);
    setManagerError(null);
    setManualManager(null);
    setManagerResults([]);

    api
      .getUserManager(selectedEmployee.email)
      .then((manager) => {
        if (cancelled) return;
        if (manager.success && manager.email) {
          setResolvedManager(manager);
        } else {
          setResolvedManager(null);
          setManagerError(manager.error || "Manager not returned by Microsoft Graph; routing to IAM operations.");
        }
      })
      .catch((error: Error) => {
        if (cancelled) return;
        setResolvedManager(null);
        setManagerError(error.message || "Manager not returned by Microsoft Graph; routing to IAM operations.");
      })
      .finally(() => {
        if (!cancelled) {
          setManagerLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEmployee?.email]);

  const searchManagers = async () => {
    const cleanedValue = managerQuery.trim();
    if (!cleanedValue) {
      setManagerResults([]);
      return;
    }

    setManagerLoading(true);
    setManagerError(null);
    try {
      const results = await api.searchUser(cleanedValue);
      setManagerResults(results);
      if (results.length === 0) {
        setManagerError("No manager matches were returned by Microsoft Graph.");
      }
    } catch (error) {
      console.error(error);
      setManagerResults([]);
      setManagerError(error instanceof Error ? error.message : "Manager search failed.");
    } finally {
      setManagerLoading(false);
    }
  };

  const selectManualManager = (person: GraphUserResult) => {
    setManualManager({
      success: true,
      display_name: person.display_name,
      email: person.email,
      job_title: person.job_title,
      error: null,
    });
    setManagerQuery(person.display_name);
    setManagerResults([]);
    setManagerError(null);
  };

  const toggleOption = (optionId: string) => {
    const option = removalOptions?.options.find((item) => item.id === optionId);
    if (!option || option.source_type !== "direct_app_assignment") {
      return;
    }
    setSelectedOptionIds((current) => (current.includes(optionId) ? current.filter((item) => item !== optionId) : [...current, optionId]));
  };

  const selectedLabels = selectedOptions.map((option) => option.label);

  const removalEvidence = selectedOptions
    .map((option, index) => {
      const details = [
        `${index + 1}. ${option.label}`,
        `Source type: ${sourceTypeLabel(option.source_type)}`,
        `Source: ${option.source || "Graph evidence"}`,
        option.group_name ? `Group: ${option.group_name}` : null,
        option.group_member_count != null ? `Group members: ${option.group_member_count}` : null,
        option.group_owner_names.length ? `Group owners: ${option.group_owner_names.join(", ")}` : null,
        option.group_owner_emails.length ? `Group owner emails: ${option.group_owner_emails.join(", ")}` : null,
        option.graph_reference_id ? `Graph reference: ${option.graph_reference_id}` : null,
        `Recommended action: ${option.recommended_action}`,
        `Impact: ${option.impact_summary}`,
        option.warnings.length ? `Warnings: ${option.warnings.join(" ")}` : null,
      ].filter(Boolean);
      return details.join("\n");
    })
    .join("\n\n");

  const submitCase = async () => {
    if (!DEFAULT_OPERATOR_EMAIL) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    try {
      setIsSubmitting(true);
      const created = await api.createCase({
        request_type: "remove_access",
        employee_email: employee.email,
        employee_name: employee.name,
        employee_department: employee.department,
        employee_job_title: null,
        application: selectedLabels.join(", ") || "Selected access",
        permission_level: "Source-aware Remove Access",
        duration_type: "permanent",
        business_justification: [
          `Removal requested for reason: ${reason}.`,
          notes ? `Requester notes: ${notes}` : null,
          "Selected evidence:",
          removalEvidence || "No removal evidence selected.",
          "Execution note: this request is case-only. No Entra writeback or automatic revocation was performed.",
        ].filter(Boolean).join("\n\n"),
        // Temporary until Entra SSO session is enforced.
        requested_by_email: DEFAULT_OPERATOR_EMAIL,
        requested_by_name: DEFAULT_OPERATOR_NAME || DEFAULT_OPERATOR_EMAIL,
        ...(routingManager?.email
          ? {
              assigned_to_email: routingManager.email,
              assigned_to_name: routingManager.display_name || routingManager.email,
            }
          : {}),
        priority: "medium",
      });
      const params = new URLSearchParams({
        status: "pending",
        success: "removal_created",
        caseNumber: created.case_number,
      });
      if (created.jira_ticket_url) {
        params.set("jiraUrl", created.jira_ticket_url);
      }
      router.push(`/cases?${params.toString()}`);
    } catch (error) {
      console.error(error);
      window.alert("Unable to create removal request right now.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <section className="space-y-6">
      <div className="grid gap-3 md:grid-cols-3">
        {stepLabels.map((label, index) => (
          <div key={label} className={`rounded-xl border p-4 ${index + 1 === step ? "border-[#bfe56f] bg-[#effad8]" : "border-gray-200 bg-white"}`}>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Step {index + 1}</p>
            <p className="mt-2 font-semibold text-slate-900">{label}</p>
          </div>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{stepLabels[step - 1]}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {step === 1 ? (
            <>
              <form
                className="flex gap-3"
                onSubmit={(event) => {
                  event.preventDefault();
                  void handleSearch();
                }}
              >
                <Input placeholder="Search employee by name or email" value={query} onChange={(event) => setQuery(event.target.value)} />
                <Button disabled={isSearching} type="submit" variant="outline">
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
                  Enter an employee name or email to search the live directory.
                </div>
              ) : null}
              {searchError ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
                  Directory lookup failed. {searchError}
                </div>
              ) : null}
              {showingLikelyMatches ? (
                <p className="text-sm text-sky-700">Showing likely matches for <span className="font-medium">{query.trim()}</span>. If this is not the right person, try the full name or email.</p>
              ) : null}
              {!isSearching && displayedProfiles.length > 0 ? (
                <div className="grid gap-4 md:grid-cols-2">
                  {displayedProfiles.map((profile) => (
                    <button
                      key={profile.id}
                      className={`rounded-xl border p-4 text-left ${employee.email === profile.email ? "border-[#bfe56f] bg-[#effad8]" : "border-gray-200 bg-white"}`}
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
              {selectedEmployee ? (
                <div className="space-y-3">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">Current access snapshot for {employee.name}</p>
                    <p className="mt-1 text-sm text-slate-500">Review the user&apos;s current applications, infrastructure access, and licenses before removing access.</p>
                  </div>
                  {loadingEntitlements ? (
                    <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-500">
                      Loading current access evidence...
                    </div>
                  ) : entitlements ? (
                    <>
                      <EmployeeAccessOverview
                        overview={{
                          applications: entitlements.applications,
                          infrastructure: entitlements.infrastructure,
                          licenses: entitlements.licenses,
                        }}
                      />
                      {removalOptions ? (
                        <>
                          <div className="grid gap-3 md:grid-cols-5">
                            <SummaryTile label="Removal options" value={removalOptions.summary.total} />
                            <SummaryTile label="App roles" value={removalOptions.summary.direct_app_assignment} />
                            <SummaryTile label="Group inherited" value={removalOptions.summary.group_inherited_access} />
                            <SummaryTile label="Infrastructure" value={removalOptions.summary.infrastructure_access} />
                            <DormantTile value={removalOptions.usage?.dormant_count ?? 0} active={Boolean(removalOptions.usage?.available)} />
                          </div>
                          {removalOptions.usage && !removalOptions.usage.available ? (
                            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                              Usage / dormancy insight is unavailable: {removalOptions.usage.message || "sign-in data could not be read."} Grant
                              {" "}<span className="font-medium">AuditLog.Read.All</span> (and <span className="font-medium">User.Read.All</span> for signInActivity) to enable it.
                            </div>
                          ) : removalOptions.usage?.available && removalOptions.usage.dormant_count > 0 ? (
                            <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                              {removalOptions.usage.dormant_count} item(s) show no sign-in in the last {removalOptions.usage.lookback_days} days — prioritized at the top of the list below.
                            </div>
                          ) : null}
                        </>
                      ) : null}
                      {entitlements.evidence_summary.warnings.length > 0 ? (
                        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
                          {entitlements.evidence_summary.warnings.join(" ")}
                        </div>
                      ) : null}
                      {removalOptionsError ? (
                        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
                          {removalOptionsError}
                        </div>
                      ) : null}
                    </>
                  ) : entitlementsError ? (
                    <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-600">
                      {entitlementsError}
                    </div>
                  ) : null}
                  <ManagerRoutingPanel
                    error={managerError}
                    loading={managerLoading}
                    manager={routingManager}
                    onQueryChange={setManagerQuery}
                    onSearch={() => void searchManagers()}
                    onSelect={selectManualManager}
                    query={managerQuery}
                    results={managerResults}
                  />
                </div>
              ) : null}
            </>
          ) : null}

          {step === 2 ? (
            <div className="space-y-4">
              <div className="rounded-xl border border-[#d4ec9d] bg-[#effad8] px-4 py-3 text-sm text-[#2f4700]">
                Only direct user app assignments can be selected for removal in this flow. Group, license, and infrastructure access are shown as evidence and should be handled by the group owner or platform owner.
              </div>
              {removalOptions?.options.length ? (
                <div className="grid gap-3">
                  {removalOptions.options.map((option) => (
                    <RemovalOptionRow
                      checked={selectedOptionIds.includes(option.id)}
                      key={option.id}
                      onToggle={() => toggleOption(option.id)}
                      option={option}
                    />
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-dashed border-gray-300 bg-slate-50 p-6 text-sm text-slate-600">
                  No removable access evidence was mapped for this user from the current Graph response.
                </div>
              )}
            </div>
          ) : null}

          {step === 3 ? (
            <div className="space-y-4">
              <Select onChange={(event) => setReason(event.target.value)} options={reasonOptions} value={reason} />
              <Textarea placeholder="Add context for the removal request" value={notes} onChange={(event) => setNotes(event.target.value)} />
              <div className="rounded-xl border border-gray-200 bg-slate-50 p-4">
                <p className="font-semibold text-slate-900">Summary</p>
                <p className="mt-3 text-sm text-slate-700">
                  Request removal of {selectedLabels.join(", ") || "selected access"} for {employee.name}.
                </p>
                <p className="mt-1 text-sm text-slate-500">Reason: {reason}</p>
                {notes ? <p className="mt-1 text-sm text-slate-500">Notes: {notes}</p> : null}
                {selectedOptions.length > 0 ? (
                  <div className="mt-4 space-y-3">
                    {selectedOptions.map((option) => (
                      <div key={option.id} className="rounded-xl border border-white bg-white px-4 py-3 shadow-sm">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="font-medium text-slate-900">{option.label}</p>
                          <Badge variant="outline">{sourceTypeLabel(option.source_type)}</Badge>
                        </div>
                        <p className="mt-2 text-sm text-slate-600">{option.recommended_action}</p>
                        <p className="mt-1 text-sm text-slate-500">{option.impact_summary}</p>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}

          <div className="flex flex-wrap justify-between gap-3">
            <Button disabled={step === 1} variant="outline" onClick={() => setStep((value) => Math.max(1, value - 1))}>
              Back
            </Button>
            {step < 3 ? (
              <Button disabled={(step === 1 && !selectedEmployee) || (step === 2 && selectedOptionIds.length === 0)} onClick={() => setStep((value) => Math.min(3, value + 1))}>
                Continue
              </Button>
            ) : (
              <Button disabled={isSubmitting || selectedOptionIds.length === 0} onClick={() => void submitCase()}>
                {isSubmitting ? "Submitting..." : "Confirm Removal"}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </section>
  );
}

function sourceTypeLabel(sourceType: RemovalSourceType) {
  const labels: Record<RemovalSourceType, string> = {
    direct_app_assignment: "Direct app assignment",
    group_inherited_access: "Group inherited",
    license_bundle: "License bundle",
    infrastructure_access: "Infrastructure",
  };
  return labels[sourceType];
}

function sourceTone(sourceType: RemovalSourceType) {
  if (sourceType === "direct_app_assignment") return "border-emerald-200 bg-emerald-50 text-emerald-800";
  if (sourceType === "group_inherited_access") return "border-amber-200 bg-amber-50 text-amber-800";
  if (sourceType === "license_bundle") return "border-blue-200 bg-blue-50 text-blue-800";
  return "border-slate-200 bg-slate-50 text-slate-800";
}

function serviceLabel(service: Record<string, unknown>) {
  return String(service.friendly_name || service.service_plan_name || "Microsoft service");
}

function SummaryTile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-slate-950">{value}</p>
    </div>
  );
}

function DormantTile({ value, active }: { value: number; active: boolean }) {
  const highlight = active && value > 0;
  return (
    <div className={`rounded-xl border px-4 py-3 ${highlight ? "border-red-200 bg-red-50" : "border-slate-200 bg-white"}`}>
      <p className={`text-xs font-semibold uppercase tracking-wide ${highlight ? "text-red-600" : "text-slate-500"}`}>Dormant access</p>
      <p className={`mt-2 text-2xl font-semibold ${highlight ? "text-red-700" : "text-slate-950"}`}>{active ? value : "—"}</p>
    </div>
  );
}

function usageBadgeClasses(status: RemovalOption["usage_status"]) {
  if (status === "dormant") return "border-red-200 bg-red-50 text-red-700";
  if (status === "active") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  return "border-slate-200 bg-slate-50 text-slate-600";
}

function usageBadgeText(option: RemovalOption) {
  if (option.usage_status === "dormant") {
    return option.days_inactive != null ? `Dormant · ${option.days_inactive}d idle` : "Dormant · no recent use";
  }
  if (option.usage_status === "active") {
    return option.days_inactive != null ? `Active · used ${option.days_inactive}d ago` : "Active";
  }
  return "Usage unknown";
}

function priorityBadgeClasses(priority: RemovalOption["revoke_priority"]) {
  if (priority === "high") return "border-red-300 bg-red-100 text-red-800";
  if (priority === "medium") return "border-amber-300 bg-amber-100 text-amber-800";
  return "border-slate-200 bg-slate-50 text-slate-500";
}

function RemovalOptionRow({ checked, onToggle, option }: { checked: boolean; onToggle: () => void; option: RemovalOption }) {
  const actionable = option.source_type === "direct_app_assignment";
  const ownerNames = option.group_owner_names.length ? option.group_owner_names.join(", ") : null;
  const ownerEmails = option.group_owner_emails.length ? option.group_owner_emails.join(", ") : null;
  const assignmentLabel =
    option.assignment_source === "group"
      ? "Group-based license"
      : option.assignment_source === "direct"
        ? "Direct license assignment"
        : option.source_type === "license_bundle"
          ? "License assignment source unknown"
          : null;
  return (
    <label
      className={`flex gap-4 rounded-2xl border p-4 transition ${
        checked ? "border-[#bfe56f] bg-[#effad8]" : "border-gray-200 bg-white"
      } ${
        actionable ? "cursor-pointer hover:border-[#d4ec9d]" : "cursor-not-allowed opacity-60 grayscale"
      }`}
    >
      <div className="pt-1">
        <Checkbox checked={checked} disabled={!actionable} onChange={onToggle} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-semibold text-slate-950">{option.label}</p>
          <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${sourceTone(option.source_type)}`}>
            {sourceTypeLabel(option.source_type)}
          </span>
          <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${usageBadgeClasses(option.usage_status)}`} title={option.usage_note || undefined}>
            {usageBadgeText(option)}
          </span>
          {option.revoke_priority !== "low" ? (
            <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${priorityBadgeClasses(option.revoke_priority)}`}>
              {option.revoke_priority === "high" ? "High priority to revoke" : "Review to revoke"}
            </span>
          ) : null}
          {option.confidence ? <Badge variant="outline">{option.confidence}</Badge> : null}
          {assignmentLabel ? <Badge variant="outline">{assignmentLabel}</Badge> : null}
        </div>
        <p className="mt-2 text-sm font-medium text-slate-700">{option.recommended_action}</p>
        <p className="mt-1 text-sm leading-6 text-slate-500">{option.impact_summary}</p>
        {option.source_type === "license_bundle" && option.included_services.length > 0 ? (
          <div className="mt-3 rounded-xl border border-blue-100 bg-blue-50 px-3 py-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">Included Microsoft services</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {option.included_services.slice(0, 8).map((service, index) => (
                <Badge key={`${serviceLabel(service)}-${index}`} variant="outline">
                  {serviceLabel(service)}
                </Badge>
              ))}
              {option.included_services.length > 8 ? <Badge variant="gray">+{option.included_services.length - 8} more</Badge> : null}
            </div>
          </div>
        ) : null}
        {!actionable ? (
          <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
            This cannot be removed directly from this flow. Ask the group owner or platform owner to remove this user&apos;s permission at the source; changing the group itself can impact other users.
            {ownerNames || ownerEmails ? (
              <span className="mt-1 block">
                Owner: {ownerNames || ownerEmails}
              </span>
            ) : (
              <span className="mt-1 block">Owner was not returned by Microsoft Graph for this group.</span>
            )}
          </div>
        ) : null}
        <div className="mt-3 flex flex-wrap gap-2 text-xs text-slate-500">
          {option.source ? <Badge variant="gray">{option.source}</Badge> : null}
          {option.group_name ? <Badge variant="outline">Group: {option.group_name}</Badge> : null}
          {ownerNames ? <Badge variant="outline">Owner: {ownerNames}</Badge> : null}
          {option.group_member_count != null ? <Badge variant="outline">{option.group_member_count} group members</Badge> : null}
          {option.graph_reference_id ? <Badge variant="outline">Graph reference available</Badge> : null}
        </div>
        {option.warnings.length > 0 ? (
          <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
            {option.warnings.join(" ")}
          </div>
        ) : null}
      </div>
    </label>
  );
}
