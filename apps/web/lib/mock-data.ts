export type RequestStatus = "Pending" | "Approved" | "Rejected" | "In Review" | "Draft";
export type Priority = "Low" | "Medium" | "High" | "Critical";

export type RequestRecord = {
  caseNumber: string;
  employee: string;
  email: string;
  dept: string;
  manager: string;
  employeeType: string;
  accessType: string;
  systemApp: string;
  permissionLevel: string;
  businessJustification: string;
  requestedBy: string;
  submitted: string;
  relativeSubmitted: string;
  assignee: string;
  status: RequestStatus;
  priority: Priority;
  slaDue: string;
  timeRemaining: string;
};

export const requests: RequestRecord[] = [
  {
    caseNumber: "EASYO-141",
    employee: "John Smith",
    email: "john.smith@easyonboard.com",
    dept: "Sales",
    manager: "Emily Carter",
    employeeType: "Full Time",
    accessType: "Salesforce - Read",
    systemApp: "Salesforce",
    permissionLevel: "Read Only",
    businessJustification: "Needs customer account visibility to support the EMEA renewal pipeline.",
    requestedBy: "Emily Carter",
    submitted: "2026-06-04 09:15",
    relativeSubmitted: "2h ago",
    assignee: "Alice Chen",
    status: "Pending",
    priority: "High",
    slaDue: "2026-06-05 09:15",
    timeRemaining: "21h 42m",
  },
  {
    caseNumber: "EASYO-142",
    employee: "Priya Nair",
    email: "priya.nair@easyonboard.com",
    dept: "Engineering",
    manager: "Rahul Mehta",
    employeeType: "Contractor",
    accessType: "GitHub - Write",
    systemApp: "GitHub Enterprise",
    permissionLevel: "Repo Write",
    businessJustification: "Assigned to the identity automation sprint and needs repo contribution access.",
    requestedBy: "Rahul Mehta",
    submitted: "2026-06-04 08:40",
    relativeSubmitted: "2h 35m ago",
    assignee: "David Kim",
    status: "In Review",
    priority: "Medium",
    slaDue: "2026-06-05 12:00",
    timeRemaining: "1d 0h",
  },
  {
    caseNumber: "EASYO-143",
    employee: "Marco Silva",
    email: "marco.silva@easyonboard.com",
    dept: "Finance",
    manager: "Lena Hoffmann",
    employeeType: "Full Time",
    accessType: "NetSuite - Approver",
    systemApp: "NetSuite",
    permissionLevel: "Approver",
    businessJustification: "Backfilling approval coverage during quarter-end close operations.",
    requestedBy: "Lena Hoffmann",
    submitted: "2026-06-04 07:20",
    relativeSubmitted: "4h ago",
    assignee: "Sofia Rivera",
    status: "Approved",
    priority: "Low",
    slaDue: "2026-06-06 17:00",
    timeRemaining: "2d 7h",
  },
  {
    caseNumber: "EASYO-144",
    employee: "Aisha Khan",
    email: "aisha.khan@easyonboard.com",
    dept: "People Ops",
    manager: "Nina Patel",
    employeeType: "Full Time",
    accessType: "Workday - HR Partner",
    systemApp: "Workday",
    permissionLevel: "HR Partner",
    businessJustification: "Requires extended reporting and onboarding workflow permissions.",
    requestedBy: "Nina Patel",
    submitted: "2026-06-04 06:55",
    relativeSubmitted: "5h ago",
    assignee: "Alice Chen",
    status: "Rejected",
    priority: "Medium",
    slaDue: "2026-06-05 18:00",
    timeRemaining: "1d 6h",
  },
  {
    caseNumber: "EASYO-145",
    employee: "Sophie Laurent",
    email: "sophie.laurent@easyonboard.com",
    dept: "Marketing",
    manager: "Daniel Ford",
    employeeType: "Full Time",
    accessType: "Adobe CC - Standard",
    systemApp: "Adobe Creative Cloud",
    permissionLevel: "Standard",
    businessJustification: "Creating launch assets for the July partner campaign.",
    requestedBy: "Daniel Ford",
    submitted: "2026-06-03 19:10",
    relativeSubmitted: "16h ago",
    assignee: "Mia Wong",
    status: "Pending",
    priority: "High",
    slaDue: "2026-06-04 16:00",
    timeRemaining: "4h 10m",
  },
  {
    caseNumber: "EASYO-146",
    employee: "Omar Farouk",
    email: "omar.farouk@easyonboard.com",
    dept: "Support",
    manager: "Kaitlyn Ross",
    employeeType: "Full Time",
    accessType: "Zendesk - Admin",
    systemApp: "Zendesk",
    permissionLevel: "Admin",
    businessJustification: "Covering escalation queue during weekend follow-the-sun rotation.",
    requestedBy: "Kaitlyn Ross",
    submitted: "2026-06-03 18:30",
    relativeSubmitted: "17h ago",
    assignee: "David Kim",
    status: "Draft",
    priority: "Critical",
    slaDue: "2026-06-04 14:00",
    timeRemaining: "2h 10m",
  },
  {
    caseNumber: "EASYO-147",
    employee: "Mei Lin",
    email: "mei.lin@easyonboard.com",
    dept: "Operations",
    manager: "Carlos Vega",
    employeeType: "Full Time",
    accessType: "Jira - Project Admin",
    systemApp: "Jira Cloud",
    permissionLevel: "Project Admin",
    businessJustification: "Owning the identity governance rollout backlog for EASYO.",
    requestedBy: "Carlos Vega",
    submitted: "2026-06-03 17:50",
    relativeSubmitted: "18h ago",
    assignee: "Sofia Rivera",
    status: "Pending",
    priority: "Medium",
    slaDue: "2026-06-05 10:00",
    timeRemaining: "22h 10m",
  },
  {
    caseNumber: "EASYO-148",
    employee: "Noah Bennett",
    email: "noah.bennett@easyonboard.com",
    dept: "Engineering",
    manager: "Rahul Mehta",
    employeeType: "Intern",
    accessType: "AWS Console - Read",
    systemApp: "AWS",
    permissionLevel: "Read Only",
    businessJustification: "Needs infrastructure visibility for observability dashboard work.",
    requestedBy: "Rahul Mehta",
    submitted: "2026-06-03 15:15",
    relativeSubmitted: "20h ago",
    assignee: "Alice Chen",
    status: "In Review",
    priority: "High",
    slaDue: "2026-06-04 23:30",
    timeRemaining: "11h 40m",
  },
  {
    caseNumber: "EASYO-149",
    employee: "Fatima Zahra",
    email: "fatima.zahra@easyonboard.com",
    dept: "Legal",
    manager: "Rebecca Shaw",
    employeeType: "Full Time",
    accessType: "DocuSign - Sender",
    systemApp: "DocuSign",
    permissionLevel: "Sender",
    businessJustification: "Preparing updated partner agreement templates for legal review.",
    requestedBy: "Rebecca Shaw",
    submitted: "2026-06-03 12:30",
    relativeSubmitted: "23h ago",
    assignee: "Mia Wong",
    status: "Approved",
    priority: "Low",
    slaDue: "2026-06-06 09:00",
    timeRemaining: "2d 0h",
  },
  {
    caseNumber: "EASYO-150",
    employee: "Lucas Meyer",
    email: "lucas.meyer@easyonboard.com",
    dept: "Revenue Ops",
    manager: "Emily Carter",
    employeeType: "Full Time",
    accessType: "HubSpot - Analyst",
    systemApp: "HubSpot",
    permissionLevel: "Analyst",
    businessJustification: "Requires attribution reporting access for weekly leadership metrics.",
    requestedBy: "Emily Carter",
    submitted: "2026-06-03 10:05",
    relativeSubmitted: "1d ago",
    assignee: "David Kim",
    status: "Rejected",
    priority: "Medium",
    slaDue: "2026-06-05 15:00",
    timeRemaining: "1d 3h",
  },
];

