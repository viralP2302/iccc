# ISCC — Deployment Handover

Infrastructure & Security Command Center — production deployment on Azure App Service.
Infra provisioned by Infra (Siva); pipeline + wire-up by DevOps (Swetha); app config below by the app team.

---

## 0. Current status & go-live checklist (as of 2026-07-10)

**State:** the app is fully built, configured, and deploying via CI/CD. Images build,
**security-scan (Trivy)**, and push to ACR successfully. All App Service settings (§5, §6),
Key Vault secrets, VNet integration, private DNS resolution, and **`pgvector`** are in place and verified.

**Only remaining blocker — ACR image pull.** Both App Services fail to start with
`ImagePullUnauthorizedFailure`: their **system-assigned managed identities** (enabled) need the
**`AcrPull`** role on `acrincpuaeniscc`. Assigning a role needs elevated RBAC (Owner / User Access
Administrator) that the app team does **not** hold, so **Infra (Siva)** must grant it. The ACR
**admin user is Azure-Policy-blocked**, so managed identity is the only supported path.

**Go-live checklist (~5 min once `AcrPull` is granted):**

1. **Infra** grants `AcrPull` on `acrincpuaeniscc` to the managed identities of `api-iscc` and
   `web-isscc` — ideally in **Terraform** so it persists across re-provisioning:
   ```bash
   az role assignment create --role AcrPull \
     --assignee-object-id <app MI object id> --assignee-principal-type ServicePrincipal \
     --scope <ACR resource id>   # repeat for both api-iscc and web-isscc
   ```
2. Enable managed-identity pull on both apps:
   ```bash
   az webapp config set -g rg-webapps-shared-incp-uaen-001 -n api-iscc  --generic-configurations "{\"acrUseManagedIdentityCreds\": true}"
   az webapp config set -g rg-webapps-shared-incp-uaen-001 -n web-isscc --generic-configurations "{\"acrUseManagedIdentityCreds\": true}"
   ```
3. **Restart** both App Services.
4. **Watch the log stream** — confirm the image pull succeeds, `alembic upgrade head` runs, API
   `/health` is green, and the web app loads.
5. Enable **Easy Auth SSO** (§7); Infra whitelists the final URL.
6. **Sync `develop` with `main`** so branches don't drift (the inline-deploy fix + web→API proxy
   currently live on `main`).

---

## 1. Resource map

| Component | Azure resource |
|---|---|
| Subscription | `b2a2ffcd…` (shared-webapps) |
| Resource group | `rg-webapps-shared-incp-uaen-001` |
| Container registry | `acrincpuaeniscc` (`acrincpuaeniscc.azurecr.io`) — private endpoint |
| API App Service | `api-iscc` — container port **8000** |
| Web App Service | `web-isscc` — container port **3000** |
| App Service Plan | `asp-app-isscc-incp-uaen-001` (P0v3 Linux) |
| PostgreSQL (v17) | `psql-incp-uaen-001-iscc` / db `appdb` / admin `pgadmin` — private endpoint |
| Key Vault | `kv-shared-incp-uaen-iscc` — private endpoint |
| Managed identity | `id-webapps-shared-incp-uaen-001` |

**Image repos:** `iscc-api` and `iscc-web` in the ACR above.

---

## 2. Pipeline (GitHub Actions) — `.github/workflows/deploy.yml`

Runs on **self-hosted ARC runners inside the VNet**, built on the platform's **reusable workflow
templates**. Authentication is **passwordless** via **federated managed identity (OIDC)** — no
credentials stored in GitHub. Each run does **build → Trivy security scan → push** for both
`Dockerfile.prod` images, then **deploys** to the App Services.

**Branch strategy:**
- `develop` → `build-scan-push` only (safe validation, no deploy).
- `main` → build + deploy.

