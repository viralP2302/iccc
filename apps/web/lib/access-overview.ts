import { type GraphUserResult } from "@/lib/api";
import { type AccessItem, type UserProfile } from "@/lib/mock-data";

export type AccessOverview = {
  applications: AccessItem[];
  infrastructure: AccessItem[];
  licenses: AccessItem[];
};

function normalizeProfile(profile: UserProfile): AccessOverview {
  return {
    applications: profile.currentAccess,
    infrastructure: profile.infrastructureAccess,
    licenses: profile.licenses,
  };
}

function inferByDepartment(department: string | null | undefined, jobTitle: string | null | undefined): AccessOverview {
  const normalizedDepartment = department?.toLowerCase() || "";
  const normalizedTitle = jobTitle?.toLowerCase() || "";

  if (normalizedDepartment.includes("engineering") || normalizedTitle.includes("engineer")) {
    return {
      applications: [
        { app: "GitHub Enterprise", level: "Repo Read", status: "Active", detail: "Core engineering repositories" },
        { app: "Jira Cloud", level: "Developer", status: "Active", detail: "Sprint planning board" },
        { app: "Slack", level: "Standard", status: "Active", detail: "Engineering channels" },
      ],
      infrastructure: [
        { app: "VDI Workspace", level: "Enabled", status: "Active", detail: "Shared engineering desktop" },
        { app: "VPN", level: "MFA Protected", status: "Active", detail: "Private network access" },
        { app: "Kubernetes", level: "Read Only", status: "Active", detail: "Platform namespace visibility" },
      ],
      licenses: [
        { app: "Microsoft 365", level: "E5", status: "Licensed", detail: "Productivity suite" },
        { app: "Cursor", level: "Pro", status: "Licensed", detail: "AI development tools" },
        { app: "Zoom", level: "Licensed", status: "Licensed", detail: "Meetings and calls" },
      ],
    };
  }

  if (normalizedDepartment.includes("student") || normalizedTitle.includes("msc") || normalizedTitle.includes("research")) {
    return {
      applications: [
        { app: "Jira Cloud", level: "Project Contributor", status: "Active", detail: "Course and research backlogs" },
        { app: "Confluence", level: "Editor", status: "Active", detail: "Knowledge base spaces" },
        { app: "Slack", level: "Standard", status: "Active", detail: "Lab collaboration" },
      ],
      infrastructure: [
        { app: "VDI Workspace", level: "Enabled", status: "Active", detail: "Research desktop pool" },
        { app: "VPN", level: "MFA Protected", status: "Active", detail: "Remote campus access" },
        { app: "Storage", level: "Project Share", status: "Active", detail: "Shared research folder" },
      ],
      licenses: [
        { app: "Microsoft 365", level: "A5", status: "Licensed", detail: "Student productivity license" },
        { app: "Zoom", level: "Licensed", status: "Licensed", detail: "Classes and office hours" },
        { app: "JetBrains", level: "Student", status: "Licensed", detail: "IDE subscription" },
      ],
    };
  }

  return {
    applications: [
      { app: "Slack", level: "Standard", status: "Active", detail: "Primary collaboration workspace" },
      { app: "Jira Cloud", level: "Viewer", status: "Active", detail: "Shared project visibility" },
      { app: "Notion", level: "Contributor", status: "Active", detail: "Team docs and notes" },
    ],
    infrastructure: [
      { app: "VDI Workspace", level: "Enabled", status: "Active", detail: "Standard corporate desktop" },
      { app: "VPN", level: "MFA Protected", status: "Active", detail: "Remote secure access" },
    ],
    licenses: [
      { app: "Microsoft 365", level: "E3", status: "Licensed", detail: "Office apps" },
      { app: "Zoom", level: "Licensed", status: "Licensed", detail: "Meetings" },
    ],
  };
}

export function buildAccessOverview(selectedEmployee: GraphUserResult | null, matchedProfile: UserProfile | null): AccessOverview {
  if (matchedProfile) {
    return normalizeProfile(matchedProfile);
  }

  if (!selectedEmployee) {
    return normalizeProfile({
      key: "empty",
      name: "",
      avatar: "",
      email: "",
      department: "",
      manager: "",
      employeeType: "",
      status: "Active",
      currentAccess: [],
      infrastructureAccess: [],
      licenses: [],
    });
  }

  return inferByDepartment(selectedEmployee.department, selectedEmployee.job_title);
}