export type ApprovalRecord = {
  id: string;
  employee: string;
  avatar: string;
  accessRequested: string;
  justificationSnippet: string;
  submittedTime: string;
  slaRemaining: string;
  bucket: "mine" | "pending" | "completed";
  status: "Pending" | "Approved" | "Rejected";
};

export const approvalQueue: ApprovalRecord[] = [
  {
    id: "APR-201",
    employee: "John Smith",
    avatar: "JS",
    accessRequested: "Salesforce - Read",
    justificationSnippet: "Quarter-end renewal calls require customer account visibility.",
    submittedTime: "2h ago",
    slaRemaining: "21h",
    bucket: "mine",
    status: "Pending",
  },
  {
    id: "APR-202",
    employee: "Priya Nair",
    avatar: "PN",
    accessRequested: "GitHub Enterprise - Repo Write",
    justificationSnippet: "Supporting the identity automation sprint and CI fixes.",
    submittedTime: "3h ago",
    slaRemaining: "1d",
    bucket: "mine",
    status: "Pending",
  },
  {
    id: "APR-203",
    employee: "Mei Lin",
    avatar: "ML",
    accessRequested: "Jira Cloud - Project Admin",
    justificationSnippet: "Needs project configuration control for rollout coordination.",
    submittedTime: "5h ago",
    slaRemaining: "22h",
    bucket: "pending",
    status: "Pending",
  },
  {
    id: "APR-204",
    employee: "Omar Farouk",
    avatar: "OF",
    accessRequested: "Zendesk - Admin",
    justificationSnippet: "Weekend escalation coverage needs broader queue permissions.",
    submittedTime: "16h ago",
    slaRemaining: "2h",
    bucket: "pending",
    status: "Pending",
  },
  {
    id: "APR-205",
    employee: "Marco Silva",
    avatar: "MS",
    accessRequested: "NetSuite - Approver",
    justificationSnippet: "Backfill for finance close operations approved this morning.",
    submittedTime: "1d ago",
    slaRemaining: "Done",
    bucket: "completed",
    status: "Approved",
  },
  {
    id: "APR-206",
    employee: "Aisha Khan",
    avatar: "AK",
    accessRequested: "Workday - HR Partner",
    justificationSnippet: "Additional reporting access was denied pending policy review.",
    submittedTime: "1d ago",
    slaRemaining: "Done",
    bucket: "completed",
    status: "Rejected",
  },
];

