"use client";

import type { ReactNode } from "react";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  FileUp,
  LoaderCircle,
  Mail,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

import {
  api,
  formatCurrency,
  formatDateTime,
  formatRelativeTime,
  type AccessTemplateInsight,
  type CaseRecord,
  type GraphManagerResult,
  type GraphUserResult,
  type LicenceInfo,
  type SuggestionItem,
  type UserCostOptimization,
  type UserEntitlements,
  type WorkflowDocumentExtraction,
  type WorkflowReviewSummary,
  type WorkflowType,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ManagerRoutingPanel } from "@/components/manager-routing-panel";
import { ASSISTANT_ENABLED, DEFAULT_UPN_DOMAIN } from "@/lib/runtime-config";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME } from "@/lib/runtime-config";
import { cn } from "@/lib/utils";

// Temporary until Entra SSO session is enforced.
const OPERATOR_EMAIL = DEFAULT_OPERATOR_EMAIL;
const OPERATOR_NAME = DEFAULT_OPERATOR_NAME || DEFAULT_OPERATOR_EMAIL || "Operator";

const ACCESS_CATALOG = [
  "Microsoft 365 E3",
  "Microsoft 365 E5",
  "Salesforce",
  "GitHub Enterprise",
  "Jira Cloud",
  "Slack",
  "Zoom",
  "Adobe Creative Cloud",
  "Microsoft Teams",
  "SharePoint",
  "OneDrive",
  "AWS",
  "Workday",
  "NetSuite",
  "Confluence",
];

const LOCAL_BUNDLES: Record<string, string[]> = {
  "Microsoft 365 E3": ["Microsoft Teams", "SharePoint", "OneDrive"],
  "Microsoft 365 E5": ["Microsoft Teams", "SharePoint", "OneDrive"],
};

const BUSINESS_UNITS = [
  "Academic",
  "Research",
  "Operations",
  "IT",
  "Student Affairs",
  "Finance",
  "People & Culture",
];

const DIVISION_OPTIONS: Record<string, string[]> = {
  Academic: ["Faculty", "Programs", "Executive Education"],
  Research: ["AI Research", "Applied Research", "Research Operations"],
  Operations: ["General Operations", "Facilities", "Administration"],
  IT: ["Infrastructure", "Business Applications", "Security"],
  "Student Affairs": ["Admissions", "Student Success", "Career Services"],
  Finance: ["Accounting", "Procurement", "Planning"],
  "People & Culture": ["HR Operations", "Talent Acquisition", "Employee Experience"],
};

const ALL_DIVISION_OPTIONS = Array.from(new Set(Object.values(DIVISION_OPTIONS).flat()));

type WorkflowPayload = {
  full_name?: string;
  employee_name?: string;
  employee_email?: string;
  employee_type?: string;
  business_unit?: string;
  division?: string;
  personal_email?: string;
  phone?: string;
  job_title?: string;
  department?: string;
  manager_name?: string;
  manager_email?: string;
  manager?: { display_name?: string; email?: string };
  manager_confirmed?: boolean;
  start_date?: string;
  office_location?: string;
  upn_preview?: string;
  requested_access?: string[];
  copied_from_name?: string;
  copied_from_email?: string;
  last_working_day?: string;
  offboarding_reason?: string;
  handover_name?: string;
  handover_email?: string;
  asset_received?: boolean;
  security_clearance_done?: boolean;
  no_dues_pending?: boolean;
  notes?: string;
  revocation_items?: string[];
  extracted_apps?: string[];
};

type ResumeChoiceState = "menu" | "resume";

type StepOneConflicts = {
  directoryMatches: GraphUserResult[];
  existingCases: CaseRecord[];
};

function normalizeList(values: string[]) {
  const seen = new Set<string>();
  const next: string[] = [];
  for (const value of values) {
    const trimmed = value.trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    next.push(trimmed);
  }
  return next;
}

function normalizeOnboardingAccess(values: string[]) {
  const base = normalizeList(values);
  const selectedBundles = base.filter((item) => LOCAL_BUNDLES[item]);
  const covered = new Set(selectedBundles.flatMap((bundle) => LOCAL_BUNDLES[bundle]));
  return base.filter((item) => !covered.has(item) || selectedBundles.includes(item));
}

function onboardingSteps() {
  return ["Person Details", "Role & Team", "Access & Licences", "Review & Submit"];
}

function offboardingSteps() {
  return ["Find Employee", "Exit Details", "Revocation Checklist", "Review & Submit"];
}

function slugifyName(value: string) {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ".")
    .replace(/^\.+|\.+$/g, "");
}

function buildUpnPreview(payload: WorkflowPayload) {
  const source = payload.full_name || payload.employee_name || "";
  const slug = slugifyName(source);
  return slug ? `${slug}@${DEFAULT_UPN_DOMAIN}` : `name@${DEFAULT_UPN_DOMAIN}`;
}

function summarizeSelection(items: string[], previewCount = 5) {
  if (!items.length) return "None";
  if (items.length <= previewCount) return items.join(", ");
  return `${items.slice(0, previewCount).join(", ")} + ${items.length - previewCount} more`;
}

function summarizeChecklist(payload: WorkflowPayload) {
  const completed = [
    payload.asset_received ? "Assets received" : null,
    payload.security_clearance_done ? "Security clearance done" : null,
    payload.no_dues_pending ? "No dues pending" : null,
  ].filter(Boolean) as string[];
  return completed.length ? completed.join(", ") : "No operational checklist items marked";
}

