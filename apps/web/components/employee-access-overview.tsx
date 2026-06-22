"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  Briefcase,
  Building2,
  CircleHelp,
  Cloud,
  FolderKanban,
  Github,
  Globe,
  KeyRound,
  Laptop,
  MessageSquare,
  MonitorSmartphone,
  ShieldCheck,
  Video,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { formatDateTime, type DeviceEvidence, type EntitlementItem } from "@/lib/api";

type AccessOverview = {
  applications: EntitlementItem[];
  infrastructure: EntitlementItem[];
  licenses: EntitlementItem[];
};

const sections: Array<{
  key: keyof AccessOverview;
  title: string;
  subtitle: string;
  badgeVariant: "indigo" | "blue" | "green";
}> = [
  { key: "applications", title: "Application Access", subtitle: "Business apps and SaaS roles", badgeVariant: "indigo" },
  { key: "infrastructure", title: "VDI & Infrastructure", subtitle: "Workspace, network, and platform access", badgeVariant: "blue" },
  { key: "licenses", title: "Licenses", subtitle: "Assigned paid seats and subscriptions", badgeVariant: "green" },
];

const iconMap = [
  { test: /jira/i, icon: FolderKanban },
  { test: /confluence|sharepoint|springer|primo|openathens/i, icon: Building2 },
  { test: /slack|teams/i, icon: MessageSquare },
  { test: /zoom|webex/i, icon: Video },
  { test: /github/i, icon: Github },
  { test: /aws|azure|cloud|campusnexus|oracle/i, icon: Cloud },
  { test: /vpn|zpa|zscaler/i, icon: ShieldCheck },
  { test: /vdi|desktop|w365|cloud pc/i, icon: MonitorSmartphone },
  { test: /chatgpt|claude|copilot|cursor|ai/i, icon: Bot },
  { test: /license|m365|microsoft|enterprise|entra/i, icon: KeyRound },
  { test: /canva|inteum|pitchbook|sheerid|inspira|jamf/i, icon: Briefcase },
];

function getItemIcon(name: string) {
  return iconMap.find((entry) => entry.test.test(name))?.icon || Globe;
}

function getSourceLabel(source: string | null) {
  if (!source) return "Graph evidence";
  if (source === "appRoleAssignments") return "Entra app role assignment";
  if (source === "licenseDetails") return "Microsoft license details";
  if (source === "direct_group") return "Direct group membership";
  if (source === "transitive_group") return "Inherited group membership";
  if (source === "registeredDevices") return "Registered device evidence";
  if (source === "ownedDevices") return "Owned device evidence";
  return source;
}

function getDescription(item: EntitlementItem) {
  if (item.detail) return item.detail;
  if (item.source === "licenseDetails") return "License assignment returned by Microsoft Graph.";
  if (item.source === "appRoleAssignments") return "Application assignment returned by Microsoft Entra.";
  if (item.source?.includes("group")) return "Access inferred from group membership evidence.";
  return "Evidence returned by Microsoft Graph.";
}