export type AccessItem = {
  app: string;
  level: string;
  status?: string;
  detail?: string;
};

export type UserProfile = {
  key: string;
  name: string;
  avatar: string;
  email: string;
  department: string;
  manager: string;
  employeeType: string;
  status: string;
  currentAccess: AccessItem[];
  infrastructureAccess: AccessItem[];
  licenses: AccessItem[];
};

export const userProfiles: UserProfile[] = [
  {
    key: "viral",
    name: "Viral Patel",
    avatar: "VP",
    email: "Viral.Patel@inceptionai.ai",
    department: "Student",
    manager: "Faculty Advisor",
    employeeType: "Graduate Researcher",
    status: "Active",
    currentAccess: [
      { app: "Jira Cloud", level: "Project Contributor", status: "Active", detail: "KAN workspace" },
      { app: "Confluence", level: "Editor", status: "Active", detail: "Research spaces" },
      { app: "Slack", level: "Standard", status: "Active", detail: "IAM and lab channels" },
      { app: "Cursor", level: "Pro", status: "Active", detail: "Developer tooling" },
    ],
    infrastructureAccess: [
      { app: "VDI Workspace", level: "Enabled", status: "Active", detail: "Ubuntu ML desktop pool" },
      { app: "VPN", level: "MFA Protected", status: "Active", detail: "Campus secure gateway" },
      { app: "GitHub Enterprise", level: "Repo Write", status: "Active", detail: "IAM Agent repositories" },
    ],
    licenses: [
      { app: "Microsoft 365", level: "A5", status: "Licensed", detail: "Productivity suite" },
      { app: "Zoom", level: "Licensed", status: "Licensed", detail: "Hosted meetings" },
      { app: "JetBrains", level: "Student", status: "Licensed", detail: "IDE subscription" },
    ],
  },
  {
    key: "john",
    name: "John Smith",
    avatar: "JS",
    email: "john.smith@easyonboard.com",
    department: "Sales",
    manager: "Emily Carter",
    employeeType: "Full Time",
    status: "Active",
    currentAccess: [
      { app: "Salesforce", level: "Read Only", status: "Active", detail: "EMEA accounts" },
      { app: "Slack", level: "Standard", status: "Active", detail: "Sales workspace" },
      { app: "Jira Cloud", level: "Viewer", status: "Active", detail: "Go-to-market board" },
      { app: "Zoom", level: "Licensed", status: "Active", detail: "Customer calls" },
    ],
    infrastructureAccess: [
      { app: "VDI Workspace", level: "Standard", status: "Active", detail: "Sales analytics desktop" },
      { app: "VPN", level: "Protected", status: "Active", detail: "Corporate remote access" },
    ],
    licenses: [
      { app: "Microsoft 365", level: "E3", status: "Licensed", detail: "Office apps" },
      { app: "Sales Navigator", level: "Core", status: "Licensed", detail: "Prospecting tools" },
      { app: "Zoom Phone", level: "Standard", status: "Licensed", detail: "Outbound calls" },
    ],
  },
  {
    key: "priya",
    name: "Priya Nair",
    avatar: "PN",
    email: "priya.nair@easyonboard.com",
    department: "Engineering",
    manager: "Rahul Mehta",
    employeeType: "Contractor",
    status: "Active",
    currentAccess: [
      { app: "GitHub Enterprise", level: "Repo Write", status: "Active", detail: "Identity automation repos" },
      { app: "AWS", level: "Read Only", status: "Active", detail: "Observability account" },
      { app: "Slack", level: "Standard", status: "Active", detail: "Engineering workspace" },
      { app: "Notion", level: "Contributor", status: "Active", detail: "Sprint docs" },
      { app: "Jira Cloud", level: "Developer", status: "Active", detail: "Platform backlog" },
    ],
    infrastructureAccess: [
      { app: "VDI Workspace", level: "GPU Enabled", status: "Active", detail: "Model evaluation desktop" },
      { app: "VPN", level: "Protected", status: "Active", detail: "Engineering network" },
      { app: "Kubernetes", level: "Namespace Access", status: "Active", detail: "Identity services namespace" },
    ],
    licenses: [
      { app: "Microsoft 365", level: "E5", status: "Licensed", detail: "Office apps and security" },
      { app: "Cursor", level: "Pro", status: "Licensed", detail: "AI development" },
      { app: "Datadog", level: "Standard", status: "Licensed", detail: "Observability" },
    ],
  },
];

