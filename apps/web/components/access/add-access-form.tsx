"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Sparkles } from "lucide-react";

import { api, type GraphManagerResult, type GraphUserResult, type SuggestionItem, type UserEntitlements } from "@/lib/api";
import { EmployeeAccessOverview } from "@/components/employee-access-overview";
import { ManagerRoutingPanel } from "@/components/manager-routing-panel";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME, DEMO_MODE } from "@/lib/runtime-config";

const systems = [
  { label: "Select system", value: "" },
  { label: "Salesforce", value: "Salesforce" },
  { label: "GitHub Enterprise", value: "GitHub Enterprise" },
  { label: "Jira Cloud", value: "Jira Cloud" },
  { label: "AWS", value: "AWS" },
];

const permissions = [
  { label: "Select permission", value: "" },
  { label: "Read Only", value: "Read Only" },
  { label: "Contributor", value: "Contributor" },
  { label: "Project Admin", value: "Project Admin" },
  { label: "Approver", value: "Approver" },
];

const durations = [
  { label: "Permanent", value: "Permanent" },
  { label: "Temporary", value: "Temporary" },
];

const stepLabels = ["Find Employee", "Select Access", "Review & Submit"];

export function AddAccessForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [step, setStep] = useState(1);
  const [query, setQuery] = useState("");
  const [system, setSystem] = useState("");
  const [permission, setPermission] = useState("");
  const [duration, setDuration] = useState("Permanent");
  const [justification, setJustification] = useState("");
  const [selectedEmployee, setSelectedEmployee] = useState<GraphUserResult | null>(null);
  const [searchResults, setSearchResults] = useState<GraphUserResult[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [entitlements, setEntitlements] = useState<UserEntitlements | null>(null);
  const [entitlementsError, setEntitlementsError] = useState<string | null>(null);
  const [loadingEntitlements, setLoadingEntitlements] = useState(false);
  const [suggestions, setSuggestions] = useState<SuggestionItem[]>([]);
  const [selectedSuggestions, setSelectedSuggestions] = useState<Set<number>>(new Set());
  const [suggestionsBasedOnDb, setSuggestionsBasedOnDb] = useState(false);
  const [suggestionPopulation, setSuggestionPopulation] = useState(0);
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);
  const [resolvedManager, setResolvedManager] = useState<GraphManagerResult | null>(null);
  const [manualManager, setManualManager] = useState<GraphManagerResult | null>(null);
  const [managerQuery, setManagerQuery] = useState("");
  const [managerResults, setManagerResults] = useState<GraphUserResult[]>([]);
  const [managerLoading, setManagerLoading] = useState(false);
  const [managerError, setManagerError] = useState<string | null>(null);

  const systemOptions = system && !systems.some((option) => option.value === system) ? [...systems, { label: system, value: system }] : systems;
  const permissionOptions =
    permission && !permissions.some((option) => option.value === permission)
      ? [...permissions, { label: permission, value: permission }]
      : permissions;
  const routingManager = manualManager || resolvedManager;

  const employee = selectedEmployee
    ? {
        name: selectedEmployee.display_name,
        email: selectedEmployee.email,
        department: selectedEmployee.department || "Unknown",
        employeeType: selectedEmployee.job_title || "Directory User",
        manager: routingManager?.display_name || routingManager?.email || "IAM Operations fallback",
        jobTitle: selectedEmployee.job_title,
      }
    : {
        name: "",
        email: "",
        department: "",
        employeeType: "",
        manager: "IAM Operations fallback",
        jobTitle: null,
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
  }, [searchParams]);

  useEffect(() => {
    if (!selectedEmployee?.email) {
      setEntitlements(null);
      setEntitlementsError(null);
      setSuggestions([]);
      setSelectedSuggestions(new Set());
      setSuggestionsBasedOnDb(false);
      setSuggestionPopulation(0);
      return;
    }

    let cancelled = false;
    setLoadingEntitlements(true);
    setEntitlementsError(null);

    api
      .getUserEntitlements(selectedEmployee.email)
      .then((payload) => {
        if (!cancelled) {
          setEntitlements(payload);
        }
      })
      .catch((error: Error) => {
        if (!cancelled) {
          console.error(error);
          setEntitlements(null);
          setEntitlementsError(error.message || "Unable to load current access details.");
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

  useEffect(() => {
    if (!selectedEmployee) {
      return;
    }

    let cancelled = false;
    setLoadingSuggestions(true);
    api
      .getSuggestions(selectedEmployee.job_title || "", selectedEmployee.department || "")
      .then((payload) => {
        if (cancelled) return;
        setSuggestions(payload.suggestions);
        setSuggestionsBasedOnDb(payload.based_on_db);
        setSuggestionPopulation(payload.total_similar_employees);
        setSelectedSuggestions(new Set(payload.suggestions.slice(0, 3).map((_, index) => index)));
      })
      .catch((error: Error) => {
        if (cancelled) return;
        console.error(error);
        setSuggestions([]);
        setSelectedSuggestions(new Set());
        setSuggestionsBasedOnDb(false);
        setSuggestionPopulation(0);
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingSuggestions(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEmployee?.department, selectedEmployee?.job_title, selectedEmployee?.id]);

  const toggleSuggestion = (index: number) => {
    setSelectedSuggestions((current) => {
      const next = new Set(current);
      if (next.has(index)) {
        next.delete(index);
      } else {
        next.add(index);
      }
      return next;
    });
  };

  const advanceToBlankStepTwo = () => {
    setStep(2);
  };

  const applySelectedSuggestions = () => {
    const firstIndex = Array.from(selectedSuggestions)[0];
    const firstSuggestion = firstIndex != null ? suggestions[firstIndex] : suggestions[0];
    if (firstSuggestion) {
      setSystem(firstSuggestion.application);
      setPermission(firstSuggestion.permission_level);
    }
    setStep(2);
  };

  const submitCase = async () => {
    if (!DEFAULT_OPERATOR_EMAIL) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    try {
      setIsSubmitting(true);
      const created = await api.createCase({
        request_type: "add_access",
        employee_email: employee.email,
        employee_name: employee.name,
        employee_department: employee.department,
        employee_job_title: employee.jobTitle,
        application: system || "Salesforce",
        permission_level: permission || "Read Only",
        duration_type: duration.toLowerCase() === "temporary" ? "temporary" : "permanent",
        business_justification: justification || "Provide account visibility for business operations.",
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
        success: "access_created",
        caseNumber: created.case_number,
      });
      if (created.jira_ticket_url) {
        params.set("jiraUrl", created.jira_ticket_url);
      }
      router.push(`/cases?${params.toString()}`);
    } catch (error) {
      console.error(error);
      window.alert("Unable to create access request right now.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const matchExistingAccess = (appName: string) => {
    const needle = appName.trim().toLowerCase();
    if (!needle || !entitlements) return null;
    const pools = [...entitlements.applications, ...entitlements.infrastructure];
    return (
      pools.find((item) => (item.app || "").toLowerCase() === needle) ||
      pools.find((item) => {
        const candidate = (item.app || "").toLowerCase();
        return candidate.length > 2 && (candidate.includes(needle) || needle.includes(candidate));
      }) ||
      null
    );
  };

  const existingForSystem = matchExistingAccess(system);

  return (
    <section className="space-y-6">
      <div className="grid gap-3 md:grid-cols-3">
        {stepLabels.map((label, index) => {
          const current = index + 1;
          const active = current === step;
          const complete = current < step;

          return (
            <div
              key={label}
              className={`rounded-xl border p-4 ${
                active ? "border-[#bfe56f] bg-[#effad8]" : complete ? "border-emerald-200 bg-emerald-50" : "border-gray-200 bg-white"
              }`}
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Step {current}</p>
              <p className="mt-2 font-semibold text-slate-900">{label}</p>
            </div>
          );
        })}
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
                <Input placeholder="Search by employee name or email" value={query} onChange={(event) => setQuery(event.target.value)} />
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
                      className={`rounded-xl border p-4 text-left transition ${
                        employee.email === profile.email ? "border-[#bfe56f] bg-[#effad8]" : "border-gray-200 bg-white hover:border-[#d4ec9d]"
                      }`}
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
                    <p className="mt-1 text-sm text-slate-500">Showing the applications, infrastructure access, and licenses returned from the live Graph evidence path.</p>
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
                      {entitlements.evidence_summary.warnings.length > 0 ? (
                        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-700">
                          {entitlements.evidence_summary.warnings.join(" ")}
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

                  {!loadingSuggestions && suggestions.length > 0 ? (
                    <div className="mt-4 rounded-xl border border-[#bfe56f] bg-[#effad8] p-5">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <Sparkles className="h-4 w-4 text-[#5f9200]" />
                            <p className="font-semibold text-slate-900">AI Suggested Access</p>
                          </div>
                          <p className="mt-2 text-sm text-slate-600">Employees with similar roles typically receive these:</p>
                        </div>
                        <span
                          className={`inline-flex rounded-full px-3 py-1 text-xs font-medium ${
                            suggestionsBasedOnDb ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {suggestionsBasedOnDb ? `Based on ${suggestionPopulation} similar employees` : "Based on role defaults"}
                        </span>
                      </div>

                      <div className="mt-4 space-y-3">
                        {suggestions.map((suggestion, index) => (
                          <label
                            key={`${suggestion.application}-${suggestion.permission_level}-${index}`}
                            className="flex items-center justify-between gap-3 rounded-xl border border-[#d4ec9d] bg-white px-4 py-3"
                          >
                            <div className="flex items-center gap-3">
                              <Checkbox checked={selectedSuggestions.has(index)} onChange={() => toggleSuggestion(index)} />
                              <div>
                                <p className="flex flex-wrap items-center gap-2 font-medium text-slate-900">
                                  <span>
                                    {suggestion.application} — {suggestion.permission_level}
                                  </span>
                                  {matchExistingAccess(suggestion.application) ? (
                                    <span className="rounded-full border border-amber-300 bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                                      Already has
                                    </span>
                                  ) : null}
                                </p>
                                <div className="mt-1 flex items-center gap-2 text-xs">
                                  <span
                                    className={`h-2 w-2 rounded-full ${
                                      suggestion.confidence === "high"
                                        ? "bg-emerald-500"
                                        : suggestion.confidence === "medium"
                                          ? "bg-amber-500"
                                          : "bg-slate-400"
                                    }`}
                                  />
                                  <span className="capitalize text-slate-500">{suggestion.confidence} confidence</span>
                                </div>
                              </div>
                            </div>
                            <span className="text-sm text-slate-500">{suggestion.frequency_pct}% of similar roles</span>
                          </label>
                        ))}
                      </div>

                      <div className="mt-4 flex flex-wrap gap-3">
                        <Button disabled={selectedSuggestions.size === 0} onClick={applySelectedSuggestions}>
                          Add Selected to Request
                        </Button>
                        <Button variant="ghost" onClick={advanceToBlankStepTwo}>
                          Skip
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}

          {step === 2 ? (
            <div className="space-y-4">
              {existingForSystem ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                  <span className="font-semibold">Possible duplicate:</span> {employee.name || "This user"} already has{" "}
                  <span className="font-medium">{existingForSystem.app}</span>
                  {existingForSystem.level ? ` (${existingForSystem.level})` : ""}
                  {existingForSystem.source ? ` via ${existingForSystem.source}` : ""}. Confirm you need an additional/elevated grant before submitting.
                </div>
              ) : null}
              <div className="grid gap-4 md:grid-cols-2">
                <Select defaultValue="" onChange={(event) => setSystem(event.target.value)} options={systemOptions} value={system} />
                <Select defaultValue="" onChange={(event) => setPermission(event.target.value)} options={permissionOptions} value={permission} />
                <Select onChange={(event) => setDuration(event.target.value)} options={durations} value={duration} />
                <div className="md:col-span-2">
                  <Textarea
                    placeholder="Business justification"
                    value={justification}
                    onChange={(event) => setJustification(event.target.value)}
                  />
                </div>
              </div>
            </div>
          ) : null}

          {step === 3 ? (
            <div className="space-y-4">
              {existingForSystem ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                  <span className="font-semibold">Possible duplicate:</span> {employee.name || "This user"} already has{" "}
                  <span className="font-medium">{existingForSystem.app}</span>
                  {existingForSystem.level ? ` (${existingForSystem.level})` : ""}. Submit only if this is a deliberate additional or elevated grant.
                </div>
              ) : null}
              <div className="rounded-xl border border-gray-200 bg-slate-50 p-5">
                <p className="font-semibold text-slate-900">{employee.name}</p>
                <div className="mt-4 grid gap-3 md:grid-cols-2">
                  <Summary label="System" value={system || "Salesforce"} />
                  <Summary label="Permission Level" value={permission || "Read Only"} />
                  <Summary label="Duration" value={duration} />
                  <Summary label="Manager" value={employee.manager} />
                </div>
                <div className="mt-4">
                  <p className="text-sm font-medium text-slate-500">Business Justification</p>
                  <p className="mt-1 text-sm text-slate-700">{justification || "Provide account visibility for business operations."}</p>
                </div>
              </div>
            </div>
          ) : null}

          <div className="flex flex-wrap justify-between gap-3">
            <Button disabled={step === 1} variant="outline" onClick={() => setStep((value) => Math.max(1, value - 1))}>
              Back
            </Button>
            {step < 3 ? (
              <Button disabled={step === 1 && !selectedEmployee} onClick={() => setStep((value) => Math.min(3, value + 1))}>
                Continue
              </Button>
            ) : (
              <Button disabled={isSubmitting} onClick={() => void submitCase()}>
                {isSubmitting ? "Submitting..." : "Submit"}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </section>
  );
}

function Summary({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-900">{value}</p>
    </div>
  );
}
