from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    postgres_password: str = Field(alias="POSTGRES_PASSWORD")
    database_url: str = Field(alias="DATABASE_URL")

    api_secret_key: str = Field(alias="API_SECRET_KEY")
    api_base_url: str = Field(default="http://localhost:8000", alias="API_BASE_URL")
    iam_skill_secret: str = Field(alias="IAM_SKILL_SECRET")
    allowed_origins: str | None = Field(default=None, alias="ALLOWED_ORIGINS")

    next_public_api_url: str = Field(default="http://localhost:8000", alias="NEXT_PUBLIC_API_URL")
    next_public_app_url: str = Field(default="http://localhost:3000", alias="NEXT_PUBLIC_APP_URL")
    dashboard_url: str = Field(default="http://localhost:3000", alias="DASHBOARD_URL")
    demo_mode: bool = Field(default=False, alias="DEMO_MODE")
    allow_estimated_pricing: bool = Field(default=False, alias="ALLOW_ESTIMATED_PRICING")
    default_operator_email: str | None = Field(default=None, alias="DEFAULT_OPERATOR_EMAIL")
    default_operator_name: str | None = Field(default=None, alias="DEFAULT_OPERATOR_NAME")
    waste_owner_keywords: str | None = Field(default=None, alias="WASTE_OWNER_KEYWORDS")
    classification_rules_path: str | None = Field(default=None, alias="CLASSIFICATION_RULES_PATH")
    approval_emails_enabled: bool = Field(default=False, alias="APPROVAL_EMAILS_ENABLED")
    approval_email_sender: str | None = Field(default=None, alias="APPROVAL_EMAIL_SENDER")
    dashboard_fallback_users: str | None = Field(default=None, alias="DASHBOARD_FALLBACK_USERS")
    dashboard_fallback_query: str | None = Field(default=None, alias="DASHBOARD_FALLBACK_QUERY")
    dashboard_fallback_limit: int = Field(default=6, alias="DASHBOARD_FALLBACK_LIMIT")
    manager_fallback_map: str | None = Field(default=None, alias="MANAGER_FALLBACK_MAP")
    default_manager_fallback_email: str | None = Field(default=None, alias="DEFAULT_MANAGER_FALLBACK_EMAIL")
    default_tenant_id: str = Field(default="local-demo", alias="DEFAULT_TENANT_ID")
    cost_sync_interval_hours: float = Field(default=6.0, alias="COST_SYNC_INTERVAL_HOURS")
    cost_force_refresh_debounce_minutes: int = Field(default=5, alias="COST_FORCE_REFRESH_DEBOUNCE_MINUTES")
    azure_cost_management_scope: str | None = Field(default=None, alias="AZURE_COST_MANAGEMENT_SCOPE")

    # --- Cost Management API throttling resilience ---
    # Cost Management is one of the most aggressively rate-limited Azure APIs
    # (roughly a handful of calls/minute per tenant). These settings pace every
    # cost call through a single process-wide gate, honor Retry-After fully, and
    # cache per-subscription resource costs so repeat syncs don't re-spend the
    # tiny per-tenant budget. Tuning these is the lever against recurring 429s.
    # Minimum seconds between any two Cost Management calls (token-bucket pace).
    cost_api_min_interval_seconds: float = Field(default=4.0, alias="COST_API_MIN_INTERVAL_SECONDS")
    # Max retry attempts for a single throttled cost query.
    cost_query_max_attempts: int = Field(default=6, alias="COST_QUERY_MAX_ATTEMPTS")
    # Upper bound (seconds) we will honor from a 429 Retry-After header. We obey
    # the server's Retry-After up to this cap (Cost Management often asks for
    # 60s+, so this must be well above the old 30s cap that caused give-ups).
    cost_api_max_retry_wait_seconds: float = Field(default=120.0, alias="COST_API_MAX_RETRY_WAIT_SECONDS")
    # How long per-subscription resource costs stay "fresh"; within this window a
    # topology sync reuses the last-good cost data instead of re-querying.
    cost_cache_ttl_hours: float = Field(default=6.0, alias="COST_CACHE_TTL_HOURS")
    # How long an on-demand subscription billing-history timeline (daily/monthly
    # series for the Disabled Subscriptions view) stays cached before we re-query
    # Azure Cost Management.
    cost_history_ttl_hours: float = Field(default=6.0, alias="COST_HISTORY_TTL_HOURS")

    # Spend-anomaly alerting: after each cost sync, compare org month-to-date spend
    # against the previous billing month and post a Teams alert (+ audit entry) when
    # the jump clears BOTH thresholds. One alert per billing period (deduplicated).
    cost_anomaly_alerts_enabled: bool = Field(default=True, alias="COST_ANOMALY_ALERTS_ENABLED")
    cost_anomaly_change_pct: float = Field(default=25.0, alias="COST_ANOMALY_CHANGE_PCT")
    cost_anomaly_min_amount: float = Field(default=1000.0, alias="COST_ANOMALY_MIN_AMOUNT")

    # Waste-detection thresholds (inventory-first; no Azure Monitor dependency).
    waste_idle_days: int = Field(default=30, alias="WASTE_IDLE_DAYS")
    waste_snapshot_age_days: int = Field(default=30, alias="WASTE_SNAPSHOT_AGE_DAYS")
    waste_detect_orphaned_disks: bool = Field(default=True, alias="WASTE_DETECT_ORPHANED_DISKS")
    waste_detect_stopped_vms: bool = Field(default=True, alias="WASTE_DETECT_STOPPED_VMS")
    waste_detect_unattached_ips: bool = Field(default=True, alias="WASTE_DETECT_UNATTACHED_IPS")
    waste_detect_old_snapshots: bool = Field(default=True, alias="WASTE_DETECT_OLD_SNAPSHOTS")
    # Generic "idle resource" detection is OFF by default: it inferred idleness
    # from ARM last-modified time, which is not a usage signal and produced severe
    # false positives (e.g. flagging an actively-ingesting Log Analytics workspace
    # or attached OS disks as deletable). Real idleness is covered by the
    # high-confidence, type-specific rules below (VMs via CPU/power, orphaned
    # disks, unattached IPs, old snapshots).
    waste_detect_idle_resources: bool = Field(default=False, alias="WASTE_DETECT_IDLE_RESOURCES")
    waste_detect_empty_groups: bool = Field(default=True, alias="WASTE_DETECT_EMPTY_GROUPS")
    # "Spun up and forgotten": a running VM that is paying full compute but is
    # unused. Detected via CPU when Monitoring Reader is granted, otherwise via
    # power state + activity-log idleness (Reader is enough for the fallback).
    waste_detect_idle_running_vms: bool = Field(default=True, alias="WASTE_DETECT_IDLE_RUNNING_VMS")
    waste_idle_cpu_percent: float = Field(default=5.0, alias="WASTE_IDLE_CPU_PERCENT")
    # Flat monthly fallback for an unattached Standard public IP when Cost
    # Management has no per-resource cost row for it yet.
    waste_public_ip_monthly_usd: float = Field(default=3.6, alias="WASTE_PUBLIC_IP_MONTHLY_USD")

    # --- Log Analytics / Sentinel optimization ---
    # Retention beyond this many days is flagged as an optimization candidate.
    la_retention_flag_days: int = Field(default=90, alias="LA_RETENTION_FLAG_DAYS")
    # Pay-as-you-go price per ingested GB (region/currency specific - verify for
    # your account; this is an approximate public list price in USD).
    la_payg_per_gb_usd: float = Field(default=2.76, alias="LA_PAYG_PER_GB_USD")
    # Per-GB price for retention beyond the free/included period (per GB-month).
    la_retention_per_gb_month_usd: float = Field(default=0.12, alias="LA_RETENTION_PER_GB_MONTH_USD")
    # Included free retention (days) before retention charges apply.
    la_free_retention_days: int = Field(default=31, alias="LA_FREE_RETENTION_DAYS")
    # Commitment tiers as "capacityGB:pricePerDayUSD" pairs (approximate list
    # prices; verify for your region). Used to recommend the cheapest tier.
    la_commitment_tiers: str = Field(
        default="100:196,200:368,300:540,400:704,500:865,1000:1700,2000:3320,5000:8050",
        alias="LA_COMMITMENT_TIERS",
    )

    azure_tenant_id: str | None = Field(default=None, alias="AZURE_TENANT_ID")
    azure_client_id: str | None = Field(default=None, alias="AZURE_CLIENT_ID")
    azure_client_secret: str | None = Field(default=None, alias="AZURE_CLIENT_SECRET")

    # --- Multi-tenant cost (primary + optional secondary "dev" tenant) ---
    # The primary tenant is the existing AZURE_* credentials above. A second
    # tenant (e.g. a soon-to-be-decommissioned dev tenant) can be added via its
    # own service principal so its cost stays visible but cleanly separated. When
    # the AZURE_DEV_* vars are unset, the app behaves exactly as single-tenant.
    azure_primary_tenant_key: str = Field(default="inception", alias="AZURE_PRIMARY_TENANT_KEY")
    azure_primary_tenant_label: str = Field(default="Inception", alias="AZURE_PRIMARY_TENANT_LABEL")
    azure_dev_tenant_key: str = Field(default="inceptiondev", alias="AZURE_DEV_TENANT_KEY")
    azure_dev_tenant_label: str = Field(default="Inception Dev", alias="AZURE_DEV_TENANT_LABEL")
    azure_dev_tenant_id: str | None = Field(default=None, alias="AZURE_DEV_TENANT_ID")
    azure_dev_client_id: str | None = Field(default=None, alias="AZURE_DEV_CLIENT_ID")
    azure_dev_client_secret: str | None = Field(default=None, alias="AZURE_DEV_CLIENT_SECRET")
    azure_dev_cost_management_scope: str | None = Field(default=None, alias="AZURE_DEV_COST_MANAGEMENT_SCOPE")
    graph_access_token: str | None = Field(default=None, alias="GRAPH_ACCESS_TOKEN")
    graph_user_email: str | None = Field(default=None, alias="GRAPH_USER_EMAIL")
    workflow_document_parser_provider: str = Field(
        default="local",
        alias="WORKFLOW_DOCUMENT_PARSER_PROVIDER",
    )
    azure_document_intelligence_endpoint: str | None = Field(
        default=None,
        alias="AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT",
    )
    azure_document_intelligence_key: str | None = Field(
        default=None,
        alias="AZURE_DOCUMENT_INTELLIGENCE_KEY",
    )
    azure_document_intelligence_model_id: str = Field(
        default="prebuilt-layout",
        alias="AZURE_DOCUMENT_INTELLIGENCE_MODEL_ID",
    )
    azure_document_intelligence_api_version: str = Field(
        default="2024-11-30",
        alias="AZURE_DOCUMENT_INTELLIGENCE_API_VERSION",
    )

    jira_base_url: str = Field(default="https://easyonbaord.atlassian.net", alias="JIRA_BASE_URL")
    jira_email: str | None = Field(default=None, alias="JIRA_EMAIL")
    jira_api_token: str | None = Field(default=None, alias="JIRA_API_TOKEN")
    jira_project_key: str = Field(default="EASYO", alias="JIRA_PROJECT_KEY")

    teams_webhook_url: str | None = Field(default=None, alias="TEAMS_WEBHOOK_URL")
    # Power Automate "Workflows" webhook (replacement for retired O365 connectors).
    # Expects an Adaptive Card envelope instead of a MessageCard.
    teams_workflow_url: str | None = Field(default=None, alias="TEAMS_WORKFLOW_URL")
    # Dedicated Power Automate "Workflows" webhook for Cost Optimization alerts
    # (spend anomalies). Kept separate from the access-review workflow so cost
    # alerts land in their own channel. Falls back to nothing (never the review
    # channel) when unset.
    cost_teams_workflow_url: str | None = Field(default=None, alias="COST_TEAMS_WORKFLOW_URL")
    # Set to false ONLY for testing behind a TLS-intercepting corporate proxy that
    # presents an untrusted root CA. Prefer trusting the corporate CA in production.
    teams_webhook_verify_ssl: bool = Field(default=True, alias="TEAMS_WEBHOOK_VERIFY_SSL")
    teams_graph_team_id: str | None = Field(default=None, alias="TEAMS_GRAPH_TEAM_ID")
    teams_graph_channel_id: str | None = Field(default=None, alias="TEAMS_GRAPH_CHANNEL_ID")
    teams_graph_channel_name: str = Field(default="General", alias="TEAMS_GRAPH_CHANNEL_NAME")
    openclaw_api_url: str | None = Field(default=None, alias="OPENCLAW_API_URL")
    openclaw_api_key: str | None = Field(default=None, alias="OPENCLAW_API_KEY")
    openclaw_base_url: str | None = Field(default=None, alias="OPENCLAW_BASE_URL")
    openclaw_gateway_token: str | None = Field(default=None, alias="OPENCLAW_GATEWAY_TOKEN")
    openclaw_hooks_base_url: str | None = Field(default=None, alias="OPENCLAW_HOOKS_BASE_URL")
    openclaw_hooks_path: str = Field(default="/hooks", alias="OPENCLAW_HOOKS_PATH")
    openclaw_hooks_token: str | None = Field(default=None, alias="OPENCLAW_HOOKS_TOKEN")
    openclaw_agent_id: str = Field(default="main", alias="OPENCLAW_AGENT_ID")
    azure_openai_embedding_endpoint: str | None = Field(default=None, alias="AZURE_OPENAI_EMBEDDING_ENDPOINT")
    azure_openai_embedding_key: str | None = Field(default=None, alias="AZURE_OPENAI_EMBEDDING_KEY")
    azure_openai_embedding_deployment: str = Field(
        default="text-embedding-3-small",
        alias="AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
    )
    azure_openai_embedding_api_version: str = Field(
        default="2024-02-01",
        alias="AZURE_OPENAI_EMBEDDING_API_VERSION",
    )

    @field_validator("postgres_password", "database_url", "api_secret_key", "iam_skill_secret", mode="before")
    @classmethod
    def _required_secret_must_be_set(cls, value, info):
        if value is None or str(value).strip() == "":
            raise ValueError(f"{info.field_name.upper()} is required")
        return value

    @field_validator("dashboard_fallback_limit", mode="before")
    @classmethod
    def _blank_dashboard_limit_uses_default(cls, value):
        if value == "":
            return 6
        return value

    @field_validator("cost_sync_interval_hours", mode="before")
    @classmethod
    def _blank_sync_interval_uses_default(cls, value):
        if value is None or value == "":
            return 6.0
        return value

    @field_validator("cost_force_refresh_debounce_minutes", mode="before")
    @classmethod
    def _blank_force_debounce_uses_default(cls, value):
        if value is None or value == "":
            return 5
        return value

    @field_validator(
        "cost_api_min_interval_seconds",
        "cost_query_max_attempts",
        "cost_api_max_retry_wait_seconds",
        "cost_cache_ttl_hours",
        "cost_history_ttl_hours",
        mode="before",
    )
    @classmethod
    def _blank_cost_throttle_uses_default(cls, value, info):
        if value is None or value == "":
            defaults = {
                "cost_api_min_interval_seconds": 4.0,
                "cost_query_max_attempts": 6,
                "cost_api_max_retry_wait_seconds": 120.0,
                "cost_cache_ttl_hours": 6.0,
                "cost_history_ttl_hours": 6.0,
            }
            return defaults[info.field_name]
        return value

    @field_validator("waste_idle_days", "waste_snapshot_age_days", mode="before")
    @classmethod
    def _blank_waste_days_uses_default(cls, value):
        if value is None or value == "":
            return 30
        return value

    @field_validator("waste_public_ip_monthly_usd", mode="before")
    @classmethod
    def _blank_public_ip_cost_uses_default(cls, value):
        if value is None or value == "":
            return 3.6
        return value

    @field_validator("waste_idle_cpu_percent", mode="before")
    @classmethod
    def _blank_idle_cpu_uses_default(cls, value):
        if value is None or value == "":
            return 5.0
        return value

    @property
    def cost_tenants(self) -> list[dict[str, str | None]]:
        """Configured Azure tenants for cost sync, primary first.

        The primary tenant uses the existing AZURE_* credentials. The dev tenant
        is included only when its own AZURE_DEV_* service-principal credentials
        are all present, so the app stays single-tenant until then.
        """
        tenants: list[dict[str, str | None]] = []
        if self.azure_tenant_id and self.azure_client_id and self.azure_client_secret:
            tenants.append(
                {
                    "key": self.azure_primary_tenant_key,
                    "label": self.azure_primary_tenant_label,
                    "tenant_id": self.azure_tenant_id,
                    "client_id": self.azure_client_id,
                    "client_secret": self.azure_client_secret,
                    "scope": self.azure_cost_management_scope,
                }
            )
        if self.azure_dev_tenant_id and self.azure_dev_client_id and self.azure_dev_client_secret:
            tenants.append(
                {
                    "key": self.azure_dev_tenant_key,
                    "label": self.azure_dev_tenant_label,
                    "tenant_id": self.azure_dev_tenant_id,
                    "client_id": self.azure_dev_client_id,
                    "client_secret": self.azure_dev_client_secret,
                    "scope": self.azure_dev_cost_management_scope,
                }
            )
        return tenants

    @property
    def cors_origins(self) -> list[str]:
        if self.allowed_origins:
            values = [item.strip() for item in self.allowed_origins.split(",") if item.strip()]
            if values:
                return values
        return list(
            dict.fromkeys(
                [
                    "http://localhost:3000",
                    "http://127.0.0.1:3000",
                    self.next_public_app_url,
                ]
            )
        )

    @property
    def resolved_openclaw_base_url(self) -> str:
        return (
            self.openclaw_base_url
            or self.openclaw_hooks_base_url
            or self.openclaw_api_url
            or "http://host.docker.internal:18789"
        ).rstrip("/")

    @property
    def resolved_openclaw_gateway_token(self) -> str | None:
        return self.openclaw_gateway_token or self.openclaw_api_key

    @property
    def resolved_openclaw_hooks_base_url(self) -> str:
        return (
            self.openclaw_hooks_base_url
            or self.openclaw_base_url
            or self.openclaw_api_url
            or "http://host.docker.internal:18789"
        ).rstrip("/")

    @property
    def resolved_openclaw_hooks_path(self) -> str:
        path = (self.openclaw_hooks_path or "/hooks").strip()
        if not path:
            return "/hooks"
        if not path.startswith("/"):
            path = f"/{path}"
        return path.rstrip("/")

    @property
    def resolved_openclaw_hooks_token(self) -> str | None:
        return self.openclaw_hooks_token or self.openclaw_gateway_token or self.openclaw_api_key


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

