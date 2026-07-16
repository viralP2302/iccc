export type CaseRecord = {
  id: string;
  case_number: string;
  jira_ticket_id: string | null;
  jira_ticket_url: string | null;
  request_type: string;
  workflow_type: string | null;
  status: string;
  priority: string;
  workflow_payload_json: Record<string, unknown> | null;
  draft_payload: Record<string, unknown> | null;
  current_step: number;
  employee_email: string;
  employee_name: string;
  employee_department: string | null;
  employee_job_title: string | null;
  application: string | null;
  permission_level: string | null;
  duration_type: string;
  access_expiry: string | null;
  business_justification: string | null;
  requested_by_email: string;
  requested_by_name: string;
  assigned_to_email: string | null;
  assigned_to_name: string | null;
  approved_by_email: string | null;
  rejection_reason: string | null;
  sla_due_at: string | null;
  sla_breached: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type DashboardStats = {
  total_requests: number;
  pending_count: number;
  approved_today: number;
  sla_breaches: number;
  onboarded_30d: number;
  offboarded_30d: number;
};

export type DashboardTeamMember = {
  upn: string;
  display_name: string;
  job_title: string;
  department: string;
  apps_count: number;
  groups_count: number;
  risk_level: "high" | "medium" | "low";
  risk_score: number;
  cost_monthly: number;
  waste_monthly: number;
  last_sign_in: string | null;
  days_since_signin: number | null;
};

export type DashboardIntelligence = {
  briefing: string;
  generated_at: string;
  data_source?: "direct_reports" | "configured_fallback" | "direct_reports_empty";
  source_note?: string;
  stats: {
    total_reports: number;
    high_risk_count: number;
    waste_monthly: number;
    pending_approvals: number;
  };
  team: DashboardTeamMember[];
};

export type AuditLogRecord = {
  id: string;
  timestamp: string;
  actor_email: string;
  actor_name: string;
  action: string;
  resource: string;
  details: string | null;
  ip_address: string | null;
  status: string;
};

export type AuditActionType =
  | "access_granted"
  | "access_removed"
  | "case_created"
  | "case_approved"
  | "case_rejected"
  | "notification"
  | "config_change"
  | "other";

export type AuditRiskLevel = "high" | "medium" | "low";

export type AuditTimelineLog = {
  id: string;
  timestamp: string;
  source: string;
  action: string;
  action_type: AuditActionType;
  actor: string;
  target_user: string;
  resource: string;
  case_number: string;
  risk_level: AuditRiskLevel;
  status: "success" | "pending" | "failed";
  details: string;
};

export type AuditLogsResponse = {
  logs: AuditTimelineLog[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

export type AuditStatsResponse = {
  total_actions_today: number;
  access_granted_today: number;
  access_removed_today: number;
  high_risk_events: number;
  pending_reviews: number;
  sources: Record<string, number>;
};

// ----- Application Access Review -----
export type AppReviewScope = "sso_enabled" | "all_applications";
export type AppReviewDecisionValue = "approve" | "reject" | "move_group";

export type AppReviewOwner = {
  display_name: string;
  email?: string | null;
};

export type AppReviewCampaignSummary = {
  id: string;
  name: string;
  app_scope: AppReviewScope;
  status: string;
  created_by_email: string;
  created_by_name: string;
  due_date: string | null;
  app_count: number;
  snapshot_started_at: string | null;
  snapshot_completed_at: string | null;
  snapshot_error: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  item_count: number;
  decided_count: number;
  reject_count: number;
  move_count: number;
  pending_remediation_count: number;
  progress_pct: number;
  enabled_app_count: number;
  disabled_app_count: number;
  reviewed_app_count: number;
  pending_app_count: number;
  flagged_app_count: number;
  resolved_count: number;
  sso_type_breakdown: Record<string, number>;
  app_source_breakdown: Record<string, number>;
};

export type AppReviewItem = {
  id: string;
  campaign_id: string;
  app_review_app_id: string;
  principal_type: "user" | "group";
  principal_id: string | null;
  principal_display_name: string;
  principal_email: string | null;
  app_role_id: string | null;
  app_role_name: string | null;
  app_role_tier: "privileged" | "standard" | "default_access";
  access_type: "direct_user" | "group_assignment";
  assignment_id: string | null;
  group_member_count: number | null;
  privileged_pim: boolean;
  decision: AppReviewDecisionValue | null;
  decision_note: string | null;
  move_target_group: string | null;
  approver_email: string | null;
  approver_name: string | null;
  decided_by_email: string | null;
  decided_at: string | null;
  remediation_case_number: string | null;
  remediation_executed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type AppReviewAppSummary = {
  id: string;
  campaign_id: string;
  sp_object_id: string;
  app_id: string | null;
  display_name: string;
  sso_mode: string | null;
  sso_type: string | null;
  app_source: string | null;
  account_enabled: boolean | null;
  owners: AppReviewOwner[];
  owner_resolved: boolean;
  direct_user_count: number;
  group_count: number;
  item_count: number;
  decided_count: number;
  risk_flags: string[];
  risk_level: string;
  classification: AppClassification | null;
  classification_reasons: ClassificationReason[];
  status: string;
  progress_pct: number;
  removal_case_number: string | null;
};

export type AppClassification = "safe" | "flag" | "manual";

export type ClassificationReason = {
  key: string;
  label: string;
  severity: string;
  outcome: string;
};

export type AppReviewUsageResponse = {
  app_id: string;
  status: string;
  error: string | null;
  last_by_user: Record<string, string>;
};

export type AppReviewPermissionsResponse = {
  app_id: string;
  status: string;
  error: string | null;
  delegated_scopes: string[];
  app_permissions: Array<{ resource: string; count: number }>;
};

export type AppReviewSignInEvent = {
  created_at: string | null;
  success: boolean | null;
  ip: string | null;
  client_app: string | null;
  device: string | null;
  location: string | null;
};

export type AppReviewUserActivityResponse = {
  status: string;
  error: string | null;
  user: {
    id: string | null;
    display_name: string | null;
    email: string | null;
    account_enabled: boolean | null;
    created_at: string | null;
    last_sign_in_overall: string | null;
    last_non_interactive: string | null;
    error: string | null;
  } | null;
  app_signins: {
    status: string;
    error: string | null;
    count: number;
    capped: boolean;
    last: string | null;
    recent: AppReviewSignInEvent[];
  };
  directory_roles: AppReviewRoleSection;
  pim_eligible_roles: AppReviewRoleSection;
};

export type AppReviewRoleCapability = {
  name: string;
  description: string | null;
  privileged: boolean | null;
  is_builtin: boolean | null;
  action_count: number;
  capabilities: string[];
  assigned_via: string[];
};

export type AppReviewRoleSection = {
  status: string;
  error: string | null;
  roles: string[];
  details: AppReviewRoleCapability[];
};

export type AppReviewAppDetail = AppReviewAppSummary & {
  campaign: AppReviewCampaignSummary;
  direct_users: AppReviewItem[];
  groups: AppReviewItem[];
};

export type AppReviewCampaignDetail = AppReviewCampaignSummary & {
  apps: AppReviewAppSummary[];
};

export type AppReviewCampaignStatus = {
  id: string;
  status: string;
  app_count: number;
  snapshot_started_at: string | null;
  snapshot_completed_at: string | null;
  snapshot_error: string | null;
  built: boolean;
};

export type AppReviewMemberDecisionValue = "approve" | "make_direct" | "remove";

export type AppReviewGroupMember = {
  id: string | null;
  display_name: string;
  email: string | null;
  decision: AppReviewMemberDecisionValue | null;
  decision_note: string | null;
  remediation_case_number: string | null;
  approver_email: string | null;
  approver_name: string | null;
  decided_by_email: string | null;
  decided_at: string | null;
};

export type AppReviewMemberDecisionResponse = {
  member_id: string;
  decision: AppReviewMemberDecisionValue;
  decision_note: string | null;
  remediation_case_number: string | null;
  approver_email: string | null;
  approver_name: string | null;
  decided_by_email: string | null;
  decided_at: string | null;
};

export type AppReviewGroupMembersResponse = {
  item_id: string;
  group: string;
  status: string;
  error: string | null;
  count: number;
  members: AppReviewGroupMember[];
};

export type AppReviewCreatePayload = {
  name: string;
  app_scope: AppReviewScope;
  due_date?: string | null;
};

export type AppReviewDecisionPayload = {
  decisions: Array<{
    item_id: string;
    decision: AppReviewDecisionValue;
    note?: string | null;
    move_target_group?: string | null;
    approver_email?: string | null;
    approver_name?: string | null;
  }>;
};

// --- Scheduled reviews: app catalog, schedules, runs, security rules --- //
export type CatalogApp = {
  sp_object_id: string;
  app_id: string | null;
  display_name: string;
  sso_type: string | null;
  app_source: string | null;
  account_enabled: boolean | null;
};

export type AppCatalogResponse = {
  synced_at: string | null;
  count: number;
  apps: CatalogApp[];
};

export type ReviewCadence =
  | "one_time"
  | "every_2_days"
  | "monthly"
  | "every_3_months"
  | "every_6_months"
  | "yearly";

export type NotificationChannelResult = {
  ok: boolean;
  message: string;
};

export type ReviewScheduleTestNotifyResult = {
  owner_email: string;
  teams: NotificationChannelResult;
  email: NotificationChannelResult;
};

export type ReviewScheduleRun = {
  id: string;
  campaign_id: string | null;
  trigger_type: string;
  triggered_at: string;
  status: string;
  safe_count: number;
  flag_count: number;
  manual_count: number;
  error: string | null;
};

export type ReviewScheduleApp = {
  sp_object_id: string;
  app_id: string | null;
  display_name: string;
};

export type ReviewScheduleSummary = {
  id: string;
  name: string;
  owner_email: string;
  owner_name: string;
  cadence: ReviewCadence;
  start_date: string;
  next_run_at: string | null;
  last_run_at: string | null;
  status: string;
  app_count: number;
  run_count: number;
  completed_run_count: number;
  created_by_email: string;
  created_by_name: string;
  created_at: string;
  latest_run: ReviewScheduleRun | null;
};

export type ReviewScheduleDetail = ReviewScheduleSummary & {
  apps: ReviewScheduleApp[];
  runs: ReviewScheduleRun[];
};

export type ReviewScheduleCreatePayload = {
  name: string;
  owner_email: string;
  owner_name: string;
  cadence: ReviewCadence;
  start_date: string;
  apps: ReviewScheduleApp[];
};

export type ReviewScheduleUpdatePayload = {
  name?: string;
  status?: "active" | "paused" | "completed";
  cadence?: ReviewCadence;
};

export type SecurityRule = {
  id: string;
  key: string;
  label: string;
  description: string | null;
  enabled: boolean;
  severity: "high" | "medium" | "low";
  outcome: "flag" | "manual" | "safe";
  threshold: number | null;
  updated_by_email: string | null;
  updated_at: string;
};

export type SecurityRuleUpdatePayload = {
  enabled?: boolean;
  severity?: "high" | "medium" | "low";
  outcome?: "flag" | "manual" | "safe";
  threshold?: number | null;
};

export type NotificationItem = {
  id: string;
  created_at: string;
  title: string;
  message: string;
  action: string;
  status: string;
  direction: "sent" | "received" | "system";
  channel: "teams" | "system";
  case_number: string | null;
  case_status: string | null;
  actor_email: string | null;
  actor_name: string | null;
  recipient_email: string | null;
  recipient_name: string | null;
  jira_ticket_url: string | null;
  href: string | null;
};

export type NotificationFeed = {
  items: NotificationItem[];
};

export type GraphUserResult = {
  id: string;
  display_name: string;
  email: string;
  job_title: string | null;
  department: string | null;
  office_location: string | null;
  phone: string | null;
  account_enabled: boolean | null;
};

export type GraphManagerResult = {
  success: boolean;
  display_name: string | null;
  email: string | null;
  job_title: string | null;
  error: string | null;
};

export type EntitlementItem = {
  app: string;
  level: string;
  status: string | null;
  detail: string | null;
  source: string | null;
  confidence: string | null;
  recorded_at: string | null;
  assigned_to: string | null;
  reference_id: string | null;
  device_details?: DeviceEvidence[];
};

export type DeviceEvidence = {
  id: string | null;
  name: string;
  operating_system: string | null;
  operating_system_version: string | null;
  trust_type: string | null;
  is_managed: boolean | null;
  is_compliant: boolean | null;
  last_sign_in_at: string | null;
  approximate_last_sign_in_at: string | null;
  profile_type: string | null;
  source: string | null;
};

export type UserEntitlements = {
  profile: GraphUserResult;
  applications: EntitlementItem[];
  infrastructure: EntitlementItem[];
  licenses: EntitlementItem[];
  evidence_summary: {
    direct_group_count: number;
    transitive_group_count: number;
    classified_group_count: number;
    license_count: number;
    app_role_assignment_count: number;
    registered_device_count: number;
    owned_device_count: number;
    warnings: string[];
    statuses: Record<string, string>;
  };
  raw_evidence?: {
    direct_groups: EntitlementItem[];
  } | null;
};

export type RemovalSourceType = "direct_app_assignment" | "group_inherited_access" | "license_bundle" | "infrastructure_access";

export type RemovalOption = {
  id: string;
  label: string;
  source_type: RemovalSourceType;
  source: string | null;
  confidence: string | null;
  recommended_action: string;
  impact_summary: string;
  warnings: string[];
  graph_reference_id: string | null;
  group_name: string | null;
  group_id: string | null;
  group_owner_names: string[];
  group_owner_emails: string[];
  group_member_count: number | null;
  raw_detail: string | null;
  assignment_source: string | null;
  included_services: Array<Record<string, unknown>>;
  consumed_units: number | null;
  prepaid_units: Record<string, unknown> | null;
  last_used_at: string | null;
  days_inactive: number | null;
  usage_status: "active" | "dormant" | "unknown";
  usage_source: string | null;
  usage_note: string | null;
  revoke_priority: "high" | "medium" | "low";
};

export type RemovalUsageMeta = {
  available: boolean;
  source: string | null;
  message: string | null;
  lookback_days: number;
  dormant_threshold_days: number;
  dormant_count: number;
};

export type UserRemovalOptions = {
  profile: GraphUserResult;
  options: RemovalOption[];
  summary: {
    total: number;
    direct_app_assignment: number;
    group_inherited_access: number;
    license_bundle: number;
    infrastructure_access: number;
  };
  usage?: RemovalUsageMeta | null;
};

export type GraphCapabilities = {
  token_acquired: boolean;
  capabilities: Record<string, { available: boolean; message: string | null }>;
};

export type EntitlementSourceType = "direct_app_assignment" | "group_membership" | "license_bundle" | "directory_role" | "platform_access";

export type EntitlementSource = {
  id: string;
  resource_name: string;
  source_type: EntitlementSourceType;
  source_name: string | null;
  source_id: string | null;
  is_directly_removable: boolean;
  recommended_action: string;
  impact_summary: string;
  approver_hint: string;
  group_owner_names: string[];
  group_owner_emails: string[];
  group_member_count: number | null;
  graph_evidence: Record<string, unknown>;
};

export type UserEntitlementSources = {
  profile: GraphUserResult;
  entitlements: EntitlementSource[];
  summary: {
    total: number;
    direct_app_assignment: number;
    group_membership: number;
    license_bundle: number;
    directory_role: number;
    platform_access: number;
  };
};

export type CostOptimizationApp = {
  app: string;
  source: string | null;
  assigned_to: string | null;
  recorded_at: string | null;
  last_used_at: string | null;
  days_inactive: number | null;
  monthly_cost_usd: number | null;
  estimated_monthly_waste_usd: number;
  status: string;
  confidence: string | null;
  reference_id: string | null;
  notes: string | null;
  usage_source: string | null;
  matched_app_name: string | null;
  matched_resource_name: string | null;
  matched_app_sign_in: boolean | null;
  usage_confidence: string | null;
  detail: string | null;
  device_details: DeviceEvidence[];
  source_type: string | null;
  cleanup_path: string | null;
  is_directly_removable: boolean;
  impact_summary: string | null;
  approver_hint: string | null;
  included_services: Array<Record<string, unknown>>;
  assignment_source: string | null;
  source_id?: string | null;
  source_name?: string | null;
  assignment_type?: string | null;
  assigned_by_group_id?: string | null;
  assigned_by_group_name?: string | null;
  sku_id?: string | null;
  sku_part_number?: string | null;
  service_plan_names?: string[];
  pricing_source?: "finance_approved" | "estimated" | "unknown" | string | null;
  pricing_confidence?: "high" | "medium" | "low" | "none" | string | null;
  recommendation?: string | null;
  cleanup_route?: string | null;
  can_estimate_savings?: boolean;
  is_finance_approved_price?: boolean;
};

export type UserCostOptimization = {
  profile: GraphUserResult;
  summary: {
    monthly_cost_total: number;
    potential_monthly_savings: number;
    potential_annual_savings: number;
    inactive_app_count: number;
    assigned_app_count: number;
    warnings: string[];
    optimization_priority: string;
    usage_signal: string;
    priced_assignment_count?: number;
    unpriced_assignment_count?: number;
    finance_approved_monthly_total?: number;
    estimated_monthly_total?: number;
    unknown_monthly_total?: number | null;
    usage_verified_count?: number;
    usage_unknown_count?: number;
    report_period?: string | null;
    data_freshness_at?: string | null;
  };
  apps: CostOptimizationApp[];
};

export type InfrastructureCostSubscription = {
  subscription_id: string;
  tenant_key?: string;
  name: string;
  state: string;
  product_group: string;
  environment: string;
  is_tagged: boolean;
    is_active: boolean;
    first_seen_at: string | null;
    last_seen_at: string | null;
    state_changed_at?: string | null;
    disabled_since_at?: string | null;
    disabled_days?: number | null;
    cost_snapshot_at?: string | null;
    cost_usd: number;
  currency: string;
  is_waste_signal: boolean;
  waste_reason: string | null;
  potential_savings?: number | null;
  waste_resource_count?: number | null;
  enrollment_account_name?: string | null;
  owner_email?: string | null;
  notes?: string | null;
  tagged_by?: string | null;
  tagged_at?: string | null;
};

export type InfrastructureCostGroup = {
  group: string;
  total_cost: number;
  sub_count: number;
};

export type InfrastructureCostEnvironment = {
  env: string;
  total_cost: number;
  sub_count: number;
};

export type InfrastructureCostOverview = {
  total_cost_usd: number;
  enabled_count: number;
  disabled_count: number;
  untagged_count: number;
  subscriptions: InfrastructureCostSubscription[];
  by_product_group: InfrastructureCostGroup[];
  by_environment: InfrastructureCostEnvironment[];
  waste_signals: InfrastructureCostSubscription[];
  last_synced: string | null;
  cache_age_minutes: number | null;
  syncing: boolean;
  currency: string;
  potential_savings_usd?: number;
  analyzed_subscription_count?: number;
  range_label?: string;
  range_start?: string;
  range_end?: string;
  range_category?: "billing" | "usage";
  data_source?: "cache" | "azure_live" | "cache_stale";
  is_custom_range?: boolean;
  throttled?: boolean;
};

export type CostTenant = {
  key: string;
  label: string;
  is_primary: boolean;
  subscription_count: number;
};

export type CostTenantList = {
  tenants: CostTenant[];
  multi_tenant: boolean;
  primary_key: string;
};

export type CostTrendInsights = {
  current_cost: number;
  previous_cost: number | null;
  change_amount: number | null;
  change_percent: number | null;
  projected_month_end: number;
  projected_delta?: number | null;
  projection_method: string;
  confidence: string;
  warnings: string[];
};

export type OrgCostTrend = {
  trend: Array<{ billing_period: string; cost_usd: number }>;
  insights: CostTrendInsights;
  currency: string;
};

export type GpuInventoryItem = {
  resource_id: string;
  name: string;
  subscription_id: string;
  subscription_name: string;
  location: string | null;
  vm_size: string | null;
  power_state: string | null;
  is_running: boolean;
  is_idle: boolean;
  idle_reason: string | null;
  cost_mtd: number;
  cpu_avg_30d: number | null;
  days_idle: number | null;
};

export type GpuMeterSpend =
  | { available: false }
  | {
      available: true;
      true_total_usd: number;
      inventory_total_usd: number;
      unattributed_usd: number;
      by_subscription: Array<{ subscription: string; cost_usd: number }>;
      by_meter: Array<{ meter: string; cost_usd: number }>;
    };

export type GpuInventory = {
  items: GpuInventoryItem[];
  total_cost_usd: number;
  gpu_vm_count: number;
  running_count: number;
  idle_count: number;
  idle_cost_usd: number;
  subscription_count: number;
  by_region: Array<{ region: string; cost_usd: number }>;
  by_subscription: Array<{ subscription: string; cost_usd: number }>;
  meter_spend?: GpuMeterSpend;
  currency: string;
};

export type SaaSPurchase = {
  id: string;
  name: string;
  publisher_id?: string | null;
  offer_id?: string | null;
  plan_id?: string | null;
  status?: string | null;
  term_unit?: string | null;
  term_start?: string | null;
  term_end?: string | null;
  auto_renew?: boolean | null;
  payment_channel?: string | null;
  is_free_trial?: boolean | null;
  quantity?: number | null;
  created?: string | null;
  last_modified?: string | null;
  resource_group?: string | null;
  cost_mtd?: number | null;
};

export type InfrastructureCostSubscriptionDetail = {
  subscription: InfrastructureCostSubscription;
  trend: Array<{ billing_period: string; cost_usd: number }>;
  trend_insights?: {
    current_cost: number;
    previous_cost: number | null;
    change_amount: number | null;
    change_percent: number | null;
    projected_month_end: number;
    projected_delta?: number | null;
    projection_method: string;
    confidence: string;
    warnings: string[];
  };
  service_breakdown: Array<{ service_name: string; cost_usd: number }>;
  saas_purchases?: SaaSPurchase[];
  sync_warning?: string | null;
  range_label?: string;
  range_start?: string;
  range_end?: string;
  range_category?: "billing" | "usage";
  data_source?: "cache" | "azure_live" | "cache_stale";
  is_custom_range?: boolean;
};

export type SubscriptionBillingHistory = {
  subscription_id: string;
  name: string;
  state: string;
  disabled_since_at: string | null;
  data_source: "cache" | "azure_live" | "cache_stale";
  throttled: boolean;
  fetched_at: string;
  daily: Array<{ date: string; cost_usd: number }>;
  monthly: Array<{ billing_period: string; cost_usd: number }>;
  last_billed_date: string | null;
  first_billed_date: string | null;
  total_in_window_usd: number;
  currency: string;
};

export type SubscriptionServiceBreakdown = {
  subscription_id: string;
  name: string;
  headline_cost_usd: number | null;
  resource_mapped_usd: number;
  total_usd: number;
  currency: string;
  data_source: "cache" | "azure_live" | "cache_stale";
  throttled: boolean;
  fetched_at: string;
  services: Array<{
    service_name: string;
    cost_usd: number;
    meters?: Array<{ meter: string; cost_usd: number }>;
  }>;
  charge_types?: Array<{ charge_type: string; cost_usd: number }>;
};

export type InfrastructureCostSyncStatus = {
  id?: number;
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  last_synced: string | null;
  subscriptions_fetched: number;
  new_subscriptions: number;
  error_message: string | null;
  triggered_by?: string;
};

export type TopologyAttribution = {
  user_upn: string | null;
  user_name: string | null;
  attribution_type: "role_assignment" | "last_caller";
  role: string | null;
  last_action_at: string | null;
};

export type TopologyInsight = {
  insight_text: string;
  action: string | null;
  confidence: number | null;
};

export type WasteSignal =
  | "idle_running_vm"
  | "orphaned_disk"
  | "stopped_but_paying"
  | "deallocated_vm"
  | "unattached_ip"
  | "old_snapshot"
  | "idle_resource"
  // legacy signals (kept for backward compatibility)
  | "idle_vm"
  | "cold_storage";

export type TopologyResource = {
  id: string;
  name: string;
  resource_type: string;
  sku: string | null;
  location: string | null;
  tags: Record<string, string>;
  cost_mtd: number | null;
  power_state: string | null;
  cpu_avg_30d: number | null;
  days_idle: number | null;
  waste_signal: WasteSignal | null;
  waste_severity: "high" | "medium" | "low" | null;
  monthly_saving: number | null;
  last_active_at: string | null;
  created_at: string | null;
  days_running: number | null;
  properties: Record<string, string | number | boolean | null> | null;
  cpu?: CpuTrend | null;
  attribution: TopologyAttribution[];
  insight: TopologyInsight | null;
};

export type CpuTrend = {
  avg: number | null;
  max: number | null;
  idle_days: number | null;
  series: { date: string; cpu: number }[];
};

export type TopologyResourceGroup = {
  id: string;
  name: string;
  location: string | null;
  cost_mtd: number | null;
  resources: TopologyResource[];
};

export type WasteSummaryBucket = {
  signal: WasteSignal | string;
  label: string;
  count: number;
  monthly_saving: number;
};

export type SubscriptionTopology = {
  subscription_id: string;
  subscription_name: string;
  cost_mtd: number | null;
  cost_forecast_eom: number | null;
  forecast_method: string | null;
  resource_groups: TopologyResourceGroup[];
  last_synced: string | null;
  analyzed_at?: string | null;
  cost_fetch_status?: "ok" | "throttled" | "stale" | "error" | string | null;
  cost_fetched_at?: string | null;
  potential_savings?: number;
  waste_resource_count?: number;
  waste_summary?: WasteSummaryBucket[];
  empty_resource_groups?: string[];
};

export type LaPricingOption = {
  label: string;
  monthly_cost: number;
};

export type LaPricingRecommendation = {
  current_tier: string;
  current_monthly_cost: number;
  recommended_tier: string;
  recommended_monthly_cost: number;
  monthly_saving: number;
  should_switch: boolean;
  options: LaPricingOption[];
};

export type LaRetention = {
  flagged: boolean;
  retention_days: number | null;
  suggested_retention_days?: number;
  monthly_saving: number;
  capped?: boolean;
};

export type LaNoisyTable = {
  data_type: string;
  gb: number;
};

export type LaWorkspace = {
  id: string;
  name: string;
  location: string | null;
  retention_days: number | null;
  sku: string;
  daily_cap_gb: number | null;
  monthly_cost: number;
  monthly_gb: number;
  ingestion_access: boolean;
  pricing: LaPricingRecommendation;
  retention: LaRetention;
  noisy_tables: LaNoisyTable[];
  potential_saving: number;
};

export type LogAnalyticsAnalysis = {
  subscription_id: string;
  workspace_count: number;
  ingestion_access: boolean;
  total_monthly_cost: number;
  total_potential_saving: number;
  workspaces: LaWorkspace[];
};

export type OrgLaWorkspace = LaWorkspace & {
  subscription_id: string;
  subscription_name: string;
};

export type OrgLogAnalytics = {
  workspace_count: number;
  subscription_count: number;
  ingestion_access: boolean;
  total_monthly_cost: number;
  total_potential_saving: number;
  workspaces: OrgLaWorkspace[];
  errors: string[];
  fetched_at: string;
  data_source: "azure_live" | "cache";
};

export type ResourceInsightResponse =
  | {
      resource_id: string;
      insight_text: string;
      action: string | null;
      confidence: number | null;
      generated_at: string | null;
    }
  | { detail: string };

export type AgentStatus = "ok" | "needs_clarification" | "action_complete" | "error";

export type PersonCardPerson = {
  id: string | null;
  display_name: string;
  email: string;
  job_title: string | null;
  department: string | null;
  office_location: string | null;
  account_enabled: boolean | null;
  evidence: string[];
  app_count: number | null;
  license_count: number | null;
  application_preview: string[];
  license_preview: string[];
  group_count: number | null;
  device_count: number | null;
  monthly_license_cost: number | null;
  warnings: string[];
};

export type PersonCard = {
  card_type: "person";
  title: string;
  people: PersonCardPerson[];
  prompt: string | null;
  expanded_sections: string[];
  risk_score?: number | null;
};

export type CaseCard = {
  card_type: "case";
  title: string;
  case_number: string;
  status: string;
  request_type: string | null;
  employee_name: string | null;
  employee_email: string | null;
  application: string | null;
  permission_level: string | null;
  approver: string | null;
  sla_due_at: string | null;
  jira_ticket_url: string | null;
  summary: string | null;
};

export type ApprovalCard = {
  card_type: "approval";
  title: string;
  case_number: string;
  employee_name: string | null;
  application: string | null;
  permission_level: string | null;
  justification: string | null;
  sla_due_at: string | null;
  recommended_action: "approve" | "reject" | "review" | null;
};

export type SuggestionCardItem = {
  application: string;
  permission_level: string;
  confidence: string | null;
  rationale: string | null;
  selected: boolean;
};

export type SuggestionCard = {
  card_type: "suggestion";
  title: string;
  employee_name: string | null;
  role: string | null;
  department: string | null;
  items: SuggestionCardItem[];
  based_on: string | null;
};

export type StatsMetric = {
  label: string;
  value: string;
  detail: string | null;
};

export type StatsCard = {
  card_type: "stats";
  title: string;
  metrics: StatsMetric[];
};

export type ErrorCard = {
  card_type: "error";
  title: string;
  message: string;
  recoverable: boolean;
  retry_label: string | null;
};

export type AgentCard = PersonCard | CaseCard | ApprovalCard | SuggestionCard | StatsCard | ErrorCard;

export type AgentResponseEnvelope = {
  status: AgentStatus;
  reply: string;
  cards: AgentCard[];
  risk_flags: string[];
  suggestions: string[];
  clarification_questions: string[];
  missing_fields: string[];
  action: string | null;
  redirect_params?: Record<string, string>;
  case_number: string | null;
  conversation_id: number | null;
  session_id: string | null;
  source: string;
};

export type WorkflowType = "onboarding" | "offboarding";

export type WorkflowDraftStatus = "draft" | "submitted" | "abandoned";

export type WorkflowDraft = {
  id: string;
  workflow_type: WorkflowType;
  status: WorkflowDraftStatus;
  current_step: number;
  user_email: string;
  conversation_id: number | null;
  openclaw_session_id: string | null;
  payload_json: Record<string, unknown>;
  uploaded_document_name: string | null;
  uploaded_document_text: string | null;
  extracted_fields_json: Record<string, unknown> | null;
  submitted_case_number: string | null;
  created_at: string;
  updated_at: string;
};

export type WorkflowOptions = {
  departments: string[];
  office_locations: string[];
  employee_types: string[];
  offboarding_reasons: string[];
  onboarding_employee_types: string[];
};

export type WorkflowReviewSummary = {
  workflow_type: WorkflowType;
  normalized_access: string[];
  included_access: Record<string, string[]>;
  warnings: string[];
  estimated_monthly_cost: number;
  approver_name: string | null;
  approver_email: string | null;
  jira_project: string;
  sla_hours: number;
  risk_flags: string[];
};

export type AccessTemplateInsight = {
  role: string;
  department: string;
  business_unit: string;
  license_apps: string[];
  additional_access: string[];
  security_groups: string[];
  notes: string | null;
  cost_estimate: number | null;
};

export type WorkflowDocumentExtraction = {
  success: boolean;
  filename: string;
  extracted_text: string | null;
  extracted_fields: Record<string, unknown>;
  detected_apps: string[];
  warnings: string[];
  error: string | null;
};

export type WorkflowDraftSubmitResult = {
  success: boolean;
  draft: WorkflowDraft;
  case: CaseRecord | null;
  notification_status: string | null;
  notification_message: string | null;
  error: string | null;
};

export type LicenceInfo = {
  name: string;
  sku: string | null;
  cost_per_user_month: number | null;
  includes: string[];
};

export type ConversationSummary = {
  id: number;
  legacy_id?: string | null;
  openclaw_session_id: string | null;
  user_email: string | null;
  intent: string | null;
  title?: string | null;
  case_count?: number;
  started_at: string;
  updated_at: string;
};

export type ConversationMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  case_number: string | null;
  created_at: string;
};

export type ConversationDeleteResponse = {
  conversation_id: number;
  legacy_id?: string | null;
  openclaw_session_id: string | null;
  openclaw_deleted: boolean;
  ok: boolean;
};

export type ConversationPromptSuggestions = {
  conversation_id: number | null;
  suggestions: string[];
  based_on: "repeated" | "recent" | null;
};

export type SuggestionItem = {
  application: string;
  permission_level: string;
  frequency_count: number;
  frequency_pct: number;
  confidence: string;
};

export type SuggestionsResponse = {
  role: string;
  department: string;
  suggestions: SuggestionItem[];
  based_on_db: boolean;
  total_similar_employees: number;
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// Requests that hit cold data (e.g. the cost pages' first call triggers a live
// Azure Cost Management query) can be slow or transiently rejected, which used
// to surface as "fetch failed" on the first click and only work on the second.
// We retry idempotent (GET) requests a few times with exponential backoff and
// give each attempt a generous timeout, so the UI recovers on its own.
const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504]);
const DEFAULT_RETRIES = 2;
const DEFAULT_TIMEOUT_MS = 45000;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const backoffMs = (attempt: number) => Math.min(600 * 2 ** attempt, 4000);

async function requestWithRetry<T>(
  url: string,
  options?: RequestInit,
  retries: number = DEFAULT_RETRIES,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<T> {
  const headers = new Headers(options?.headers);
  if (!(options?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  // Only retry idempotent methods so we never double-submit a create/approve.
  const method = (options?.method ?? "GET").toUpperCase();
  const canRetry = method === "GET" || method === "HEAD";
  const maxAttempts = canRetry ? retries + 1 : 1;

  let lastError: unknown;
  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, { ...options, headers, signal: controller.signal });
      clearTimeout(timer);

      if (!response.ok) {
        const text = await response.text();
        if (canRetry && RETRYABLE_STATUS.has(response.status) && attempt < maxAttempts - 1) {
          lastError = new Error(`API ${response.status}: ${text}`);
          await sleep(backoffMs(attempt));
          continue;
        }
        throw new Error(`API ${response.status}: ${text}`);
      }

      return (await response.json()) as T;
    } catch (error) {
      clearTimeout(timer);
      lastError = error;
      // Network error / timeout (AbortError): retry if the request is safe.
      if (canRetry && attempt < maxAttempts - 1) {
        await sleep(backoffMs(attempt));
        continue;
      }
      throw error;
    }
  }

  throw lastError instanceof Error ? lastError : new Error("Request failed");
}

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  return requestWithRetry<T>(`${API_BASE}${path}`, options);
}

async function appFetch<T>(path: string, options?: RequestInit): Promise<T> {
  return requestWithRetry<T>(path, options);
}

export const api = {
  getDashboardStats: () => apiFetch<DashboardStats>("/api/dashboard/stats"),
  getDashboardIntelligence: (managerUpn: string, options?: { forceRefresh?: boolean }) => {
    const searchParams = new URLSearchParams({ manager_upn: managerUpn });
    if (options?.forceRefresh) searchParams.set("force_refresh", "true");
    return apiFetch<DashboardIntelligence>(`/api/dashboard/intelligence?${searchParams.toString()}`);
  },
  getCases: (params?: { status?: string; priority?: string; search?: string; requester?: string; employee_email?: string; workflow_type?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.set("status", params.status);
    if (params?.priority) searchParams.set("priority", params.priority);
    if (params?.search) searchParams.set("search", params.search);
    if (params?.requester) searchParams.set("requester", params.requester);
    if (params?.employee_email) searchParams.set("employee_email", params.employee_email);
    if (params?.workflow_type) searchParams.set("workflow_type", params.workflow_type);
    const query = searchParams.toString();
    return apiFetch<CaseRecord[]>(`/api/cases${query ? `?${query}` : ""}`);
  },
  getCase: (caseNumber: string) => apiFetch<CaseRecord>(`/api/cases/${caseNumber}`),
  createCase: (payload: Record<string, unknown>) =>
    apiFetch<CaseRecord>("/api/cases", { method: "POST", body: JSON.stringify(payload) }),
  patchCase: (caseNumber: string, payload: Record<string, unknown>) =>
    apiFetch<CaseRecord>(`/api/cases/${caseNumber}`, { method: "PATCH", body: JSON.stringify(payload) }),
  updateCaseStatus: (caseNumber: string, payload: Record<string, unknown>) =>
    apiFetch<CaseRecord>(`/api/cases/${caseNumber}/status`, { method: "PATCH", body: JSON.stringify(payload) }),
  getApprovals: () => apiFetch<CaseRecord[]>("/api/approvals"),
  processApproval: (caseNumber: string, payload: Record<string, unknown>) =>
    apiFetch<CaseRecord>(`/api/approvals/${caseNumber}`, { method: "PATCH", body: JSON.stringify(payload) }),
  getAuditLogs: (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    action_type?: string;
    risk_level?: string;
    source?: string;
    date_from?: string;
    date_to?: string;
  }) => {
    const searchParams = new URLSearchParams();
    if (params?.page) searchParams.set("page", String(params.page));
    if (params?.page_size) searchParams.set("page_size", String(params.page_size));
    if (params?.search) searchParams.set("search", params.search);
    if (params?.action_type) searchParams.set("action_type", params.action_type);
    if (params?.risk_level) searchParams.set("risk_level", params.risk_level);
    if (params?.source) searchParams.set("source", params.source);
    if (params?.date_from) searchParams.set("date_from", params.date_from);
    if (params?.date_to) searchParams.set("date_to", params.date_to);
    const query = searchParams.toString();
    return apiFetch<AuditLogsResponse>(`/api/audit/logs${query ? `?${query}` : ""}`);
  },
  getAuditStats: () => apiFetch<AuditStatsResponse>("/api/audit/stats"),
  // ----- Application Access Review -----
  getAppReviewCampaigns: () => apiFetch<AppReviewCampaignSummary[]>("/api/app-reviews/campaigns"),
  createAppReviewCampaign: (payload: AppReviewCreatePayload) =>
    apiFetch<AppReviewCampaignSummary>("/api/app-reviews/campaigns", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAppReviewCampaign: (campaignId: string) =>
    apiFetch<AppReviewCampaignDetail>(`/api/app-reviews/campaigns/${campaignId}`),
  getAppReviewCampaignStatus: (campaignId: string) =>
    apiFetch<AppReviewCampaignStatus>(`/api/app-reviews/campaigns/${campaignId}/status`),
  getAppReviewApp: (campaignId: string, appId: string) =>
    apiFetch<AppReviewAppDetail>(`/api/app-reviews/campaigns/${campaignId}/apps/${appId}`),
  getAppReviewGroupMembers: (campaignId: string, itemId: string) =>
    apiFetch<AppReviewGroupMembersResponse>(`/api/app-reviews/campaigns/${campaignId}/items/${itemId}/members`),
  submitAppReviewMemberDecision: (
    campaignId: string,
    itemId: string,
    payload: {
      member_id: string;
      member_display_name: string;
      member_email: string | null;
      decision: AppReviewMemberDecisionValue;
      note?: string | null;
      approver_email?: string | null;
      approver_name?: string | null;
    },
  ) =>
    apiFetch<AppReviewMemberDecisionResponse>(
      `/api/app-reviews/campaigns/${campaignId}/items/${itemId}/members/decision`,
      { method: "POST", body: JSON.stringify(payload) },
    ),
  getAppReviewAppUsage: (campaignId: string, appId: string) =>
    apiFetch<AppReviewUsageResponse>(`/api/app-reviews/campaigns/${campaignId}/apps/${appId}/usage`),
  getAppReviewAppPermissions: (campaignId: string, appId: string) =>
    apiFetch<AppReviewPermissionsResponse>(`/api/app-reviews/campaigns/${campaignId}/apps/${appId}/permissions`),
  getAppReviewUserActivity: (campaignId: string, appId: string, principalId: string) =>
    apiFetch<AppReviewUserActivityResponse>(
      `/api/app-reviews/campaigns/${campaignId}/apps/${appId}/users/${principalId}/activity`,
    ),
  removeAppReviewApp: (campaignId: string, appId: string) =>
    apiFetch<{ app: AppReviewAppSummary; case_number: string }>(`/api/app-reviews/campaigns/${campaignId}/apps/${appId}/remove`, {
      method: "POST",
    }),
  submitAppReviewDecisions: (campaignId: string, payload: AppReviewDecisionPayload) =>
    apiFetch<{ campaign: AppReviewCampaignSummary; updated_count: number }>(`/api/app-reviews/campaigns/${campaignId}/decisions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  executeAppReviewRemediations: (campaignId: string) =>
    apiFetch<{ campaign: AppReviewCampaignDetail; created_cases: string[] }>(`/api/app-reviews/campaigns/${campaignId}/execute`, {
      method: "POST",
    }),
  deleteAppReviewCampaign: (campaignId: string) =>
    apiFetch<{ ok: boolean; deleted_id: string }>(`/api/app-reviews/campaigns/${campaignId}`, {
      method: "DELETE",
    }),
  // ----- Scheduled reviews: app catalog -----
  getAppCatalog: () => apiFetch<AppCatalogResponse>("/api/app-reviews/catalog"),
  refreshAppCatalog: () =>
    apiFetch<{ status: string }>("/api/app-reviews/catalog/refresh", { method: "POST" }),
  // ----- Scheduled reviews: schedules -----
  listReviewSchedules: () => apiFetch<ReviewScheduleSummary[]>("/api/app-reviews/schedules"),
  createReviewSchedule: (payload: ReviewScheduleCreatePayload) =>
    apiFetch<ReviewScheduleDetail>("/api/app-reviews/schedules", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getReviewSchedule: (scheduleId: string) =>
    apiFetch<ReviewScheduleDetail>(`/api/app-reviews/schedules/${scheduleId}`),
  updateReviewSchedule: (scheduleId: string, payload: ReviewScheduleUpdatePayload) =>
    apiFetch<ReviewScheduleDetail>(`/api/app-reviews/schedules/${scheduleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteReviewSchedule: (scheduleId: string) =>
    apiFetch<{ ok: boolean; deleted_id: string }>(`/api/app-reviews/schedules/${scheduleId}`, {
      method: "DELETE",
    }),
  runReviewScheduleNow: (scheduleId: string) =>
    apiFetch<{ run: ReviewScheduleRun }>(`/api/app-reviews/schedules/${scheduleId}/run-now`, {
      method: "POST",
    }),
  sendReviewScheduleTestNotification: (scheduleId: string) =>
    apiFetch<ReviewScheduleTestNotifyResult>(`/api/app-reviews/schedules/${scheduleId}/test-notification`, {
      method: "POST",
    }),
  // Direct download URL for a completed run's per-app results (CSV). The endpoint
  // forces a file download via Content-Disposition, so a plain anchor works.
  reviewCampaignExportUrl: (campaignId: string) =>
    `${API_BASE}/api/app-reviews/campaigns/${campaignId}/export`,
  // ----- Security checklist -----
  getSecurityRules: () => apiFetch<SecurityRule[]>("/api/security-rules"),
  updateSecurityRule: (ruleId: string, payload: SecurityRuleUpdatePayload) =>
    apiFetch<SecurityRule>(`/api/security-rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getNotifications: (userEmail: string, limit = 20) =>
    apiFetch<NotificationFeed>(`/api/notifications?user_email=${encodeURIComponent(userEmail)}&limit=${limit}`),
  searchUser: (query: string) => apiFetch<GraphUserResult[]>(`/api/graph/user?q=${encodeURIComponent(query)}`),
  getUserManager: (email: string) => apiFetch<GraphManagerResult>(`/api/users/${encodeURIComponent(email)}/manager`),
  getUserEntitlements: (email: string) => apiFetch<UserEntitlements>(`/api/users/${encodeURIComponent(email)}/entitlements`),
  getUserEntitlementSources: (email: string) => apiFetch<UserEntitlementSources>(`/api/users/${encodeURIComponent(email)}/entitlement-sources`),
  getUserRemovalOptions: (email: string) => apiFetch<UserRemovalOptions>(`/api/users/${encodeURIComponent(email)}/removal-options`),
  getGraphCapabilities: () => apiFetch<GraphCapabilities>(`/api/graph/capabilities`),
  getUserCostOptimization: (email: string, inactiveDays = 30) =>
    apiFetch<UserCostOptimization>(`/api/cost-optimization/users/${encodeURIComponent(email)}?inactive_days=${inactiveDays}`),
  getInfrastructureCostOverview: (options?: { force?: boolean; range?: string; fromDate?: string; toDate?: string; tenant?: string }) => {
    const searchParams = new URLSearchParams();
    if (options?.force) searchParams.set("force", "true");
    if (options?.range) searchParams.set("range", options.range);
    if (options?.fromDate) searchParams.set("from_date", options.fromDate);
    if (options?.toDate) searchParams.set("to_date", options.toDate);
    if (options?.tenant) searchParams.set("tenant", options.tenant);
    const query = searchParams.toString();
    return appFetch<InfrastructureCostOverview>(`/api/cost/overview${query ? `?${query}` : ""}`);
  },
  getCostTenants: () => appFetch<CostTenantList>(`/api/cost/tenants`),
  getOrgCostTrend: (months = 6) => appFetch<OrgCostTrend>(`/api/cost/trend?months=${months}`),
  backfillCostHistory: (months = 13) =>
    appFetch<{ status: string; detail: string }>(`/api/cost/backfill-history?months=${months}`, {
      method: "POST",
    }),
  runCostAnomalyCheck: () =>
    appFetch<{ detected: boolean; detail?: string; change_amount?: number; change_percent?: number; teams_sent?: boolean }>(
      `/api/cost/anomaly-check`,
      { method: "POST" },
    ),
  getGpuInventory: () => appFetch<GpuInventory>(`/api/cost/gpu-inventory`),
  getInfrastructureSubscriptions: (filters?: { product_group?: string; environment?: string; state?: string }) => {
    const searchParams = new URLSearchParams();
    if (filters?.product_group) searchParams.set("product_group", filters.product_group);
    if (filters?.environment) searchParams.set("environment", filters.environment);
    if (filters?.state) searchParams.set("state", filters.state);
    const query = searchParams.toString();
    return appFetch<{ subscriptions: InfrastructureCostSubscription[]; total: number }>(`/api/cost/subscriptions${query ? `?${query}` : ""}`);
  },
  getInfrastructureSubscription: (subscriptionId: string, options?: { range?: string; fromDate?: string; toDate?: string }) => {
    const searchParams = new URLSearchParams();
    if (options?.range) searchParams.set("range", options.range);
    if (options?.fromDate) searchParams.set("from_date", options.fromDate);
    if (options?.toDate) searchParams.set("to_date", options.toDate);
    const query = searchParams.toString();
    return appFetch<InfrastructureCostSubscriptionDetail>(`/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}${query ? `?${query}` : ""}`);
  },
  getSubscriptionBillingHistory: (subscriptionId: string, refresh = false) =>
    appFetch<SubscriptionBillingHistory>(
      `/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/billing-history${refresh ? "?refresh=true" : ""}`,
    ),
  getSubscriptionServiceBreakdown: (subscriptionId: string, refresh = false) =>
    appFetch<SubscriptionServiceBreakdown>(
      `/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/service-breakdown${refresh ? "?refresh=true" : ""}`,
    ),
  updateInfrastructureSubscriptionTag: (
    subscriptionId: string,
    payload: { product_group: string; environment: string; owner_email?: string | null; notes?: string | null },
  ) =>
    appFetch<{ subscription: InfrastructureCostSubscription }>(`/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/tag`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getInfrastructureCostSyncStatus: () => appFetch<InfrastructureCostSyncStatus>("/api/cost/sync/status"),
  getSubscriptionTopology: (subscriptionId: string) =>
    appFetch<SubscriptionTopology>(`/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/topology`),
  triggerTopologySync: (subscriptionId: string) =>
    appFetch<{ status: string; subscription_id: string; message: string }>(
      `/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/sync-topology`,
      { method: "POST" },
    ),
  getResourceInsight: (resourceId: string) =>
    appFetch<ResourceInsightResponse>(`/api/cost/resources/${encodeURIComponent(resourceId)}/insight`),
  getLogAnalytics: (subscriptionId: string) =>
    appFetch<LogAnalyticsAnalysis>(`/api/cost/subscriptions/${encodeURIComponent(subscriptionId)}/log-analytics`),

  getOrgLogAnalytics: (refresh = false) =>
    appFetch<OrgLogAnalytics>(`/api/cost/log-analytics${refresh ? "?refresh=true" : ""}`),
  refreshResource: (resourceId: string) =>
    appFetch<TopologyResource>(`/api/cost/resources/${encodeURIComponent(resourceId)}/refresh`, { method: "POST" }),
  agentMessage: (payload: { message: string; session_id?: string; conversation_id?: number | null; user_email?: string }) =>
    appFetch<AgentResponseEnvelope>("/api/agent/message", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  startConversation: (sessionId: string, userEmail: string, intent: string) =>
    apiFetch<{ conversation_id: number; ok: boolean }>("/api/conversations/start", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, user_email: userEmail, intent }),
    }),
  saveMessage: (conversationId: number | string, role: string, content: string, caseNumber?: string) =>
    apiFetch<{ ok: boolean }>("/api/conversations/message", {
      method: "POST",
      body: JSON.stringify({ conversation_id: conversationId, role, content, case_number: caseNumber ?? null }),
    }),
  getConversations: (userEmail?: string) =>
    apiFetch<ConversationSummary[]>(userEmail ? `/api/conversations?user_email=${encodeURIComponent(userEmail)}` : "/api/conversations"),
  getMessages: (conversationId: number | string) =>
    apiFetch<ConversationMessage[]>(`/api/conversations/${conversationId}/messages`),
  getConversationPromptSuggestions: (conversationId: number | string) =>
    apiFetch<ConversationPromptSuggestions>(`/api/conversations/${conversationId}/suggestions`),
  deleteConversation: (conversationId: number | string) =>
    apiFetch<ConversationDeleteResponse>(`/api/conversations/${conversationId}`, {
      method: "DELETE",
    }),
  getSuggestions: (role: string, department: string) =>
    apiFetch<SuggestionsResponse>(`/api/suggestions?role=${encodeURIComponent(role)}&department=${encodeURIComponent(department)}`),
  getWorkflowOptions: () => apiFetch<WorkflowOptions>("/api/workflows/options"),
  getWorkflowLicenceInfo: (name: string) =>
    apiFetch<LicenceInfo>(`/api/workflows/licence-info?name=${encodeURIComponent(name)}`),
  getAccessTemplateInsight: (params: { department: string; businessUnit: string; role: string }) =>
    apiFetch<AccessTemplateInsight>(
      `/api/insights/access-template?department=${encodeURIComponent(params.department)}&bu=${encodeURIComponent(params.businessUnit)}&role=${encodeURIComponent(params.role)}`,
    ),
  extractWorkflowDocument: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return apiFetch<WorkflowDocumentExtraction>("/api/workflows/extract-document", {
      method: "POST",
      body,
    });
  },
  getWorkflowReviewSummary: (payload: { workflow_type: WorkflowType; payload_json: Record<string, unknown> }) =>
    apiFetch<WorkflowReviewSummary>("/api/workflows/review-summary", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createWorkflowDraft: (payload: {
    workflow_type: WorkflowType;
    user_email?: string;
    current_step?: number;
    conversation_id?: number | string | null;
    openclaw_session_id?: string | null;
    payload_json?: Record<string, unknown>;
    uploaded_document_name?: string | null;
    uploaded_document_text?: string | null;
    extracted_fields_json?: Record<string, unknown> | null;
  }) =>
    apiFetch<WorkflowDraft>("/api/workflows/drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listWorkflowDrafts: (params?: { workflow_type?: WorkflowType; user_email?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.workflow_type) searchParams.set("workflow_type", params.workflow_type);
    if (params?.user_email) searchParams.set("user_email", params.user_email);
    const query = searchParams.toString();
    return apiFetch<WorkflowDraft[]>(`/api/workflows/drafts${query ? `?${query}` : ""}`);
  },
  getWorkflowDraft: (draftId: string) => apiFetch<WorkflowDraft>(`/api/workflows/drafts/${draftId}`),
  updateWorkflowDraft: (
    draftId: string,
    payload: {
      status?: WorkflowDraftStatus;
      current_step?: number;
      conversation_id?: number | string | null;
      openclaw_session_id?: string | null;
      payload_json?: Record<string, unknown>;
      uploaded_document_name?: string | null;
      uploaded_document_text?: string | null;
      extracted_fields_json?: Record<string, unknown> | null;
    },
  ) =>
    apiFetch<WorkflowDraft>(`/api/workflows/drafts/${draftId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  submitWorkflowDraft: (draftId: string) =>
    apiFetch<WorkflowDraftSubmitResult>(`/api/workflows/drafts/${draftId}/submit`, {
      method: "POST",
    }),
  approveCaseTool: (caseNumber: string, payload: { approver_email: string; approver_name: string; notes?: string | null }) =>
    apiFetch<{ success: boolean; case_number: string; new_status: string | null; approver: string | null; audit_id: string | null; error: string | null }>(`/api/tools/approve-case/${caseNumber}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rejectCaseTool: (caseNumber: string, payload: { approver_email: string; approver_name: string; reason?: string | null }) =>
    apiFetch<{ success: boolean; case_number: string; new_status: string | null; approver: string | null; audit_id: string | null; error: string | null }>(`/api/tools/reject-case/${caseNumber}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export function toTitleLabel(value: string | null | undefined): string {
  if (!value) return "";
  return value
    .replace(/_/g, " ")
    .split(" ")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function formatRequestLabel(caseRecord: Pick<CaseRecord, "application" | "permission_level">): string {
  const application = caseRecord.application || "Workflow package";
  const permissionLevel = caseRecord.permission_level || "Pending detail";
  return `${application} - ${permissionLevel}`;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "Not set";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
    timeZone: "UTC",
  }).format(date);
}

export function formatRelativeTime(value: string | null | undefined): string {
  if (!value) return "Unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  const diffMs = date.getTime() - Date.now();
  const absMs = Math.abs(diffMs);
  const minutes = Math.round(absMs / (1000 * 60));
  const hours = Math.round(absMs / (1000 * 60 * 60));
  const days = Math.round(absMs / (1000 * 60 * 60 * 24));

  if (absMs < 1000 * 60 * 60) {
    return `${minutes}m ${diffMs <= 0 ? "ago" : "remaining"}`;
  }
  if (absMs < 1000 * 60 * 60 * 24) {
    return `${hours}h ${diffMs <= 0 ? "ago" : "remaining"}`;
  }
  return `${days}d ${diffMs <= 0 ? "ago" : "remaining"}`;
}

export function formatCurrency(value: number | null | undefined): string {
  if (value == null) return "Unpriced";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}

