from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    postgres_password: str = Field(default="changeme", alias="POSTGRES_PASSWORD")
    database_url: str = Field(
        default="postgresql://iam_user:changeme@postgres:5432/iam_orchestrator",
        alias="DATABASE_URL",
    )

    api_secret_key: str = Field(default="generate-a-random-secret-here", alias="API_SECRET_KEY")
    api_base_url: str = Field(default="http://localhost:8000", alias="API_BASE_URL")
    iam_skill_secret: str = Field(default="iam-secret-2026-inception", alias="IAM_SKILL_SECRET")
    allowed_origins: str | None = Field(default=None, alias="ALLOWED_ORIGINS")

    next_public_api_url: str = Field(default="http://localhost:8000", alias="NEXT_PUBLIC_API_URL")
    next_public_app_url: str = Field(default="http://localhost:3000", alias="NEXT_PUBLIC_APP_URL")
    dashboard_url: str = Field(default="http://localhost:3000", alias="DASHBOARD_URL")
    demo_mode: bool = Field(default=False, alias="DEMO_MODE")
    allow_estimated_pricing: bool = Field(default=False, alias="ALLOW_ESTIMATED_PRICING")
    default_operator_email: str | None = Field(default=None, alias="DEFAULT_OPERATOR_EMAIL")
    dashboard_fallback_users: str | None = Field(default=None, alias="DASHBOARD_FALLBACK_USERS")
    dashboard_fallback_query: str | None = Field(default=None, alias="DASHBOARD_FALLBACK_QUERY")
    dashboard_fallback_limit: int = Field(default=6, alias="DASHBOARD_FALLBACK_LIMIT")
    manager_fallback_map: str | None = Field(default=None, alias="MANAGER_FALLBACK_MAP")
    default_manager_fallback_email: str | None = Field(default=None, alias="DEFAULT_MANAGER_FALLBACK_EMAIL")

    azure_tenant_id: str | None = Field(default=None, alias="AZURE_TENANT_ID")
    azure_client_id: str | None = Field(default=None, alias="AZURE_CLIENT_ID")
    azure_client_secret: str | None = Field(default=None, alias="AZURE_CLIENT_SECRET")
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
    jira_email: str = Field(default="viralatmva@gmail.com", alias="JIRA_EMAIL")
    jira_api_token: str | None = Field(default=None, alias="JIRA_API_TOKEN")
    jira_project_key: str = Field(default="EASYO", alias="JIRA_PROJECT_KEY")

    teams_webhook_url: str | None = Field(default=None, alias="TEAMS_WEBHOOK_URL")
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
    soc_sentinel_workspace_id: str | None = Field(default=None, alias="SOC_SENTINEL_WORKSPACE_ID")
    soc_sentinel_access_token: str | None = Field(default=None, alias="SOC_SENTINEL_ACCESS_TOKEN")
    soc_sentinel_default_lookback_hours: int = Field(default=24, alias="SOC_SENTINEL_DEFAULT_LOOKBACK_HOURS")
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

    @field_validator("soc_sentinel_default_lookback_hours", mode="before")
    @classmethod
    def _blank_lookback_uses_default(cls, value):
        if value == "":
            return 24
        return value

    @field_validator("dashboard_fallback_limit", mode="before")
    @classmethod
    def _blank_dashboard_limit_uses_default(cls, value):
        if value == "":
            return 6
        return value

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