export const budgetHealth = [
  { app: "Salesforce", total: 320, used: 274, utilization: "86%", monthlyCost: "$4,800", waste: "$690" },
  { app: "GitHub", total: 190, used: 168, utilization: "88%", monthlyCost: "$2,660", waste: "$310" },
  { app: "Jira", total: 210, used: 173, utilization: "82%", monthlyCost: "$1,450", waste: "$260" },
  { app: "Zoom", total: 240, used: 184, utilization: "77%", monthlyCost: "$1,220", waste: "$340" },
  { app: "Slack", total: 410, used: 352, utilization: "86%", monthlyCost: "$1,980", waste: "$220" },
  { app: "Adobe", total: 68, used: 44, utilization: "65%", monthlyCost: "$290", waste: "$140" },
];

export const unusedAccess = [
  { employee: "Sophie Laurent", app: "Adobe", lastUsed: "2026-04-28", daysInactive: 37, licenseCost: "$56", action: "Revoke Access" },
  { employee: "Noah Bennett", app: "AWS", lastUsed: "2026-05-01", daysInactive: 34, licenseCost: "$74", action: "Revoke Access" },
  { employee: "Fatima Zahra", app: "DocuSign", lastUsed: "2026-04-21", daysInactive: 44, licenseCost: "$42", action: "Revoke Access" },
  { employee: "Lucas Meyer", app: "HubSpot", lastUsed: "2026-04-16", daysInactive: 49, licenseCost: "$88", action: "Revoke Access" },
];

export const riskCards = [
  { label: "Over-privileged users", value: "12", severity: "Warning" },
  { label: "Orphaned accounts", value: "4", severity: "Severe" },
  { label: "Expired temp access", value: "7", severity: "Warning" },
];

export const topRisks = [
  { employee: "Omar Farouk", issue: "Zendesk admin access without manager attestation", severity: "Severe" },
  { employee: "Mei Lin", issue: "Jira project admin role across 8 projects", severity: "Warning" },
  { employee: "Noah Bennett", issue: "AWS read access still active after internship end date", severity: "Severe" },
  { employee: "John Smith", issue: "Salesforce license inactive but still assigned", severity: "Healthy" },
];