export function EmployeeAccessOverview({ overview, compact = false }: { overview: AccessOverview; compact?: boolean }) {
  const [activeItem, setActiveItem] = useState<EntitlementItem | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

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

  const ActiveIcon = useMemo(() => (activeItem ? getItemIcon(activeItem.app) : null), [activeItem]);

  return (
    <div className="space-y-4">
      {activeItem ? (
        <div
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/28 p-4 backdrop-blur-md"
          role="dialog"
          onClick={() => setActiveItem(null)}
        >
          <div
            className="max-h-[88vh] w-full max-w-5xl overflow-y-auto rounded-[28px] border border-indigo-100 bg-white/95 p-5 shadow-[0_30px_120px_rgba(15,23,42,0.28)] backdrop-blur"
            ref={panelRef}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-white">
                  {ActiveIcon ? <ActiveIcon className="h-5 w-5" /> : null}
                </div>
                <div>
                  <p className="text-lg font-semibold text-slate-950">{activeItem.app}</p>
                  <p className="mt-1 text-sm text-slate-600">{getDescription(activeItem)}</p>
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
              <Info label="Evidence Source" value={getSourceLabel(activeItem.source)} />
              <Info label="Access Type" value={activeItem.level || "Not available"} />
              <Info label="Assigned To" value={activeItem.assigned_to || "Not returned by Graph"} />
              <Info label="Recorded At" value={activeItem.recorded_at ? formatDateTime(activeItem.recorded_at) : "Not returned by Graph"} />
              <Info label="Confidence" value={activeItem.confidence || "Unknown"} />
              <Info label="Status" value={activeItem.status || "Unknown"} />
              <Info label="Last Used" value="Not available from current Graph evidence" />
              <Info label="Provisioned By" value="Not available from current Graph evidence" />
            </div>

            {activeItem.device_details?.length ? (
              <div className="mt-5">
                <p className="text-sm font-semibold text-slate-900">Device details</p>
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  {activeItem.device_details.map((device) => (
                    <DeviceCard device={device} key={device.id ?? `${device.name}-${device.source}`} />
                  ))}
                </div>
              </div>
            ) : null}

            {activeItem.reference_id ? (
              <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Reference ID</p>
                <p className="mt-1 break-all text-sm text-slate-700">{activeItem.reference_id}</p>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      <div className={cn("grid gap-4", compact ? "lg:grid-cols-2 2xl:grid-cols-3" : "xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)]")}>
        {sections.map((section) => (
          <div key={section.key} className="min-w-0 overflow-hidden rounded-2xl border border-gray-200 bg-slate-50/85 p-4 backdrop-blur-sm">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-semibold text-slate-900">{section.title}</p>
                <p className="mt-1 text-xs text-slate-500">{section.subtitle}</p>
              </div>
              <Badge variant={section.badgeVariant}>{overview[section.key].length}</Badge>
            </div>

            <div className="mt-4 grid gap-3">
              {overview[section.key].length > 0 ? (
                overview[section.key].map((item) => (
                  <AccessRow
                    compact={compact}
                    item={item}
                    key={`${section.key}-${item.app}-${item.reference_id ?? item.detail ?? item.level}`}
                    onClick={() => setActiveItem(item)}
                    selected={activeItem?.app === item.app && activeItem?.reference_id === item.reference_id}
                  />
                ))
              ) : (
                <div className="rounded-xl border border-dashed border-gray-200 bg-white px-3 py-4 text-sm text-slate-500">
                  No entitlements mapped for this section yet.
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function AccessRow({ item, onClick, selected, compact = false }: { item: EntitlementItem; onClick: () => void; selected: boolean; compact?: boolean }) {
  const Icon = getItemIcon(item.app);

  return (
    <button
      className={cn(
        "min-w-0 overflow-hidden rounded-2xl border bg-white px-4 py-4 text-left shadow-sm shadow-slate-100 transition",
        selected ? "border-indigo-200 ring-2 ring-indigo-100" : "border-white hover:border-indigo-100 hover:shadow-[0_12px_30px_rgba(15,23,42,0.06)]",
      )}
      onClick={onClick}
      type="button"
    >
      <div className={cn("flex gap-3", compact ? "flex-col" : "flex-col sm:flex-row sm:items-start sm:justify-between")}>
        <div className="flex min-w-0 items-start gap-3">
          <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-slate-100 text-slate-700">
            <Icon className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <p className={cn("font-semibold text-slate-900", compact ? "break-words" : "truncate")}>{item.app}</p>
            <p className="mt-1 break-words text-sm text-slate-500">{item.detail || getSourceLabel(item.source)}</p>
          </div>
        </div>
        <Badge className={cn("max-w-full whitespace-normal break-words text-left", compact ? "self-start" : "sm:max-w-[140px] sm:text-right")} variant="outline">
          {item.level}
        </Badge>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {item.status ? <Badge variant="gray">{item.status}</Badge> : null}
        {item.recorded_at ? (
          <Badge className="max-w-full whitespace-normal break-words" variant="outline">
            Recorded {formatDateTime(item.recorded_at)}
          </Badge>
        ) : null}
        {!item.recorded_at ? (
          <Badge className="max-w-full whitespace-normal break-words" variant="outline">
            Recorded date unavailable
          </Badge>
        ) : null}
      </div>
    </button>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-800">{value}</p>
    </div>
  );
}

function DeviceCard({ device }: { device: DeviceEvidence }) {
  const metadata = [
    device.operating_system ? `${device.operating_system}${device.operating_system_version ? ` ${device.operating_system_version}` : ""}` : null,
    device.trust_type,
    device.profile_type,
  ].filter(Boolean);

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-medium text-slate-900">{device.name}</p>
          <p className="mt-1 text-sm text-slate-500">{metadata.length ? metadata.join(" • ") : "Basic device metadata unavailable"}</p>
        </div>
        <Badge variant="outline">{device.source === "ownedDevices" ? "Owned" : "Registered"}</Badge>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <MiniInfo label="Managed" value={device.is_managed == null ? "Unknown" : device.is_managed ? "Yes" : "No"} />
        <MiniInfo label="Compliant" value={device.is_compliant == null ? "Unknown" : device.is_compliant ? "Yes" : "No"} />
        <MiniInfo
          label="Last sign-in"
          value={device.last_sign_in_at ? formatDateTime(device.last_sign_in_at) : "Not returned by Graph"}
        />
        <MiniInfo label="Device ID" value={device.id || "Unavailable"} mono />
      </div>
    </div>
  );
}

function MiniInfo({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className={cn("mt-1 text-sm text-slate-800", mono && "break-all font-mono text-xs")}>{value}</p>
    </div>
  );
}