function looksLikeEmail(value: string | undefined) {
  if (!value) return false;
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

function resolveDivisionOptions(businessUnit: string | undefined, selectedDivision: string | undefined) {
  const baseOptions = businessUnit ? DIVISION_OPTIONS[businessUnit] || ALL_DIVISION_OPTIONS : [];
  const nextOptions = [...baseOptions];
  if (selectedDivision && !nextOptions.includes(selectedDivision)) {
    nextOptions.unshift(selectedDivision);
  }
  return nextOptions.map((item) => ({ label: item, value: item }));
}

function humanizeWorkflowError(error: unknown, workflowType: WorkflowType, action: "save" | "submit" | "extract") {
  const raw = error instanceof Error ? error.message : "Unknown error";
  if (raw === "Failed to fetch" || raw.toLowerCase().includes("failed to fetch")) {
    if (action === "extract") {
      return "Unable to reach the document extraction service right now. Check that the API is running, then try the upload again.";
    }
    if (action === "submit") {
      return `Unable to submit this ${workflowType} workflow right now. Check that the API is reachable, then retry.`;
    }
    return `Unable to save the ${workflowType} draft right now. Check that the API is reachable, then retry.`;
  }
  return raw;
}

function accessCount(entitlements: UserEntitlements | null) {
  if (!entitlements) return 0;
  return entitlements.applications.length + entitlements.infrastructure.length;
}

function buildRevocationCandidates(entitlements: UserEntitlements | null) {
  if (!entitlements) return [];
  const apps = entitlements.applications.map((item) => item.app);
  const infra = entitlements.infrastructure.map((item) => item.app);
  const licenses = entitlements.licenses.map((item) => item.app);
  const devices =
    entitlements.evidence_summary.registered_device_count + entitlements.evidence_summary.owned_device_count > 0
      ? [`Devices (${entitlements.evidence_summary.registered_device_count + entitlements.evidence_summary.owned_device_count})`]
      : [];
  return normalizeList([...apps, ...infra, ...licenses, ...devices]);
}

function emptyPayloadFor(workflowType: WorkflowType, seed?: Partial<WorkflowPayload>) {
  if (workflowType === "onboarding") {
    return {
      full_name: "",
      employee_type: "",
      business_unit: "",
      division: "",
      personal_email: "",
      phone: "",
      job_title: "",
      department: "",
      manager_name: "",
      manager_email: "",
      manager_confirmed: false,
      start_date: "",
      office_location: "",
      upn_preview: "",
      requested_access: [],
      ...seed,
    } satisfies WorkflowPayload;
  }

  return {
    employee_name: "",
    employee_email: "",
    department: "",
    job_title: "",
    phone: "",
    office_location: "",
    last_working_day: "",
    offboarding_reason: "",
    handover_name: "",
    handover_email: "",
    asset_received: false,
    security_clearance_done: false,
    no_dues_pending: false,
    notes: "",
    revocation_items: [],
    ...seed,
  } satisfies WorkflowPayload;
}

function payloadFromDraftCase(caseRecord: CaseRecord): WorkflowPayload {
  const payload = (caseRecord.draft_payload || caseRecord.workflow_payload_json || {}) as WorkflowPayload;
  return {
    ...payload,
    upn_preview:
      caseRecord.workflow_type === "onboarding"
        ? payload.upn_preview || buildUpnPreview(payload)
        : payload.upn_preview,
  };
}

function employeeIdentityFromPayload(workflowType: WorkflowType, payload: WorkflowPayload) {
  if (workflowType === "onboarding") {
    return {
      employeeName: payload.full_name || "",
      employeeEmail: payload.personal_email || "",
      department: payload.department || payload.business_unit || null,
      jobTitle: payload.job_title || payload.employee_type || null,
    };
  }

  return {
    employeeName: payload.employee_name || "",
    employeeEmail: payload.employee_email || "",
    department: payload.department || null,
    jobTitle: payload.job_title || null,
  };
}

function requestedAccessFor(workflowType: WorkflowType, payload: WorkflowPayload) {
  return workflowType === "onboarding"
    ? normalizeOnboardingAccess(payload.requested_access || [])
    : normalizeList(payload.revocation_items || []);
}

function withDocumentPayload(payload: WorkflowPayload, documentExtraction: WorkflowDocumentExtraction | null) {
  if (!documentExtraction) return payload;
  return {
    ...payload,
    _uploaded_document_name: documentExtraction.filename,
    _uploaded_document_text: documentExtraction.extracted_text,
    _extracted_fields_json: documentExtraction.extracted_fields,
  } as WorkflowPayload;
}

function workflowSeedFromSearchParams(searchParams: ReturnType<typeof useSearchParams>) {
  const name = searchParams.get("name") || searchParams.get("employee_name");
  const email = searchParams.get("email") || searchParams.get("employee_email");
  const role = searchParams.get("role") || searchParams.get("job_title");
  const department = searchParams.get("department");
  const manager = searchParams.get("manager");
  const conversationId = searchParams.get("conversation_id");
  const sessionId = searchParams.get("session_id");
  const draftId = searchParams.get("draft_id");

  return {
    hasExplicitIntent: Boolean(name || email || role || department || manager || draftId),
    name,
    email,
    role,
    department,
    manager,
    conversationId,
    sessionId,
    draftId,
  };
}

export function WorkflowWorkspace({ workflowType }: { workflowType: WorkflowType }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const steps = workflowType === "onboarding" ? onboardingSteps() : offboardingSteps();
  const seed = workflowSeedFromSearchParams(searchParams);

  const [bootstrapping, setBootstrapping] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [view, setView] = useState<"chooser" | "wizard">("chooser");
  const [resumeChoiceState, setResumeChoiceState] = useState<ResumeChoiceState>("menu");
  const [resumeDrafts, setResumeDrafts] = useState<CaseRecord[]>([]);
  const [loadingResumeDrafts, setLoadingResumeDrafts] = useState(false);

  const [options, setOptions] = useState<{
    departments: string[];
    office_locations: string[];
    employee_types: string[];
    offboarding_reasons: string[];
  }>({
    departments: [],
    office_locations: [],
    employee_types: [],
    offboarding_reasons: [],
  });

  const [draftCase, setDraftCase] = useState<CaseRecord | null>(null);
  const [payload, setPayload] = useState<WorkflowPayload>(emptyPayloadFor(workflowType));
  const [currentStep, setCurrentStep] = useState(1);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [submittedCase, setSubmittedCase] = useState<string | null>(null);
  const [submittedCaseJiraKey, setSubmittedCaseJiraKey] = useState<string | null>(null);
  const [submittedCaseJiraUrl, setSubmittedCaseJiraUrl] = useState<string | null>(null);

  const [stepOneChecksLoading, setStepOneChecksLoading] = useState(false);
  const [stepOneConflicts, setStepOneConflicts] = useState<StepOneConflicts | null>(null);
  const [duplicateMatches, setDuplicateMatches] = useState<GraphUserResult[]>([]);
  const [managerQuery, setManagerQuery] = useState("");
  const [managerResults, setManagerResults] = useState<GraphUserResult[]>([]);
  const [managerLoading, setManagerLoading] = useState(false);
  const [copyQuery, setCopyQuery] = useState("");
  const [copyResults, setCopyResults] = useState<GraphUserResult[]>([]);
  const [copyLoading, setCopyLoading] = useState(false);
  const [copySourceEntitlements, setCopySourceEntitlements] = useState<UserEntitlements | null>(null);
  const [templateInsight, setTemplateInsight] = useState<AccessTemplateInsight | null>(null);
  const [templateInsightLoading, setTemplateInsightLoading] = useState(false);
  const [workflowEntitlements, setWorkflowEntitlements] = useState<UserEntitlements | null>(null);
  const [workflowCostOptimization, setWorkflowCostOptimization] = useState<UserCostOptimization | null>(null);
  const [workflowUser, setWorkflowUser] = useState<GraphUserResult | null>(null);
  const [employeeLookupValue, setEmployeeLookupValue] = useState("");
  const [entitlementsLoading, setEntitlementsLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<SuggestionItem[]>([]);
  const [suggestionsLoading, setSuggestionsLoading] = useState(false);
  const [reviewSummary, setReviewSummary] = useState<WorkflowReviewSummary | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [licenceInfo, setLicenceInfo] = useState<Record<string, LicenceInfo>>({});
  const [documentExtraction, setDocumentExtraction] = useState<WorkflowDocumentExtraction | null>(null);
  const [uploadingDocument, setUploadingDocument] = useState(false);
  const [submitState, setSubmitState] = useState<{ loading: boolean; error: string | null }>({ loading: false, error: null });
  const seedAppliedRef = useRef(false);

  const selectedAccess = useMemo(() => requestedAccessFor(workflowType, payload), [payload, workflowType]);

  const monthlyCost = useMemo(
    () =>
      Object.values(licenceInfo)
        .filter((item) => selectedAccess.includes(item.name))
        .reduce((sum, item) => sum + (item.cost_per_user_month || 0), 0),
    [licenceInfo, selectedAccess],
  );

  const stepCompletion = useMemo(() => {
    if (workflowType === "onboarding") {
      return {
        1: Boolean(
          payload.full_name
            && payload.employee_type
            && payload.business_unit
            && payload.division
            && looksLikeEmail(payload.personal_email),
        ),
        2: Boolean(payload.job_title && payload.department && payload.manager_confirmed && payload.start_date),
        3: selectedAccess.length > 0,
      } as const;
    }

    return {
      1: Boolean(payload.employee_name && payload.employee_email),
      2: Boolean(payload.last_working_day && payload.offboarding_reason),
      3: selectedAccess.length > 0,
    } as const;
  }, [payload, selectedAccess.length, workflowType]);

  const maxUnlockedStep = useMemo(() => {
    if (!stepCompletion[1]) return 1;
    if (!stepCompletion[2]) return 2;
    if (!stepCompletion[3]) return 3;
    return 4;
  }, [stepCompletion]);

  const updatePayload = (patch: Partial<WorkflowPayload>) => {
    setPayload((current) => {
      const next = { ...current, ...patch };
      if (workflowType === "onboarding") {
        next.upn_preview = buildUpnPreview(next);
      }
      return next;
    });
  };

  const resetTransientState = () => {
    setDuplicateMatches([]);
    setStepOneConflicts(null);
    setManagerResults([]);
    setCopyResults([]);
    setCopySourceEntitlements(null);
    setTemplateInsight(null);
    setWorkflowEntitlements(null);
    setWorkflowCostOptimization(null);
    setWorkflowUser(null);
    setReviewSummary(null);
    setDocumentExtraction(null);
    setSubmittedCase(null);
    setSaveError(null);
    setSubmitState({ loading: false, error: null });
  };

  const loadResumeDrafts = async () => {
    setLoadingResumeDrafts(true);
    try {
      const drafts = await api.getCases({
        status: "draft",
        requester: OPERATOR_EMAIL,
        workflow_type: workflowType,
      });
      setResumeDrafts(drafts);
    } catch (error) {
      console.error(error);
      setResumeDrafts([]);
      throw error;
    } finally {
      setLoadingResumeDrafts(false);
    }
  };

  const hydrateFromCase = (caseRecord: CaseRecord) => {
    const nextPayload = payloadFromDraftCase(caseRecord);
    setDraftCase(caseRecord);
    setPayload(nextPayload);
    setCurrentStep(caseRecord.current_step || 1);
    setEmployeeLookupValue(caseRecord.employee_email || caseRecord.employee_name || "");
    setSubmittedCase(caseRecord.status === "draft" ? null : caseRecord.case_number);
    if (caseRecord.draft_payload?._uploaded_document_name || caseRecord.draft_payload?._extracted_fields_json) {
      setDocumentExtraction({
        success: true,
        filename: String(caseRecord.draft_payload._uploaded_document_name || "uploaded-document"),
        extracted_text: typeof caseRecord.draft_payload._uploaded_document_text === "string" ? caseRecord.draft_payload._uploaded_document_text : null,
        extracted_fields: (caseRecord.draft_payload._extracted_fields_json as Record<string, unknown>) || {},
        detected_apps: Array.isArray((caseRecord.draft_payload._extracted_fields_json as Record<string, unknown> | undefined)?.extracted_apps)
          ? (((caseRecord.draft_payload._extracted_fields_json as Record<string, unknown>).extracted_apps as unknown[]) || []).map((item) => String(item))
          : [],
        warnings: [],
        error: null,
      });
    } else {
      setDocumentExtraction(null);
    }
    setView("wizard");
    setResumeChoiceState("menu");
    setSaveState("saved");
    setSaveError(null);
  };

  const startFreshWizard = (seedPatch?: Partial<WorkflowPayload>) => {
    resetTransientState();
    setDraftCase(null);
    setPayload(emptyPayloadFor(workflowType, seedPatch));
    setCurrentStep(1);
    setView("wizard");
    setResumeChoiceState("menu");
    setSaveState("idle");
  };

  useEffect(() => {
    let cancelled = false;

    const bootstrap = async () => {
      try {
        setBootstrapping(true);
        setBootError(null);
        const optionPayload = await api.getWorkflowOptions();
        if (cancelled) return;
        setOptions({
          departments: optionPayload.departments,
          office_locations: optionPayload.office_locations,
          employee_types: optionPayload.employee_types.length ? optionPayload.employee_types : optionPayload.onboarding_employee_types,
          offboarding_reasons: optionPayload.offboarding_reasons,
        });

        if (seed.hasExplicitIntent && !seedAppliedRef.current) {
          seedAppliedRef.current = true;
          if (seed.draftId) {
            try {
              const draftRows = await api.getCases({
                status: "draft",
                requester: OPERATOR_EMAIL,
                workflow_type: workflowType,
              });
              const matchingDraft = draftRows.find((item) => item.case_number === seed.draftId);
              if (!cancelled && matchingDraft) {
                hydrateFromCase(matchingDraft);
                return;
              }
            } catch (error) {
              console.error(error);
            }
          }

          const seededPayload =
            workflowType === "onboarding"
              ? emptyPayloadFor(workflowType, {
                  full_name: seed.name || "",
                  personal_email: seed.email || "",
                  job_title: seed.role || "",
                  department: seed.department || "",
                  manager_name: seed.manager || "",
                })
              : emptyPayloadFor(workflowType, {
                  employee_name: seed.name || "",
                  employee_email: seed.email || "",
                  department: seed.department || "",
                  job_title: seed.role || "",
                });
          if (!cancelled) {
            startFreshWizard(seededPayload);
          }
          return;
        }

        if (!cancelled) {
          setView("chooser");
          setResumeChoiceState("menu");
          setPayload(emptyPayloadFor(workflowType));
          setCurrentStep(1);
        }
      } catch (error) {
        if (!cancelled) {
          setBootError(error instanceof Error ? error.message : "Unable to load this workflow right now.");
        }
      } finally {
        if (!cancelled) {
          setBootstrapping(false);
        }
      }
    };

    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [seed.department, seed.draftId, seed.email, seed.hasExplicitIntent, seed.manager, seed.name, seed.role, workflowType]);

  useEffect(() => {
    if (workflowType !== "onboarding") return;
    if (!payload.job_title || !payload.department || !payload.business_unit) {
      setTemplateInsight(null);
      return;
    }

    let cancelled = false;
    setTemplateInsightLoading(true);
    api
      .getAccessTemplateInsight({
        department: payload.department,
        businessUnit: payload.business_unit,
        role: payload.job_title,
      })
      .then((result) => {
        if (!cancelled) {
          const hasInsight =
            result.license_apps.length > 0 ||
            result.additional_access.length > 0 ||
            result.security_groups.length > 0 ||
            Boolean(result.notes);
          setTemplateInsight(hasInsight ? result : null);
        }
      })
      .catch((error) => {
        console.error(error);
        if (!cancelled) {
          setTemplateInsight(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setTemplateInsightLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [payload.business_unit, payload.department, payload.job_title, workflowType]);

  useEffect(() => {
    if (workflowType !== "onboarding") return;
    const role = (payload.job_title || "").trim();
    const department = (payload.department || "").trim();
    if (!role && !department) {
      setSuggestions([]);
      return;
    }

    let cancelled = false;
    setSuggestionsLoading(true);
    api
      .getSuggestions(role, department)
      .then((result) => {
        if (!cancelled) {
          setSuggestions(result.suggestions);
        }
      })
      .catch((error) => {
        console.error(error);
        if (!cancelled) {
          setSuggestions([]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setSuggestionsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [payload.department, payload.job_title, workflowType]);

  useEffect(() => {
    if (workflowType !== "offboarding" || view !== "wizard") return;
    if (!payload.employee_email) return;
    if (workflowUser?.email === payload.employee_email) return;
    void loadSelectedEmployee(payload.employee_email);
  }, [payload.employee_email, view, workflowType, workflowUser?.email]);

  useEffect(() => {
    const lookupTargets = selectedAccess.filter((item) => item.toLowerCase().includes("microsoft 365"));
    const missing = lookupTargets.filter((item) => !licenceInfo[item]);
    if (!missing.length) return;

    void Promise.all(missing.map((name) => api.getWorkflowLicenceInfo(name).catch(() => null))).then((results) => {
      const next: Record<string, LicenceInfo> = {};
      for (const result of results) {
        if (result) {
          next[result.name] = result;
        }
      }
      if (Object.keys(next).length) {
        setLicenceInfo((current) => ({ ...current, ...next }));
      }
    });
  }, [licenceInfo, selectedAccess]);

  const persistDraft = async (nextPayload: WorkflowPayload, nextStep: number, overrides?: Partial<CaseRecord>) => {
    const identity = employeeIdentityFromPayload(workflowType, nextPayload);
    const normalizedSelectedAccess = requestedAccessFor(workflowType, nextPayload);
    const normalizedPayload: WorkflowPayload = {
      ...withDocumentPayload(nextPayload, documentExtraction),
      requested_access: workflowType === "onboarding" ? normalizedSelectedAccess : nextPayload.requested_access,
      revocation_items: workflowType === "offboarding" ? normalizedSelectedAccess : nextPayload.revocation_items,
    };
    const selectedApproverEmail =
      normalizedPayload.manager?.email ||
      normalizedPayload.manager_email ||
      (workflowType === "offboarding" ? normalizedPayload.handover_email : "");
    const selectedApproverName =
      normalizedPayload.manager?.display_name ||
      normalizedPayload.manager_name ||
      (workflowType === "offboarding" ? normalizedPayload.handover_name : "");

    setSaveState("saving");
    setSaveError(null);
    try {
      if (!draftCase) {
        const created = await api.createCase({
          request_type: workflowType === "onboarding" ? "add_access" : "remove_access",
          status: "draft",
          workflow_type: workflowType,
          draft_payload: normalizedPayload,
          current_step: nextStep,
          employee_email: identity.employeeEmail,
          employee_name: identity.employeeName,
          employee_department: identity.department,
          employee_job_title: identity.jobTitle,
          requested_by_email: OPERATOR_EMAIL,
          requested_by_name: OPERATOR_NAME,
          assigned_to_email: selectedApproverEmail || undefined,
          assigned_to_name: selectedApproverName || undefined,
          priority: workflowType === "offboarding" ? "critical" : "medium",
        });
        setDraftCase(created);
        setSaveState("saved");
        return created;
      }

      const updated = await api.patchCase(draftCase.case_number, {
        status: "draft",
        current_step: nextStep,
        draft_payload: normalizedPayload,
        employee_email: identity.employeeEmail,
        employee_name: identity.employeeName,
        employee_department: identity.department,
        employee_job_title: identity.jobTitle,
        assigned_to_email: selectedApproverEmail || null,
        assigned_to_name: selectedApproverName || null,
        priority: overrides?.priority || draftCase.priority,
      });
      setDraftCase(updated);
      setSaveState("saved");
      return updated;
    } catch (error) {
      const message = humanizeWorkflowError(error, workflowType, "save");
      setSaveState("idle");
      setSaveError(message);
      throw new Error(message);
    }
  };

  const loadReviewSummary = async (nextPayload: WorkflowPayload) => {
    setReviewLoading(true);
    try {
      const summary = await api.getWorkflowReviewSummary({
        workflow_type: workflowType,
        payload_json: {
          ...nextPayload,
          requested_access: workflowType === "onboarding" ? requestedAccessFor(workflowType, nextPayload) : undefined,
          revocation_items: workflowType === "offboarding" ? requestedAccessFor(workflowType, nextPayload) : undefined,
        },
      });
      setReviewSummary(summary);
      return summary;
    } catch (error) {
      console.error(error);
      setReviewSummary(null);
      return null;
    } finally {
      setReviewLoading(false);
    }
  };

  const runOnboardingConflictChecks = async () => {
    if (!payload.full_name || !payload.personal_email) return { directoryMatches: [], existingCases: [] };

    setStepOneChecksLoading(true);
    try {
      const [directoryMatches, existingCases] = await Promise.all([
        api.searchUser(payload.personal_email).catch(() => [] as GraphUserResult[]),
        api.getCases({
          status: "draft,pending,in_review",
          workflow_type: "onboarding",
          employee_email: payload.personal_email,
        }).catch(() => [] as CaseRecord[]),
      ]);

      const filteredCases = existingCases.filter((item) => item.case_number !== draftCase?.case_number);
      const nextConflicts = { directoryMatches, existingCases: filteredCases };
      setDuplicateMatches(directoryMatches);
      setStepOneConflicts(nextConflicts);
      return nextConflicts;
    } finally {
      setStepOneChecksLoading(false);
    }
  };

  const searchManagers = async () => {
    if (!managerQuery.trim()) return;
    setManagerLoading(true);
    try {
      const results = await api.searchUser(managerQuery.trim());
      setManagerResults(results);
    } catch (error) {
      console.error(error);
      setManagerResults([]);
    } finally {
      setManagerLoading(false);
    }
  };

  const confirmManager = async (person: GraphUserResult) => {
    const nextPayload: WorkflowPayload = {
      ...payload,
      manager_name: person.display_name,
      manager_email: person.email,
      manager: { display_name: person.display_name, email: person.email },
      manager_confirmed: true,
    };
    if (workflowType === "onboarding") {
      nextPayload.upn_preview = buildUpnPreview(nextPayload);
    }
    setPayload(nextPayload);
    setManagerQuery(person.display_name);
    if (draftCase) {
      await persistDraft(nextPayload, currentStep);
    }
  };

  const searchCopySource = async () => {
    if (!copyQuery.trim()) return;
    setCopyLoading(true);
    try {
      const results = await api.searchUser(copyQuery.trim());
      setCopyResults(results);
    } catch (error) {
      console.error(error);
      setCopyResults([]);
    } finally {
      setCopyLoading(false);
    }
  };

  const applyCopySource = async (user: GraphUserResult) => {
    setCopyLoading(true);
    try {
      const entitlements = await api.getUserEntitlements(user.email);
      setCopySourceEntitlements(entitlements);
      const nextPayload = {
        ...payload,
        copied_from_name: user.display_name,
        copied_from_email: user.email,
        requested_access: normalizeOnboardingAccess([
          ...(payload.requested_access || []),
          ...entitlements.applications.map((item) => item.app),
          ...entitlements.licenses.map((item) => item.app),
        ]),
      };
      setPayload(nextPayload);
      if (draftCase) {
        await persistDraft(nextPayload, currentStep);
      }
    } catch (error) {
      console.error(error);
    } finally {
      setCopyLoading(false);
    }
  };

  const loadSelectedEmployee = async (query: string) => {
    if (!query.trim()) return;
    setEntitlementsLoading(true);
    try {
      const users = await api.searchUser(query.trim());
      const user = users[0];
      if (!user) {
        setWorkflowUser(null);
        setWorkflowEntitlements(null);
        setWorkflowCostOptimization(null);
        return;
      }

      const [entitlements, costOptimization] = await Promise.all([
        api.getUserEntitlements(user.email),
        api.getUserCostOptimization(user.email).catch(() => null),
      ]);

      const candidates = buildRevocationCandidates(entitlements);
      const nextPayload = {
        ...payload,
        employee_name: user.display_name,
        employee_email: user.email,
        department: user.department || "",
        job_title: user.job_title || "",
        office_location: user.office_location || "",
        phone: user.phone || "",
        revocation_items: candidates,
      };

      setWorkflowUser(user);
      setWorkflowEntitlements(entitlements);
      setWorkflowCostOptimization(costOptimization);
      setPayload(nextPayload);
      setEmployeeLookupValue(user.email);
    } catch (error) {
      console.error(error);
      setWorkflowUser(null);
      setWorkflowEntitlements(null);
      setWorkflowCostOptimization(null);
    } finally {
      setEntitlementsLoading(false);
    }
  };

  const handleDocumentUpload = async (file: File | null) => {
    if (!file) return;
    setUploadingDocument(true);
    try {
      const result = await api.extractWorkflowDocument(file);
      setDocumentExtraction(result);
      if (!result.success) return;

      const nextPatch: Partial<WorkflowPayload> = {};
      for (const [key, value] of Object.entries(result.extracted_fields || {})) {
        if (value == null || value === "") continue;
        if (key === "extracted_apps" && Array.isArray(value)) {
          const values = value.map((item) => String(item));
          nextPatch.requested_access = normalizeOnboardingAccess([...(payload.requested_access || []), ...values]);
          nextPatch.extracted_apps = values;
          continue;
        }
        if (!(payload as Record<string, unknown>)[key]) {
          (nextPatch as Record<string, unknown>)[key] = value;
        }
      }

      const nextPayload = { ...payload, ...nextPatch };
      if (workflowType === "onboarding") {
        nextPayload.upn_preview = buildUpnPreview(nextPayload);
      }
      setPayload(nextPayload);
      if (draftCase) {
        await persistDraft(nextPayload, currentStep);
      }
    } catch (error) {
      console.error(error);
      setDocumentExtraction({
        success: false,
        filename: file.name,
        extracted_text: null,
        extracted_fields: {},
        detected_apps: [],
        warnings: [],
        error: humanizeWorkflowError(error, workflowType, "extract"),
      });
    } finally {
      setUploadingDocument(false);
    }
  };

  const applyTemplateInsight = async () => {
    if (!templateInsight) return;
    const nextPayload = {
      ...payload,
      requested_access: normalizeOnboardingAccess([
        ...(payload.requested_access || []),
        ...templateInsight.license_apps,
        ...templateInsight.additional_access,
      ]),
    };
    setPayload(nextPayload);
    if (draftCase) {
      await persistDraft(nextPayload, currentStep);
    }
  };

  const clearCurrentWizard = async () => {
    if (!window.confirm("Clear the current workflow form and start over?")) return;
    startFreshWizard();
  };

  const goToResumeList = async () => {
    try {
      await loadResumeDrafts();
      setResumeChoiceState("resume");
    } catch (error) {
      setBootError(error instanceof Error ? error.message : "Unable to load draft list.");
    }
  };

  const handleContinueAnywayFromStepOne = async () => {
    await persistDraft(payload, 2);
    setCurrentStep(2);
    setStepOneConflicts(null);
  };

  const handleNext = async () => {
    if (currentStep === 1 && workflowType === "onboarding") {
      if (!stepCompletion[1]) return;
      const conflicts = await runOnboardingConflictChecks();
      if (conflicts.directoryMatches.length || conflicts.existingCases.length) {
        return;
      }
      await persistDraft(payload, 2);
      setCurrentStep(2);
      return;
    }

    if (currentStep === 1 && workflowType === "offboarding") {
      if (!stepCompletion[1]) return;
      await persistDraft(payload, 2);
      setCurrentStep(2);
      return;
    }

    if (currentStep === 2) {
      if (!stepCompletion[2]) return;
      await persistDraft(payload, 3);
      setCurrentStep(3);
      return;
    }

    if (currentStep === 3) {
      if (!stepCompletion[3]) return;
      await persistDraft(payload, 4);
      setCurrentStep(4);
      await loadReviewSummary(payload);
    }
  };

  const handleBack = async () => {
    if (currentStep === 1) return;
    const nextStep = Math.max(1, currentStep - 1);
    if (draftCase) {
      await persistDraft(payload, nextStep);
    }
    setCurrentStep(nextStep);
  };

  const handleStepNavigation = async (stepNumber: number) => {
    if (stepNumber === currentStep) return;
    if (stepNumber < currentStep) {
      if (draftCase) {
        await persistDraft(payload, stepNumber);
      }
      setCurrentStep(stepNumber);
      return;
    }

    if (stepNumber <= maxUnlockedStep) {
      if (draftCase) {
        await persistDraft(payload, stepNumber);
      }
      setCurrentStep(stepNumber);
      if (stepNumber === 4) {
        await loadReviewSummary(payload);
      }
    }
  };

  const handleSubmit = async () => {
    setSubmitState({ loading: true, error: null });
    try {
      let activeCase = draftCase;
      if (!activeCase) {
        activeCase = await persistDraft(payload, 4);
      } else {
        activeCase = await persistDraft(payload, 4);
      }

      const submitted = await api.submitWorkflowDraft(activeCase.case_number);
      if (!submitted.success) {
        throw new Error(submitted.error || "Workflow submission failed.");
      }

      const submittedCaseRecord = submitted.case;
      if (submittedCaseRecord) {
        setDraftCase(submittedCaseRecord);
        setSubmittedCase(submittedCaseRecord.case_number);
        setSubmittedCaseJiraKey(submittedCaseRecord.jira_ticket_id || null);
        setSubmittedCaseJiraUrl(submittedCaseRecord.jira_ticket_url || null);
      } else {
        setDraftCase(activeCase);
        setSubmittedCase(activeCase.case_number);
        setSubmittedCaseJiraKey(activeCase.jira_ticket_id || null);
        setSubmittedCaseJiraUrl(null);
      }
      window.dispatchEvent(new Event("iam:notifications-refresh"));
      setSubmitState({ loading: false, error: null });
    } catch (error) {
      console.error(error);
      setSubmitState({
        loading: false,
        error: humanizeWorkflowError(error, workflowType, "submit"),
      });
    }
  };

  const renderConflictPanel = () => {
    if (!stepOneConflicts) return null;
    const resumableDraft = stepOneConflicts.existingCases.find((item) => item.status === "draft");

    return (
      <div className="space-y-4 rounded-[24px] border border-amber-200 bg-amber-50 p-4 text-amber-900">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-semibold">Potential conflicts found before starting this onboarding flow.</p>
            <p className="mt-1 text-sm text-amber-800">
              Review the live directory match and any existing workflow cases before creating a fresh joiner request.
            </p>
          </div>
        </div>

        {stepOneConflicts.directoryMatches.length ? (
          <div className="space-y-2">
            <p className="text-sm font-semibold">Directory matches</p>
            {stepOneConflicts.directoryMatches.slice(0, 3).map((person) => (
              <div key={person.id} className="rounded-2xl border border-amber-200 bg-white px-4 py-3">
                <p className="font-semibold text-slate-900">{person.display_name}</p>
                <p className="mt-1 text-sm text-slate-500">{person.email}</p>
              </div>
            ))}
          </div>
        ) : null}

        {stepOneConflicts.existingCases.length ? (
          <div className="space-y-2">
            <p className="text-sm font-semibold">Existing onboarding cases</p>
            {stepOneConflicts.existingCases.slice(0, 3).map((caseItem) => (
              <div key={caseItem.case_number} className="rounded-2xl border border-amber-200 bg-white px-4 py-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold text-slate-900">{caseItem.employee_name}</p>
                    <p className="mt-1 text-sm text-slate-500">
                      {caseItem.case_number} Â· {caseItem.status} Â· updated {formatRelativeTime(caseItem.updated_at)}
                    </p>
                  </div>
                  {caseItem.status === "draft" ? (
                    <Button className="rounded-xl" onClick={() => hydrateFromCase(caseItem)} size="sm" type="button">
                      Resume existing
                    </Button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        ) : null}

        <div className="flex flex-wrap gap-3">
          {resumableDraft ? null : (
            <Button className="rounded-xl" onClick={() => void handleContinueAnywayFromStepOne()} type="button">
              Continue anyway
            </Button>
          )}
          <Link href="/add-access">
            <Button className="rounded-xl" type="button" variant="outline">
              Switch to Add Access
            </Button>
          </Link>
        </div>
      </div>
    );
  };

  const renderRightPanel = () => {
    if (workflowType === "onboarding") {
      return (
        <div className="space-y-4">
          <WorkspaceAsideCard
            eyebrow="Employment profile"
            title="Starter profile context"
            description="Employee type, business unit, and division drive the routing and baseline package. Duplicate checks only run from personal email."
          >
            <div className="flex flex-wrap gap-2">
              <Badge variant="indigo">{payload.employee_type || "Employee type not set"}</Badge>
              <Badge variant="gray">{payload.business_unit || "Business unit not set"}</Badge>
              <Badge variant="gray">{payload.division || "Division not set"}</Badge>
            </div>
            <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 p-4">
              <CompactInfoRow label="Duplicate check" value={payload.personal_email ? "Ready from personal email" : "Waiting for personal email"} />
              <CompactInfoRow label="Manager" value={payload.manager_confirmed ? payload.manager_name || "Confirmed" : "Awaiting confirmation"} />
              <CompactInfoRow label="UPN preview" value={buildUpnPreview(payload)} />
            </div>
            {duplicateMatches.length ? (
              <div className="space-y-2">
                {duplicateMatches.slice(0, 2).map((person) => (
                  <CompactDirectoryCard key={person.id} person={person} />
                ))}
              </div>
            ) : (
              <EmptyAsideState text="This panel stays compact until a duplicate identity check or routing detail needs attention." />
            )}
          </WorkspaceAsideCard>

          <WorkspaceAsideCard
            eyebrow="Access package"
            title="Requested stack"
            description="Selected apps, bundled licences, and estimated recurring monthly cost."
          >
            <div className="grid grid-cols-2 gap-3">
              <CompactMetricTile label="Selected" value={String(selectedAccess.length)} detail="Apps and licences" />
              <CompactMetricTile label="Monthly cost" value={formatCurrency(monthlyCost)} detail="Estimated recurring" />
            </div>
            {templateInsight ? (
              <div className="rounded-2xl border border-[#bfe56f] bg-[#effad8] p-4">
                <div className="flex items-center gap-2 text-[#1f2f00]">
                  <Sparkles className="h-4 w-4" />
                  <p className="text-sm font-semibold">Access insight loaded</p>
                </div>
                <p className="mt-2 text-sm text-[#2f4700]">
                  {templateInsight.role} Â· {templateInsight.department} Â· {templateInsight.business_unit}
                </p>
              </div>
            ) : (
              <EmptyAsideState text="Role-based package guidance appears after Role & Team is completed." />
            )}
          </WorkspaceAsideCard>
        </div>
      );
    }

    return (
      <div className="space-y-4">
        <WorkspaceAsideCard
          eyebrow="Employee context"
          title={workflowUser?.display_name || "Find the employee"}
          description={
            workflowUser
              ? `${workflowUser.email} Â· ${workflowUser.department || "Department unavailable"}`
              : "Search and select the employee first. The revocation scope and savings context stay here."
          }
        >
          {workflowUser && workflowEntitlements ? (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <CompactMetricTile label="Applications" value={String(accessCount(workflowEntitlements))} detail="Apps and infra" />
                <CompactMetricTile label="Licences" value={String(workflowEntitlements.licenses.length)} detail="Subscriptions" />
                <CompactMetricTile
                  label="Groups"
                  value={String(workflowEntitlements.evidence_summary.direct_group_count + workflowEntitlements.evidence_summary.transitive_group_count)}
                  detail="Direct and inherited"
                />
                <CompactMetricTile
                  label="Savings"
                  value={formatCurrency(workflowCostOptimization?.summary.potential_monthly_savings || 0)}
                  detail="Estimated monthly"
                />
              </div>
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                All current access is preselected for revocation. Uncheck only what must remain after exit.
              </div>
            </div>
          ) : (
            <EmptyAsideState text="The employee context becomes visible after Step 1 search completes." />
          )}
        </WorkspaceAsideCard>
      </div>
    );
  };

  const selectedApproverForPanel: GraphManagerResult | null = payload.manager_email
    ? {
        success: true,
        display_name: payload.manager_name || payload.manager_email,
        email: payload.manager_email,
        job_title: null,
        error: null,
      }
    : null;

  if (bootstrapping) {
    return (
      <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="border-gray-200 shadow-sm">
          <CardContent className="flex min-h-[420px] items-center justify-center">
            <InlineLoading text={`Loading ${workflowType} workspaceâ€¦`} />
          </CardContent>
        </Card>
        <Card className="hidden border-gray-200 shadow-sm xl:block" />
      </section>
    );
  }

  if (bootError) {
    return (
      <Card className="border-red-200 bg-red-50 shadow-sm">
        <CardContent className="py-10">
          <p className="text-sm font-semibold text-red-800">Unable to load the {workflowType} workspace.</p>
          <p className="mt-2 text-sm text-red-700">{bootError}</p>
        </CardContent>
      </Card>
    );
  }

  if (view === "chooser") {
    return (
      <section className="mx-auto max-w-5xl">
        <Card className="border-gray-200 shadow-sm">
          <CardHeader className="border-b border-gray-100 pb-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <CardTitle className="text-3xl">
                  {workflowType === "onboarding" ? "Onboarding Workspace" : "Offboarding Workspace"}
                </CardTitle>
                <p className="mt-3 max-w-2xl text-sm text-slate-500">
                  {workflowType === "onboarding"
                    ? "Start a structured joiner workflow, resume a saved draft, or switch to offboarding."
                    : "Start a structured leaver workflow, resume a saved draft, or switch to onboarding."}
                </p>
              </div>
              <Link href={workflowType === "onboarding" ? "/offboarding" : "/onboarding"}>
                <Button className="rounded-2xl" variant="outline">
                  Switch to {workflowType === "onboarding" ? "Offboarding" : "Onboarding"}
                </Button>
              </Link>
            </div>
          </CardHeader>
          <CardContent className="space-y-6 py-6">
            {resumeChoiceState === "menu" ? (
              <div className="grid gap-4 md:grid-cols-3">
                <ChooserCard
                  title="Start New"
                  description={`Open a fresh ${workflowType} workflow with no draft attached.`}
                  actionLabel="Open wizard"
                  onClick={() => startFreshWizard()}
                />
                <ChooserCard
                  title="Resume Draft"
                  description="Load a saved workflow draft for this flow and continue from the last completed step."
                  actionLabel="Browse drafts"
                  onClick={() => void goToResumeList()}
                />
                <ChooserCard
                  title={workflowType === "onboarding" ? "Switch to Offboarding" : "Switch to Onboarding"}
                  description="Move to the other lifecycle workspace instead of starting here."
                  actionLabel="Switch flow"
                  onClick={() => router.push(workflowType === "onboarding" ? "/offboarding" : "/onboarding")}
                />
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-lg font-semibold text-slate-900">Resume saved drafts</p>
                    <p className="mt-1 text-sm text-slate-500">Only draft cases for your account and this workflow type appear here.</p>
                  </div>
                  <Button className="rounded-2xl" onClick={() => setResumeChoiceState("menu")} type="button" variant="outline">
                    Back
                  </Button>
                </div>
                {loadingResumeDrafts ? (
                  <InlineLoading text="Loading saved draftsâ€¦" />
                ) : resumeDrafts.length ? (
                  <div className="grid gap-4">
                    {resumeDrafts.map((caseItem) => {
                      const draftPayload = payloadFromDraftCase(caseItem);
                      const headline =
                        workflowType === "onboarding"
                          ? draftPayload.full_name || caseItem.employee_name || "Unnamed joiner"
                          : draftPayload.employee_name || caseItem.employee_name || "Unnamed employee";
                      const subhead = draftPayload.job_title || caseItem.employee_job_title || draftPayload.department || caseItem.employee_department || "Details not set";

                      return (
                        <button
                          key={caseItem.case_number}
                          className="rounded-[24px] border border-slate-200 bg-white p-5 text-left shadow-sm transition hover:border-[#bfe56f] hover:bg-[#effad8]"
                          onClick={() => hydrateFromCase(caseItem)}
                          type="button"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-4">
                            <div>
                              <p className="text-lg font-semibold text-slate-900">{headline}</p>
                              <p className="mt-1 text-sm text-slate-500">{subhead}</p>
                            </div>
                            <Badge variant="indigo">Step {caseItem.current_step || 1} of 4</Badge>
                          </div>
                          <div className="mt-4 flex flex-wrap gap-4 text-sm text-slate-500">
                            <span>{caseItem.case_number}</span>
                            <span>Started {formatDateTime(caseItem.created_at)}</span>
                            <span>Updated {formatRelativeTime(caseItem.updated_at)}</span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <EmptyInset text="No resumable drafts were found for this workflow yet." />
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </section>
    );
  }

  if (submittedCase) {
    return (
      <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="border-gray-200 shadow-sm">
          <CardContent className="py-10">
            <div className="mx-auto max-w-3xl space-y-6">
              <div className="flex items-center gap-3 text-emerald-700">
                <CheckCircle2 className="h-8 w-8" />
                <div>
                  <p className="text-lg font-semibold text-slate-900">
                    {workflowType === "onboarding" ? "Onboarding request submitted" : "Offboarding request submitted"}
                  </p>
                  <p className="text-sm text-slate-500">Case {submittedCase} is now in the review queue.</p>
                </div>
              </div>
              <div className="grid gap-4 md:grid-cols-3">
                <CompactMetricTile label="Case" value={submittedCase} detail="IAM request number" />
                <CompactMetricTile label="SLA" value={`${reviewSummary?.sla_hours || (workflowType === "offboarding" ? 4 : 48)}h`} detail="Initial response target" />
                <CompactMetricTile label="Approver" value={reviewSummary?.approver_name || "TBD"} detail={reviewSummary?.approver_email || "Routed from manager data"} />
              </div>
              <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
                {submittedCaseJiraKey
                  ? `Jira ticket ${submittedCaseJiraKey} was created for this ${workflowType} workflow.`
                  : `Jira ticket creation is still pending or failed for this ${workflowType} workflow.`}
              </div>
              <div className="flex flex-wrap gap-3">
                <Link href={`/cases/${submittedCase}`}>
                  <Button className="rounded-2xl">Open case</Button>
                </Link>
                {submittedCaseJiraUrl ? (
                  <Link href={submittedCaseJiraUrl} rel="noreferrer" target="_blank">
                    <Button className="rounded-2xl" variant="outline">
                      Open Jira
                    </Button>
                  </Link>
                ) : null}
                {ASSISTANT_ENABLED && (
                  <Button className="rounded-2xl" onClick={() => router.push("/assistant")} variant="outline">
                    Return to assistant
                  </Button>
                )}
              </div>
            </div>
          </CardContent>
        </Card>
        <aside className="space-y-4">{renderRightPanel()}</aside>
      </section>
    );
  }

  return (
    <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
      <Card className="border-gray-200 shadow-sm">
        <CardHeader className="border-b border-gray-100 pb-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-3">
              <div>
                <CardTitle className="text-3xl">
                  {workflowType === "onboarding" ? "Onboarding Workspace" : "Offboarding Workspace"}
                </CardTitle>
                <p className="mt-3 max-w-2xl text-sm text-slate-500">
                  {workflowType === "onboarding"
                    ? "Structured joiner workflow with duplicate checks, role routing, access package selection, and resumable draft state."
                    : "Structured leaver workflow with access preload, revocation review, and resumable draft state."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Badge variant="indigo">Step {currentStep} of 4</Badge>
                {draftCase ? (
                  <Badge variant="blue">Resuming Draft Â· {draftCase.case_number} Â· {formatDateTime(draftCase.created_at)}</Badge>
                ) : (
                  <Badge variant="gray">New workflow</Badge>
                )}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-500">
                <p className="font-semibold text-slate-800">{saveState === "saving" ? "Saving draftâ€¦" : "Draft state"}</p>
                <p className="mt-1">{draftCase ? formatDateTime(draftCase.updated_at) : "Not saved yet"}</p>
              </div>
              <Button className="rounded-2xl" onClick={() => void clearCurrentWizard()} type="button" variant="outline">
                <RotateCcw className="mr-2 h-4 w-4" />
                Start over
              </Button>
            </div>
          </div>

          <div className="mt-6 grid gap-3 md:grid-cols-4">
            {steps.map((label, index) => {
              const stepNumber = index + 1;
              const active = stepNumber === currentStep;
              const completed = stepNumber < currentStep;
              const locked = stepNumber > maxUnlockedStep;
              return (
                <button
                  key={label}
                  className={cn(
                    "rounded-2xl border px-4 py-4 text-left transition",
                    active
                      ? "border-[#bfe56f] bg-[#effad8] shadow-sm"
                      : completed
                        ? "border-emerald-200 bg-emerald-50"
                        : "border-gray-200 bg-white hover:border-slate-300",
                    locked && "cursor-not-allowed opacity-60 hover:border-gray-200",
                  )}
                  onClick={() => void handleStepNavigation(stepNumber)}
                  type="button"
                >
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-500">Step {stepNumber}</p>
                    {completed ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : null}
                  </div>
                  <p className="mt-2 font-semibold text-slate-900">{label}</p>
                </button>
              );
            })}
          </div>
        </CardHeader>

        <CardContent className="space-y-6 py-6">
          {saveError ? <InlineError text={saveError} /> : null}

          {workflowType === "onboarding" && currentStep === 1 ? (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
              <FieldCard
                title="Person details"
                description="Collect the starter identity and contact details before creating the draft."
                actions={
                  <Button
                    className="rounded-xl"
                    onClick={() => setPayload(emptyPayloadFor("onboarding"))}
                    type="button"
                    variant="outline"
                  >
                    Clear
                  </Button>
                }
              >
                <FieldLabel label="Full name" />
                <Input value={payload.full_name || ""} onChange={(event) => updatePayload({ full_name: event.target.value })} />

                <FieldLabel label="Employee type" />
                <Select
                  options={options.employee_types.map((item) => ({ label: item, value: item }))}
                  placeholder="Select employee type"
                  value={payload.employee_type || ""}
                  onChange={(event) => updatePayload({ employee_type: event.target.value })}
                />

                <FieldLabel label="Business unit" />
                <Select
                  options={BUSINESS_UNITS.map((item) => ({ label: item, value: item }))}
                  placeholder="Select business unit"
                  value={payload.business_unit || ""}
                  onChange={(event) =>
                    updatePayload({
                      business_unit: event.target.value,
                      division: payload.business_unit === event.target.value ? payload.division : "",
                    })}
                />

                <FieldLabel label="Division" />
                <Select
                  options={resolveDivisionOptions(payload.business_unit, payload.division)}
                  placeholder={payload.business_unit ? "Select division" : "Choose business unit first"}
                  value={payload.division || ""}
                  onChange={(event) => updatePayload({ division: event.target.value })}
                />

                <FieldLabel label="Personal email" />
                <Input value={payload.personal_email || ""} onChange={(event) => updatePayload({ personal_email: event.target.value })} />
                {payload.personal_email && !looksLikeEmail(payload.personal_email) ? (
                  <InlineError text="Enter a valid personal email address before running the duplicate check or creating the draft." />
                ) : null}

                <FieldLabel label="Phone" />
                <Input value={payload.phone || ""} onChange={(event) => updatePayload({ phone: event.target.value })} />

                <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-4">
                  <FieldLabel label="Starter document" fromDocument={Boolean(documentExtraction?.success)} />
                  <label className="flex cursor-pointer items-center justify-between rounded-2xl border border-dashed border-slate-300 bg-white px-4 py-4 text-sm text-slate-600">
                    <div className="flex items-center gap-3">
                      <FileUp className="h-4 w-4 text-slate-500" />
                      <span>{documentExtraction?.filename || "Upload PDF, DOCX, or TXT to prefill this workflow"}</span>
                    </div>
                    <input
                      accept=".pdf,.docx,.txt"
                      className="hidden"
                      onChange={(event) => void handleDocumentUpload(event.target.files?.[0] || null)}
                      type="file"
                    />
                    <span className="rounded-full bg-slate-50 px-3 py-1 font-medium text-slate-700 shadow-sm">Choose file</span>
                  </label>
                  {uploadingDocument ? <InlineLoading text="Extracting document detailsâ€¦" /> : null}
                  {documentExtraction ? (
                    <div
                      className={cn(
                        "rounded-2xl border px-4 py-4 text-sm",
                        documentExtraction.success ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800",
                      )}
                    >
                      <p className="font-semibold">{documentExtraction.success ? "Document parsed" : "Document extraction issue"}</p>
                      <p className="mt-2">
                        {documentExtraction.error || `${Object.keys(documentExtraction.extracted_fields).length} fields were identified and prefilled where possible.`}
                      </p>
                    </div>
                  ) : null}
                </div>
              </FieldCard>

              <FieldCard title="Directory safety" description="Step 1 checks for existing identities and active workflow conflicts before creating a new draft.">
                {stepOneChecksLoading ? <InlineLoading text="Running duplicate and case conflict checksâ€¦" /> : null}
                {renderConflictPanel()}
                {!stepOneConflicts ? (
                  <div className="space-y-4">
                    <div className="flex flex-wrap gap-2">
                      <Badge variant="blue">{payload.employee_type || "Employee type not set"}</Badge>
                      <Badge variant="gray">{payload.business_unit || "Business unit not set"}</Badge>
                      <Badge variant="gray">{payload.division || "Division not set"}</Badge>
                    </div>
                    <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                      Duplicate checks do not run from partial name matches anymore. This step only validates against personal email and live case conflicts.
                    </div>
                    <EmptyInset text="Complete the required fields and click Continue to run the safety checks." />
                  </div>
                ) : null}
              </FieldCard>
            </div>
          ) : null}

          {workflowType === "onboarding" && currentStep === 2 ? (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
              <FieldCard title="Role and team" description="Confirm the joiner's department, routing manager, and start details.">
                <FieldLabel label="Job title" fromDocument={Boolean(documentExtraction?.extracted_fields.job_title)} />
                <Input value={payload.job_title || ""} onChange={(event) => updatePayload({ job_title: event.target.value })} />

                <FieldLabel label="Department" fromDocument={Boolean(documentExtraction?.extracted_fields.department)} />
                <Input value={payload.department || ""} onChange={(event) => updatePayload({ department: event.target.value })} />
                <ChipRow items={options.departments.slice(0, 8)} onSelect={(value) => updatePayload({ department: value })} />

                <FieldLabel label="Manager resolver" fromDocument={Boolean(documentExtraction?.extracted_fields.manager)} />
                <div className="flex gap-3">
                  <Input
                    placeholder="Search manager by name or email"
                    value={managerQuery}
                    onChange={(event) => setManagerQuery(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        void searchManagers();
                      }
                    }}
                  />
                  <Button className="rounded-xl" onClick={() => void searchManagers()} type="button" variant="outline">
                    <Search className="mr-2 h-4 w-4" />
                    Search
                  </Button>
                </div>
                {managerLoading ? <InlineLoading text="Resolving manager..." /> : null}
                {managerResults.length ? (
                  <div className="space-y-3">
                    {managerResults.slice(0, 4).map((person) => {
                      const selectedManagerEmail = (payload.manager_email || "").trim().toLowerCase();
                      const personEmail = (person.email || "").trim().toLowerCase();
                      const selected = Boolean(payload.manager_confirmed && selectedManagerEmail && selectedManagerEmail === personEmail);
                      return (
                        <PersonResultCard
                          disabled={selected}
                          key={person.id}
                          person={person}
                          onSelect={() => void confirmManager(person)}
                          selectLabel={selected ? "Selected" : "Confirm manager"}
                          selected={selected}
                        />
                      );
                    })}
                  </div>
                ) : null}

                <FieldLabel label="Start date" fromDocument={Boolean(documentExtraction?.extracted_fields.start_date)} />
                <Input type="date" value={payload.start_date || ""} onChange={(event) => updatePayload({ start_date: event.target.value })} />

                <FieldLabel label="Office location" fromDocument={Boolean(documentExtraction?.extracted_fields.office_location)} />
                <Input value={payload.office_location || ""} onChange={(event) => updatePayload({ office_location: event.target.value })} />
                <ChipRow items={options.office_locations.slice(0, 6)} onSelect={(value) => updatePayload({ office_location: value })} />
              </FieldCard>

              <FieldCard title="Routing preview" description="Provisioning and approval routing preview from the current role profile.">
                <CompactInfoRow label="UPN preview" value={buildUpnPreview(payload)} />
                <CompactInfoRow
                  label="Manager"
                  value={payload.manager_confirmed ? `${payload.manager_name || "Manager"} - ${payload.manager_email || ""}` : "Awaiting confirmation"}
                />
                <CompactInfoRow label="Department" value={payload.department || "Not set"} />
                <CompactInfoRow label="Join date" value={payload.start_date || "Not set"} />
                {templateInsightLoading ? <InlineLoading text="Loading role-based access template..." /> : null}
                {templateInsight ? (
                  <div className="rounded-[24px] border border-[#bfe56f] bg-[#effad8] p-4">
                    <div className="flex items-center gap-2 text-[#1f2f00]">
                      <Sparkles className="h-4 w-4" />
                      <p className="font-semibold">Access insight suggestion</p>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Badge variant="indigo">{templateInsight.role}</Badge>
                      <Badge variant="blue">{templateInsight.department}</Badge>
                      <Badge variant="gray">{templateInsight.business_unit}</Badge>
                    </div>
                    <p className="mt-3 text-sm text-[#1f2f00]">
                      {templateInsight.license_apps.length} licence defaults Â· {templateInsight.additional_access.length} additional access suggestions
                    </p>
                    {templateInsight.notes ? <p className="mt-2 text-sm text-[#2f4700]">{templateInsight.notes}</p> : null}
                    <div className="mt-4 flex flex-wrap gap-3">
                      <Button className="rounded-xl" onClick={() => void applyTemplateInsight()} type="button">
                        Apply these suggestions
                      </Button>
                      <Button className="rounded-xl" onClick={() => setCurrentStep(3)} type="button" variant="outline">
                        Customise in Step 3
                      </Button>
                    </div>
                  </div>
                ) : (
                  <EmptyInset text="Role-based access insight will appear here once job title, department, and business unit are set." />
                )}
              </FieldCard>
            </div>
          ) : null}

          {workflowType === "onboarding" && currentStep === 3 ? (
            <div className="space-y-6">
              <div className="grid gap-6 xl:grid-cols-2">
                <FieldCard title="AI suggestions" description="Role and department patterns that can seed the starter package.">
                  {suggestionsLoading ? (
                    <InlineLoading text="Loading suggestion patternsâ€¦" />
                  ) : suggestions.length ? (
                    <div className="space-y-3">
                      {suggestions.map((suggestion) => (
                        <label
                          key={`${suggestion.application}-${suggestion.permission_level}`}
                          className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3"
                        >
                          <Checkbox checked={selectedAccess.includes(suggestion.application)} onChange={() => updatePayload({ requested_access: normalizeOnboardingAccess(selectedAccess.includes(suggestion.application) ? selectedAccess.filter((item) => item !== suggestion.application) : [...selectedAccess, suggestion.application]) })} />
                          <div>
                            <p className="font-semibold text-slate-900">{suggestion.application}</p>
                            <p className="text-sm text-slate-500">{suggestion.permission_level} Â· {suggestion.confidence} confidence</p>
                          </div>
                        </label>
                      ))}
                    </div>
                  ) : (
                    <EmptyInset text="No role-based suggestions yet. Build the package manually or copy from a similar employee." />
                  )}
                </FieldCard>

                <FieldCard title="Copy access from existing user" description="Use a live employee baseline to seed apps and licences.">
                  <div className="flex gap-3">
                    <Input placeholder="Search similar employee" value={copyQuery} onChange={(event) => setCopyQuery(event.target.value)} />
                    <Button className="rounded-xl" onClick={() => void searchCopySource()} type="button" variant="outline">
                      <Search className="mr-2 h-4 w-4" />
                      Search
                    </Button>
                  </div>
                  {copyLoading ? <InlineLoading text="Loading employee baselineâ€¦" /> : null}
                  {copyResults.length ? (
                    <div className="space-y-3">
                      {copyResults.slice(0, 4).map((person) => (
                        <PersonResultCard key={person.id} person={person} onSelect={() => void applyCopySource(person)} selectLabel="Copy access" />
                      ))}
                    </div>
                  ) : (
                    <EmptyInset text="Search for a similar employee to copy their current entitlements." />
                  )}
                  {copySourceEntitlements ? (
                    <div className="rounded-2xl border border-[#bfe56f] bg-[#effad8] px-4 py-3 text-sm text-[#2f4700]">
                      Copied {copySourceEntitlements.applications.length} apps and {copySourceEntitlements.licenses.length} licences from {payload.copied_from_name}.
                    </div>
                  ) : null}
                </FieldCard>
              </div>

              <FieldCard title="Imported brief" description="Any uploaded starter document is applied early and carried through the access packaging step.">
                {documentExtraction ? (
                  <div
                    className={cn(
                      "rounded-2xl border px-4 py-4 text-sm",
                      documentExtraction.success ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800",
                    )}
                  >
                    <p className="font-semibold">{documentExtraction.success ? "Document already applied" : "Document extraction issue"}</p>
                    <p className="mt-2">
                      {documentExtraction.error || `${Object.keys(documentExtraction.extracted_fields).length} fields were identified and prefilled before access selection.`}
                    </p>
                    <div className="mt-4">
                      <label className="inline-flex cursor-pointer items-center gap-3 rounded-full border border-slate-200 bg-white px-4 py-2 text-slate-700 shadow-sm">
                        <FileUp className="h-4 w-4 text-slate-500" />
                        Replace document
                        <input
                          accept=".pdf,.docx,.txt"
                          className="hidden"
                          onChange={(event) => void handleDocumentUpload(event.target.files?.[0] || null)}
                          type="file"
                        />
                      </label>
                    </div>
                  </div>
                ) : (
                  <EmptyInset text="No starter document has been applied. Upload one in Step 1 if you want the joiner details prefilled before role routing." />
                )}
              </FieldCard>

              {templateInsight ? (
                <FieldCard title="Access insight package" description="Structured starter package derived from business unit, department, and role.">
                  <div className="grid gap-4 xl:grid-cols-3">
                    <InsightBlock title="Prechecked licences" items={templateInsight.license_apps} emptyText="No licence defaults" />
                    <InsightBlock title="Additional access" items={templateInsight.additional_access} emptyText="No additional access suggestions" />
                    <InsightBlock title="Security groups" items={templateInsight.security_groups} emptyText="No security groups suggested" />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-4">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">Cost estimate</p>
                      <p className="mt-1 text-sm text-slate-500">
                        {templateInsight.cost_estimate == null ? "TBD until live pricing is available" : formatCurrency(templateInsight.cost_estimate)}
                      </p>
                    </div>
                    <Button className="rounded-xl" onClick={() => void applyTemplateInsight()} type="button">
                      Apply these suggestions
                    </Button>
                  </div>
                </FieldCard>
              ) : null}

              <FieldCard title="Access catalogue" description="Select the apps and licence tiers for the new joiner.">
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {ACCESS_CATALOG.map((item) => {
                    const checked = selectedAccess.includes(item);
                    return (
                      <label key={item} className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
                        <Checkbox
                          checked={checked}
                          onChange={() =>
                            updatePayload({
                              requested_access: normalizeOnboardingAccess(
                                checked ? selectedAccess.filter((value) => value !== item) : [...selectedAccess, item],
                              ),
                            })
                          }
                        />
                        <div className="min-w-0">
                          <p className="font-semibold text-slate-900">{item}</p>
                          <p className="text-xs text-slate-500">
                            {licenceInfo[item]?.cost_per_user_month ? `${formatCurrency(licenceInfo[item].cost_per_user_month)} / month` : "App or bundle access"}
                          </p>
                        </div>
                      </label>
                    );
                  })}
                </div>
                {Object.values(licenceInfo)
                  .filter((item) => selectedAccess.includes(item.name) && item.includes.length)
                  .map((item) => (
                    <div key={item.name} className="rounded-2xl border border-[#d4ec9d] bg-[#effad8] px-4 py-3">
                      <p className="font-semibold text-[#1f2f00]">{item.name} includes</p>
                      <p className="mt-2 text-sm text-[#2f4700]">{item.includes.join(", ")}</p>
                    </div>
                  ))}
              </FieldCard>
            </div>
          ) : null}

          {workflowType === "offboarding" && currentStep === 1 ? (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
              <FieldCard title="Find employee" description="Search the live directory and preload the employeeâ€™s access state.">
                <div className="flex gap-3">
                  <Input
                    placeholder="Search by name or email"
                    value={employeeLookupValue}
                    onChange={(event) => setEmployeeLookupValue(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        void loadSelectedEmployee(employeeLookupValue);
                      }
                    }}
                  />
                  <Button className="rounded-xl" onClick={() => void loadSelectedEmployee(employeeLookupValue)} type="button" variant="outline">
                    <Search className="mr-2 h-4 w-4" />
                    Search
                  </Button>
                </div>
                {entitlementsLoading ? <InlineLoading text="Loading employee entitlementsâ€¦" /> : null}
                {workflowUser ? (
                  <PersonResultCard person={workflowUser} onSelect={() => undefined} selectLabel="Selected" disabled />
                ) : (
                  <EmptyInset text="Choose the departing employee to preload their revocation checklist." />
                )}
              </FieldCard>

              <FieldCard title="Revocation impact" description="Use compact operational signals instead of the old narrow entitlement columns.">
                {workflowEntitlements ? (
                  <div className="space-y-5">
                    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                      <CompactMetricTile label="Monthly cost" value={formatCurrency(workflowCostOptimization?.summary.monthly_cost_total || 0)} detail="Current recurring" />
                      <CompactMetricTile label="Potential savings" value={formatCurrency(workflowCostOptimization?.summary.potential_monthly_savings || 0)} detail="Estimated monthly recovery" />
                      <CompactMetricTile label="Assigned licences" value={String(workflowEntitlements.licenses.length)} detail="Subscriptions to reclaim" />
                      <CompactMetricTile label="Access footprint" value={String(accessCount(workflowEntitlements))} detail="Apps and infrastructure" />
                      <CompactMetricTile
                        label="Groups"
                        value={String(workflowEntitlements.evidence_summary.direct_group_count + workflowEntitlements.evidence_summary.transitive_group_count)}
                        detail="Direct and inherited"
                      />
                      <CompactMetricTile label="Usage signal" value={workflowCostOptimization?.summary.usage_signal || "Unknown"} detail={workflowCostOptimization?.summary.optimization_priority || "Optimization priority"} />
                    </div>

                    <div className="grid gap-4 xl:grid-cols-2">
                      <MiniListCard
                        title="Licences to reclaim"
                        items={workflowEntitlements.licenses.slice(0, 8).map((item) => item.app)}
                        emptyText="No paid licence assignments were returned."
                      />
                      <MiniListCard
                        title="Highest-value removals"
                        items={
                          workflowCostOptimization?.apps
                            ?.filter((item) => (item.monthly_cost_usd || 0) > 0 || item.estimated_monthly_waste_usd > 0)
                            .slice(0, 5)
                            .map((item) => `${item.app} Â· ${formatCurrency(item.monthly_cost_usd || item.estimated_monthly_waste_usd || 0)}`) || []
                        }
                        emptyText="Costed applications will appear here when optimisation data is available."
                      />
                    </div>
                  </div>
                ) : (
                  <EmptyInset text="Savings, licence posture, and access impact appear here after selecting an employee." />
                )}
              </FieldCard>
            </div>
          ) : null}

          {workflowType === "offboarding" && currentStep === 2 ? (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
              <FieldCard title="Exit details" description="Capture the reason, timing, and handover routing.">
                <FieldLabel label="Last working day" />
                <Input type="date" value={payload.last_working_day || ""} onChange={(event) => updatePayload({ last_working_day: event.target.value })} />

                <FieldLabel label="Reason" />
                <Select
                  options={options.offboarding_reasons.map((item) => ({ label: item, value: item }))}
                  placeholder="Select exit reason"
                  value={payload.offboarding_reason || ""}
                  onChange={(event) => updatePayload({ offboarding_reason: event.target.value })}
                />

                <FieldLabel label="Handover contact name" />
                <Input value={payload.handover_name || ""} onChange={(event) => updatePayload({ handover_name: event.target.value })} />
                <p className="mt-2 text-xs text-slate-500">Optional. Use this when another employee is taking ownership of assets or ongoing work.</p>

                <FieldLabel label="Handover contact email" />
                <Input value={payload.handover_email || ""} onChange={(event) => updatePayload({ handover_email: event.target.value })} />
                <p className="mt-2 text-xs text-slate-500">Optional. This does not block submission if you are only processing access revocation.</p>

                <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-4">
                  <p className="text-sm font-semibold text-slate-900">Operational checklist</p>
                  <label className="flex items-start gap-3 text-sm text-slate-700">
                    <Checkbox
                      checked={Boolean(payload.asset_received)}
                      onChange={() => updatePayload({ asset_received: !payload.asset_received })}
                    />
                    <span>Assets received</span>
                  </label>
                  <label className="flex items-start gap-3 text-sm text-slate-700">
                    <Checkbox
                      checked={Boolean(payload.security_clearance_done)}
                      onChange={() => updatePayload({ security_clearance_done: !payload.security_clearance_done })}
                    />
                    <span>Security clearance done</span>
                  </label>
                  <label className="flex items-start gap-3 text-sm text-slate-700">
                    <Checkbox
                      checked={Boolean(payload.no_dues_pending)}
                      onChange={() => updatePayload({ no_dues_pending: !payload.no_dues_pending })}
                    />
                    <span>No dues pending</span>
                  </label>
                </div>

                <FieldLabel label="Notes" />
                <Textarea rows={5} value={payload.notes || ""} onChange={(event) => updatePayload({ notes: event.target.value })} />
              </FieldCard>

              <FieldCard title="Security routing" description="Critical-SLA leaver review with approver routing and document support.">
                <SummaryLine label="Employee" value={payload.employee_name || "Not selected"} />
                <SummaryLine label="Department" value={payload.department || "Unknown"} />
                <SummaryLine label="Selected revocations" value={`${selectedAccess.length} items`} />
                <SummaryLine label="Target SLA" value="4 hours" />
                <SummaryLine label="Checklist status" value={summarizeChecklist(payload)} />

                <ManagerRoutingPanel
                  error={selectedApproverForPanel ? null : "Select an approver manually for this offboarding request."}
                  loading={managerLoading}
                  manager={selectedApproverForPanel}
                  onQueryChange={setManagerQuery}
                  onSearch={() => void searchManagers()}
                  onSelect={(person) => void confirmManager(person)}
                  query={managerQuery}
                  results={managerResults}
                />

                <FieldLabel label="Supporting document" fromDocument={Boolean(documentExtraction?.success)} />
                <label className="flex cursor-pointer items-center justify-between rounded-2xl border border-dashed border-slate-300 bg-slate-50 px-4 py-4 text-sm text-slate-600">
                  <div className="flex items-center gap-3">
                    <FileUp className="h-4 w-4 text-slate-500" />
                    <span>{documentExtraction?.filename || "Upload exit memo, HR note, or handover document"}</span>
                  </div>
                  <input
                    accept=".pdf,.docx,.txt"
                    className="hidden"
                    onChange={(event) => void handleDocumentUpload(event.target.files?.[0] || null)}
                    type="file"
                  />
                  <span className="rounded-full bg-white px-3 py-1 font-medium text-slate-700 shadow-sm">Choose file</span>
                </label>
                {uploadingDocument ? <InlineLoading text="Extracting document detailsâ€¦" /> : null}
                {documentExtraction?.error ? <InlineError text={documentExtraction.error} /> : null}
              </FieldCard>
            </div>
          ) : null}

          {workflowType === "offboarding" && currentStep === 3 ? (
            <FieldCard title="Revocation checklist" description="Everything currently assigned is preselected. Uncheck only what must remain.">
              {selectedAccess.length ? (
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {buildRevocationCandidates(workflowEntitlements).map((item) => {
                    const checked = selectedAccess.includes(item);
                    return (
                      <label key={item} className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
                        <Checkbox
                          checked={checked}
                          onChange={() =>
                            updatePayload({
                              revocation_items: normalizeList(checked ? selectedAccess.filter((value) => value !== item) : [...selectedAccess, item]),
                            })
                          }
                        />
                        <div>
                          <p className="font-semibold text-slate-900">{item}</p>
                          <p className="text-xs text-slate-500">Queued for removal</p>
                        </div>
                      </label>
                    );
                  })}
                </div>
              ) : (
                <EmptyInset text="No revocation items are loaded yet. Select an employee first." />
              )}
            </FieldCard>
          ) : null}

          {currentStep === 4 ? (
            <div className="space-y-6">
              <div className="grid gap-6 xl:grid-cols-2">
                <FieldCard title="Review summary" description="Final confirmation before case creation and notification routing.">
                  {reviewLoading ? <InlineLoading text="Building workflow summaryâ€¦" /> : null}
                  <SummaryLine label={workflowType === "onboarding" ? "Joiner" : "Employee"} value={payload.full_name || payload.employee_name || "Not set"} />
                  <SummaryLine label="Email" value={payload.personal_email || payload.employee_email || "Not set"} />
                  <SummaryLine label="Business unit" value={payload.business_unit || "Not set"} />
                  <SummaryLine label="Division" value={payload.division || "Not set"} />
                  <SummaryLine label="Department" value={payload.department || "Not set"} />
                  <SummaryLine label="Job title" value={payload.job_title || "Not set"} />
                  <SummaryLine
                    label={workflowType === "onboarding" ? "Manager" : "Handover contact"}
                    value={
                      workflowType === "onboarding"
                        ? reviewSummary?.approver_name || payload.manager_name || "Not set"
                        : payload.handover_name || "Not required"
                    }
                  />
                  <SummaryLine
                    label={workflowType === "onboarding" ? "Selected items" : "Revocation scope"}
                    value={workflowType === "onboarding" ? summarizeSelection(selectedAccess) : `${selectedAccess.length} items queued for removal`}
                  />
                </FieldCard>

                <FieldCard title="Routing and risk" description="Approval, cost, and risk signals before submission.">
                  <SummaryLine
                    label={workflowType === "onboarding" ? "Approver" : "Handover email"}
                    value={
                      workflowType === "onboarding"
                        ? reviewSummary?.approver_email || payload.manager_email || "Not set"
                        : payload.handover_email || "Not required"
                    }
                  />
                  <SummaryLine label="SLA target" value={`${reviewSummary?.sla_hours || (workflowType === "offboarding" ? 4 : 48)} hours`} />
                  <SummaryLine label="Estimated monthly cost" value={formatCurrency(reviewSummary?.estimated_monthly_cost ?? monthlyCost)} />
                  <SummaryLine label="Jira project" value={reviewSummary?.jira_project || "KAN"} />
                  {workflowType === "offboarding" ? <SummaryLine label="Operational checklist" value={summarizeChecklist(payload)} /> : null}
                  {reviewSummary?.warnings?.length ? <WarningStack title="Warnings" items={reviewSummary.warnings} /> : null}
                  {reviewSummary?.risk_flags?.length ? <WarningStack title="Risk flags" items={reviewSummary.risk_flags} accent="amber" /> : null}
                </FieldCard>
              </div>

              {submitState.error ? <InlineError text={submitState.error} /> : null}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 pt-6">
            <div className="text-sm text-slate-500">
              {draftCase ? (
                <>
                  Draft case <span className="font-medium text-slate-700">{draftCase.case_number}</span>
                </>
              ) : (
                "A draft case will be created on the first successful step transition."
              )}
            </div>
            <div className="flex flex-wrap gap-3">
              <Button className="rounded-2xl" disabled={currentStep === 1 || saveState === "saving"} onClick={() => void handleBack()} type="button" variant="outline">
                Back
              </Button>
              {currentStep < 4 ? (
                <Button className="rounded-2xl" disabled={!stepCompletion[currentStep as 1 | 2 | 3] || saveState === "saving" || stepOneChecksLoading} onClick={() => void handleNext()} type="button">
                  {saveState === "saving" ? <LoaderCircle className="mr-2 h-4 w-4 animate-spin" /> : null}
                  Continue
                  <ChevronRight className="ml-2 h-4 w-4" />
                </Button>
              ) : (
                <Button className="rounded-2xl" disabled={submitState.loading || reviewLoading || saveState === "saving"} onClick={() => void handleSubmit()} type="button">
                  {submitState.loading ? <LoaderCircle className="mr-2 h-4 w-4 animate-spin" /> : <ArrowRight className="mr-2 h-4 w-4" />}
                  {workflowType === "onboarding" ? "Submit onboarding request" : "Submit offboarding request"}
                </Button>
              )}
            </div>
          </div>
        </CardContent>
      </Card>

      <aside className="space-y-4">{renderRightPanel()}</aside>
    </section>
  );
}

function WorkspaceAsideCard({
  eyebrow,
  title,
  description,
  children,
}: {
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Card className="border-gray-200 shadow-sm">
      <CardHeader className="pb-3">
        <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-slate-400">{eyebrow}</p>
        <CardTitle className="text-lg">{title}</CardTitle>
        <p className="text-sm text-slate-500">{description}</p>
      </CardHeader>
      <CardContent className="space-y-3">{children}</CardContent>
    </Card>
  );
}

function FieldCard({
  title,
  description,
  actions,
  className,
  children,
}: {
  title: string;
  description: string;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={cn("space-y-4 rounded-[28px] border border-gray-200 bg-white p-5 shadow-sm", className)}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-lg font-semibold text-slate-900">{title}</p>
          <p className="mt-1 text-sm text-slate-500">{description}</p>
        </div>
        {actions ? <div className="shrink-0">{actions}</div> : null}
      </div>
      <div className="space-y-4">{children}</div>
    </div>
  );
}

function ChooserCard({
  title,
  description,
  actionLabel,
  onClick,
}: {
  title: string;
  description: string;
  actionLabel: string;
  onClick: () => void;
}) {
  return (
    <button
      className="rounded-[24px] border border-slate-200 bg-white p-5 text-left shadow-sm transition hover:border-[#bfe56f] hover:bg-[#effad8]"
      onClick={onClick}
      type="button"
    >
      <p className="text-lg font-semibold text-slate-900">{title}</p>
      <p className="mt-2 text-sm text-slate-500">{description}</p>
      <div className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-[#2f4700]">
        {actionLabel}
        <ChevronRight className="h-4 w-4" />
      </div>
    </button>
  );
}

function FieldLabel({ label, fromDocument = false }: { label: string; fromDocument?: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <p className="text-sm font-medium text-slate-700">{label}</p>
      {fromDocument ? <Badge variant="blue">From document</Badge> : null}
    </div>
  );
}

function SummaryLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">{label}</p>
      <p className="mt-2 whitespace-pre-wrap break-words text-sm font-medium leading-6 text-slate-900">{value}</p>
    </div>
  );
}

function CompactMetricTile({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white px-4 py-4 shadow-sm">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
      <p className="mt-2 break-words text-[1.75rem] font-semibold leading-9 text-slate-900">{value}</p>
      <p className="mt-1 break-words text-sm text-slate-500">{detail}</p>
    </div>
  );
}

function CompactInfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-4 text-sm">
      <p className="font-medium text-slate-500">{label}</p>
      <p className="max-w-[70%] break-words text-right font-semibold text-slate-900">{value}</p>
    </div>
  );
}

function CompactDirectoryCard({ person }: { person: GraphUserResult }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
      <p className="font-semibold text-slate-900">{person.display_name}</p>
      <p className="mt-1 text-sm text-slate-500">{person.email}</p>
      <p className="mt-1 text-xs text-slate-500">{person.department || "Department unavailable"}</p>
    </div>
  );
}

function PersonResultCard({
  person,
  onSelect,
  selectLabel,
  disabled = false,
  selected = false,
}: {
  person: GraphUserResult;
  onSelect: () => void;
  selectLabel: string;
  disabled?: boolean;
  selected?: boolean;
}) {
  return (
    <div
      className={cn(
        "rounded-2xl border px-4 py-4 shadow-sm transition",
        selected ? "border-slate-200 bg-slate-100 opacity-70" : "border-slate-200 bg-white",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold text-slate-900">{person.display_name}</p>
            {selected ? <Badge variant="gray">Confirmed</Badge> : null}
          </div>
          <p className="mt-1 flex items-center gap-2 text-sm text-slate-500">
            <Mail className="h-4 w-4 shrink-0" />
            <span className="break-all">{person.email}</span>
          </p>
          <p className="mt-2 text-sm text-slate-500">
            {person.department || "Department unavailable"} - {person.job_title || "Title unavailable"}
          </p>
        </div>
        <Button className="rounded-xl" disabled={disabled} onClick={onSelect} size="sm" variant={disabled ? "outline" : "default"}>
          {selectLabel}
        </Button>
      </div>
    </div>
  );
}

function MiniListCard({ title, items, emptyText }: { title: string; items: string[]; emptyText: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
      <p className="text-sm font-semibold text-slate-900">{title}</p>
      {items.length ? (
        <ul className="mt-3 space-y-2 text-sm text-slate-600">
          {items.map((item) => (
            <li key={item} className="break-words">
              {item}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-sm text-slate-500">{emptyText}</p>
      )}
    </div>
  );
}

function InsightBlock({ title, items, emptyText }: { title: string; items: string[]; emptyText: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
      <p className="text-sm font-semibold text-slate-900">{title}</p>
      {items.length ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {items.map((item) => (
            <Badge key={item} variant="outline">
              {item}
            </Badge>
          ))}
        </div>
      ) : (
        <p className="mt-3 text-sm text-slate-500">{emptyText}</p>
      )}
    </div>
  );
}

function WarningStack({
  title,
  items,
  accent = "slate",
}: {
  title: string;
  items: string[];
  accent?: "slate" | "amber";
}) {
  return (
    <div
      className={cn(
        "rounded-2xl border px-4 py-4",
        accent === "amber" ? "border-amber-200 bg-amber-50 text-amber-800" : "border-slate-200 bg-slate-50 text-slate-700",
      )}
    >
      <div className="flex items-center gap-2">
        <ShieldAlert className="h-4 w-4" />
        <p className="font-semibold">{title}</p>
      </div>
      <ul className="mt-3 space-y-2 text-sm">
        {items.map((item) => (
          <li key={item}>â€¢ {item}</li>
        ))}
      </ul>
    </div>
  );
}

function InlineLoading({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-500">
      <LoaderCircle className="h-4 w-4 animate-spin text-[#5f9200]" />
      {text}
    </div>
  );
}

function InlineError({ text }: { text: string }) {
  return (
    <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{text}</div>
  );
}

function EmptyInset({ text }: { text: string }) {
  return <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm text-slate-500">{text}</div>;
}

function EmptyAsideState({ text }: { text: string }) {
  return <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm text-slate-500">{text}</div>;
}

function ChipRow({ items, onSelect }: { items: string[]; onSelect: (value: string) => void }) {
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {items.map((item) => (
        <button
          key={item}
          className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 transition hover:border-[#bfe56f] hover:bg-[#effad8] hover:text-[#2f4700]"
          onClick={() => onSelect(item)}
          type="button"
        >
          {item}
        </button>
      ))}
    </div>
  );
}