export const recommendations = [
  { app: "Adobe Creative Cloud", issue: "24 seats inactive for 30+ days", affectedUsers: 24, saving: "$6,720/year" },
  { app: "Zoom", issue: "56 licensed seats used only for basic meetings", affectedUsers: 56, saving: "$5,040/year" },
  { app: "Salesforce", issue: "17 duplicate sandbox viewers", affectedUsers: 17, saving: "$4,080/year" },
  { app: "HubSpot", issue: "8 analyst seats assigned to ex-project members", affectedUsers: 8, saving: "$3,360/year" },
  { app: "GitHub Enterprise", issue: "12 dormant contractor licenses", affectedUsers: 12, saving: "$4,400/year" },
];

export const auditEntries = [
  { timestamp: "2026-06-04 10:41:08", actor: "Alice Chen", action: "Approved Access", resource: "EASYO-141", details: "Approved Salesforce read access", ip: "10.2.18.44" },
  { timestamp: "2026-06-04 10:28:14", actor: "David Kim", action: "Assigned Case", resource: "EASYO-142", details: "Assigned to Engineering queue", ip: "10.2.18.31" },
  { timestamp: "2026-06-04 10:12:03", actor: "OpenClaw Intake", action: "Created Draft", resource: "EASYO-146", details: "Initial intake message converted to draft case", ip: "172.16.14.19" },
  { timestamp: "2026-06-04 09:59:21", actor: "Mia Wong", action: "Rejected Access", resource: "EASYO-144", details: "Missing data minimization attestation", ip: "10.2.18.52" },
  { timestamp: "2026-06-04 09:47:45", actor: "Sofia Rivera", action: "Viewed Graph Evidence", resource: "EASYO-143", details: "Opened evidence bundle for finance approval", ip: "10.2.18.26" },
  { timestamp: "2026-06-04 09:33:12", actor: "Viral Patel", action: "Export Attempted", resource: "Audit Log", details: "Requested CSV export preview", ip: "10.2.18.10" },
  { timestamp: "2026-06-04 09:15:54", actor: "Emily Carter", action: "Submitted Access Request", resource: "EASYO-141", details: "Requested Salesforce read access", ip: "10.2.17.90" },
  { timestamp: "2026-06-04 08:41:32", actor: "Rahul Mehta", action: "Submitted Access Request", resource: "EASYO-142", details: "Requested GitHub repo write access", ip: "10.2.17.22" },
  { timestamp: "2026-06-04 08:05:18", actor: "Nina Patel", action: "Comment Added", resource: "EASYO-144", details: "Added updated HR justification note", ip: "10.2.17.88" },
  { timestamp: "2026-06-04 07:56:40", actor: "Alice Chen", action: "SLA Escalated", resource: "EASYO-145", details: "Sent escalation to approver group", ip: "10.2.18.44" },
  { timestamp: "2026-06-04 07:31:11", actor: "Carlos Vega", action: "Submitted Access Request", resource: "EASYO-147", details: "Requested Jira project admin role", ip: "10.2.17.73" },
  { timestamp: "2026-06-04 06:58:07", actor: "Mia Wong", action: "Rejected Access", resource: "EASYO-150", details: "Denied HubSpot analyst request", ip: "10.2.18.52" },
  { timestamp: "2026-06-03 19:11:44", actor: "Daniel Ford", action: "Submitted Access Request", resource: "EASYO-145", details: "Requested Adobe CC standard license", ip: "10.2.17.46" },
  { timestamp: "2026-06-03 18:32:57", actor: "OpenClaw Intake", action: "Created Draft", resource: "EASYO-146", details: "Draft case created from Slack intake", ip: "172.16.14.19" },
  { timestamp: "2026-06-03 17:52:19", actor: "Carlos Vega", action: "Submitted Access Request", resource: "EASYO-147", details: "Requested Jira project admin role", ip: "10.2.17.73" },
];

export const assistantMessages = [
  { id: "m1", role: "assistant" as const, content: "I found three IAM requests that need attention today, including one Salesforce access request close to SLA breach." },
  { id: "m2", role: "user" as const, content: "Show me John Smith's current access and whether his Salesforce request is still pending." },
  { id: "m3", role: "assistant" as const, content: "John Smith currently has Salesforce read access pending approval, along with Slack, Jira Viewer, and Zoom licensed access." },
];