> **Known fix baked in:** the shared `deploy-webapp-v2` template passed an *empty* `--username` to
> `az login` (it referenced `inputs.AZURE_CLIENT_ID` instead of `secrets.AZURE_CLIENT_ID`). The
> deploy step is therefore **inlined** in `deploy.yml` with the correct `secrets.AZURE_CLIENT_ID`.
> The earlier `az: not found` error was resolved by moving to the containerised template tooling
> (the raw ARC runner had no `az`/`docker` on `PATH`).

**GitHub → Settings → Secrets** (from Swetha's federated MI):
- `AZURE_CLIENT_ID`
- `AZURE_TENANT_ID`
- `AZURE_SUBSCRIPTION_ID`

**GitHub → Settings → Variables:**
- `RESOURCE_GROUP` = `rg-webapps-shared-incp-uaen-001`
- `ACR_NAME` = `acrincpuaeniscc`
- `API_APP_NAME` = `api-iscc`
- `WEB_APP_NAME` = `web-isscc`
- `WEB_PUBLIC_URL` = `https://<final web url>`  ← DevOps to confirm

Also: replace the runner label `iscc` in `deploy.yml` with the label DevOps provides, and ensure
the federated MI has **Contributor + AcrPush/AcrPull**, and the apps have **AcrPull via managed identity**
(`acrUseManagedIdentityCreds` enabled).

---

## 3. PostgreSQL prerequisites (DevOps/Infra)

- **Enable `vector` (pgvector)** in the server's `azure.extensions` allowlist (Server parameters).
  The API runs `alembic upgrade head` on startup, which runs `CREATE EXTENSION vector` — it fails without this.
- **SSL is required** on Azure PostgreSQL → connection string uses `sslmode=require`.
- DB `appdb` already exists. Migrations run automatically on API container start.

---

## 4. Networking / egress (DevOps)

- **VNet integration** on both apps so private endpoints resolve: web → api, api → Postgres, api → Key Vault, apps → ACR.
- **Outbound egress allow-list** (the API calls these external services):
  - `graph.microsoft.com`, `login.microsoftonline.com` (Microsoft Graph / auth)
  - `management.azure.com` (Azure Cost Management / Resource Manager)
  - `*.atlassian.net` (Jira) — only if Jira enabled
  - the Power Automate / Teams webhook host(s) used for notifications

## 4a. Azure RBAC for topology

Microsoft Graph application permissions are not enough for resource topology.
Graph permissions cover users, groups, licenses, audit/sign-in data, and email.
The ICCC topology view reads Azure Resource Manager inventory, so the app
registration's **service principal** also needs Azure RBAC on the relevant
management group or subscriptions.

Minimum for V1 topology:
- `Reader` on the target management group or subscription scope.
- Cost read permissions already used by the infrastructure cost dashboard.

Additional permissions that improve topology evidence:
- `Microsoft.Resources/subscriptions/resourceGroups/read`
- `Microsoft.Resources/resources/read`
- `Microsoft.Authorization/roleAssignments/read` for owner/role attribution
- `Microsoft.Insights/metrics/read` for VM metrics
- Activity Log read access for last activity / last caller evidence

Without Azure RBAC Reader, Cost Management and subscription listing can still
work, but topology sync may return no resource groups or no resources.

---

## 5. App settings — API (`api-iscc`)

### 5a. Secrets → store in Key Vault `kv-shared-incp-uaen-iscc`, reference from app settings
> App setting value format: `@Microsoft.KeyVault(SecretUri=https://kv-shared-incp-uaen-iscc.vault.azure.net/secrets/<name>/)`

| App setting | Notes |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://pgadmin:<PG-PASSWORD>@psql-incp-uaen-001-iscc.postgres.database.azure.com:5432/appdb?sslmode=require` |
| `POSTGRES_PASSWORD` | PG admin password (already a KV secret) |
| `API_SECRET_KEY` | random 32+ char string |
| `IAM_SKILL_SECRET` | random string — gates the MCP/AI tool endpoint (must match Web) |
| `AZURE_CLIENT_SECRET` | app registration secret (Graph + Cost Management) |
| `JIRA_API_TOKEN` | *(only if Jira enabled)* |
| `TEAMS_WORKFLOW_URL` | Power Automate URL for access-review / case alerts (contains a signature) |
| `COST_TEAMS_WORKFLOW_URL` | Power Automate URL for cost anomaly alerts (separate channel) |
| `OPENCLAW_API_KEY`, `OPENCLAW_GATEWAY_TOKEN`, `OPENCLAW_HOOKS_TOKEN` | *(only if AI Assistant enabled in V1)* |

### 5b. Plain app settings (non-secret)
| App setting | Value |
|---|---|
| `WEBSITES_PORT` | `8000` |
| `API_BASE_URL` | `https://<final web url>` (used for links in notifications) |
| `ALLOWED_ORIGINS` | `https://<final web url>` |
| `AZURE_TENANT_ID` | Entra tenant id |
| `AZURE_CLIENT_ID` | app registration (client) id |
| `GRAPH_USER_EMAIL` | service mailbox / operator used for Graph calls |
| `AZURE_COST_MANAGEMENT_SCOPE` | e.g. `/providers/Microsoft.Management/managementGroups/<mg>` |
| `AZURE_PRIMARY_TENANT_KEY` / `AZURE_PRIMARY_TENANT_LABEL` | `inception` / `Inception` |
| `DEFAULT_OPERATOR_EMAIL` / `DEFAULT_OPERATOR_NAME` | operator identity until Entra SSO is enforced |
| `DEFAULT_TENANT_ID` | `inception` |
| `JIRA_BASE_URL` / `JIRA_EMAIL` / `JIRA_PROJECT_KEY` | *(only if Jira enabled)* |
| `OPENCLAW_API_URL` / `OPENCLAW_BASE_URL` / `OPENCLAW_HOOKS_BASE_URL` / `OPENCLAW_AGENT_ID` | *(only if AI enabled)* |
| `COST_SYNC_INTERVAL_HOURS` | `6` (defaults are fine; tune later) |

> Cost throttling / waste / Log-Analytics tuning vars (`COST_API_*`, `WASTE_*`, `LA_*`) all have sensible
> built-in defaults — set them only to override.

---

## 6. App settings — Web (`web-isscc`)

### Build-time (baked into the image — passed as `--build-arg` in the pipeline, **not** app settings)
| Build arg | Value |
|---|---|
| `NEXT_PUBLIC_APP_URL` | `https://<final web url>` |
| `NEXT_PUBLIC_API_URL` | `https://<final web url>` (browser hits the web app's own proxy, same origin) |
| `NEXT_PUBLIC_DEMO_MODE` | `false` |

### Runtime app settings
| App setting | Value |
|---|---|
| `WEBSITES_PORT` | `3000` |
| `INTERNAL_API_BASE_URL` | `https://api-iscc.azurewebsites.net` (private; server-side proxy → API) |
| `IAM_SKILL_SECRET` | **same value** as the API's (KV reference) |

> The browser never calls the private API directly. Next.js server routes proxy to
> `INTERNAL_API_BASE_URL`, which is why the API can stay private.

---

## 7. SSO (later step)

Enable App Service **Easy Auth (Entra ID)** on `web-isscc` using the existing app registration; add the
final web URL as a redirect URI. Keep the API private (only the web tier calls it). Can be turned on after
the first successful container deploy.

---

## 8. Go-live order

1. DevOps: federated MI + roles → send `AZURE_CLIENT_ID/TENANT/SUBSCRIPTION` + runner label; enable pgvector + egress; confirm final web URL.
2. App team: set GitHub secrets/vars; set the App Service settings above (§5, §6); create KV secrets.
3. Merge to `main` → pipeline builds, pushes, deploys.
4. Verify: API `/health`, migrations applied, web loads, a cost sync + a test notification fire.
5. Enable Easy Auth SSO; DevOps whitelists the URL.
