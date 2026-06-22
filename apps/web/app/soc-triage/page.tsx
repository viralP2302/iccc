"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  Database,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import {
  api,
  formatDateTime,
  type SocAlertDetail,
  type SocAlertListItem,
  type SocAnalyzeResponse,
  type SocDecision,
  type SocStats,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const severityOptions = [
  { label: "All severities", value: "all" },
  { label: "Critical", value: "critical" },
  { label: "High", value: "high" },
  { label: "Medium", value: "medium" },
  { label: "Low", value: "low" },
];

const decisionOptions = [
  { label: "All decisions", value: "all" },
  { label: "False positive", value: "false_positive" },
  { label: "Benign positive", value: "benign_positive" },
  { label: "True positive", value: "true_positive" },
  { label: "Escalate", value: "escalate" },
];

const decisionLabels: Record<SocDecision, string> = {
  false_positive: "False Positive",
  benign_positive: "Benign Positive",
  true_positive: "True Positive",
  escalate: "Escalate",
};

function severityVariant(severity: string) {
  const normalized = severity.toLowerCase();
  if (normalized === "critical" || normalized === "high") return "red";
  if (normalized === "medium") return "yellow";
  return "green";
}

function recommendationLabel(value: string | null | undefined) {
  if (!value) return "Not analyzed";
  return value.replace(/_/g, " ");
}

export default function SocTriagePage() {
  const [alerts, setAlerts] = useState<SocAlertListItem[]>([]);
  const [selectedAlertId, setSelectedAlertId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SocAlertDetail | null>(null);
  const [analysis, setAnalysis] = useState<SocAnalyzeResponse | null>(null);
  const [stats, setStats] = useState<SocStats | null>(null);
  const [severity, setSeverity] = useState("all");
  const [decision, setDecision] = useState("all");
  const [entity, setEntity] = useState("");
  const [rule, setRule] = useState("");
  const [sentinelToken, setSentinelToken] = useState("");
  const [lookbackHours, setLookbackHours] = useState("24");
  const [decisionNote, setDecisionNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sampleMode, setSampleMode] = useState(false);

  const loadStats = async () => {
    try {
      setStats(await api.getSocStats());
    } catch (err) {
      console.error("SOC stats failed", err);
    }
  };

  const loadAlerts = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.getSocAlerts({ severity, decision, entity, rule });
      setAlerts(response.alerts);
      setSampleMode(response.sample_mode);
      setSelectedAlertId((current) => current || response.alerts[0]?.id || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load SOC alerts.");
    } finally {
      setLoading(false);
    }
  };

  const loadDetail = async (alertId: string) => {
    setError(null);
    try {
      const payload = await api.getSocAlert(alertId);
      setDetail(payload);
      if (payload.latest_triage) {
        setAnalysis({
          triage_run_id: payload.latest_triage.id,
          recommendation: payload.latest_triage.recommendation,
          confidence: payload.latest_triage.confidence,
          openclaw_explanation: payload.latest_triage.openclaw_explanation,
          safety_gates: payload.latest_triage.safety_gates,
          similar_alerts: [],
          iam_context: payload.latest_triage.iam_context,
        });
      } else {
        setAnalysis(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load alert detail.");
    }
  };

  useEffect(() => {
    void loadAlerts();
    void loadStats();
  }, []);

  useEffect(() => {
    if (selectedAlertId) void loadDetail(selectedAlertId);
  }, [selectedAlertId]);

  const selectedAlert = useMemo(
    () => alerts.find((alert) => alert.id === selectedAlertId) || null,
    [alerts, selectedAlertId],
  );

  const syncLive = async () => {
    setSyncing(true);
    setStatus(null);
    setError(null);
    try {
      const result = await api.syncSocAlerts(
        { lookback_hours: Number(lookbackHours) || 24, limit: 50 },
        sentinelToken.trim() || undefined,
      );
      setSampleMode(false);
      setStatus(result.message);
      await loadAlerts();
      await loadStats();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sentinel sync failed. You can load sample alerts for demo mode.");
    } finally {
      setSyncing(false);
    }
  };

  const seedSample = async () => {
    setSyncing(true);
    setError(null);
    setStatus(null);
    try {
      const result = await api.seedSocSample();
      setSampleMode(true);
      setStatus(`${result.message} Sample mode is active.`);
      await loadAlerts();
      await loadStats();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load sample SOC alerts.");
    } finally {
      setSyncing(false);
    }
  };

  const runAnalysis = async () => {
    if (!selectedAlertId) return;
    setAnalyzing(true);
    setError(null);
    try {
      const result = await api.analyzeSocAlert(selectedAlertId);
      setAnalysis(result);
      await loadDetail(selectedAlertId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "OpenClaw analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const recordDecision = async (nextDecision: SocDecision) => {
    if (!selectedAlertId) return;
    setError(null);
    setStatus(null);
    try {
      const result = await api.recordSocDecision(selectedAlertId, {
        decision: nextDecision,
        notes: decisionNote || null,
        triage_run_id: analysis?.triage_run_id || detail?.latest_triage?.id || null,
      });
      setDecisionNote("");
      setStatus(`Recorded analyst decision: ${result.decision.replace(/_/g, " ")}. Sentinel was not modified.`);
      await loadAlerts();
      await loadDetail(selectedAlertId);
      await loadStats();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to record decision.");
    }
  };

  return (
    <div className="space-y-5">
      <section className="flex flex-col gap-4 rounded-2xl border border-white/70 bg-white/82 p-5 shadow-sm lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-600">SOC triage memory</p>
          <h2 className="mt-2 text-2xl font-semibold text-slate-950">Sentinel Alert Triage</h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
            Retrieve similar historical alerts, show analyst closure memory, add IAM context, and record the human decision locally.
            This module never auto-closes Sentinel alerts.
          </p>
        </div>
        <div className="grid gap-2 sm:grid-cols-[120px_minmax(220px,360px)_auto_auto]">
          <Input
            aria-label="Sentinel lookback hours"
            value={lookbackHours}
            onChange={(event) => setLookbackHours(event.target.value)}
            placeholder="24"
          />
          <Input
            aria-label="Sentinel delegated token"
            value={sentinelToken}
            onChange={(event) => setSentinelToken(event.target.value)}
            placeholder="Optional X-Sentinel-Token"
            type="password"
          />
          <Button disabled={syncing} onClick={syncLive}>
            <RefreshCw className={cn("mr-2 h-4 w-4", syncing ? "animate-spin" : "")} />
            Sync Sentinel
          </Button>
          <Button variant="outline" disabled={syncing} onClick={seedSample}>
            <Database className="mr-2 h-4 w-4" />
            Sample Mode
          </Button>
        </div>
      </section>

      {sampleMode ? (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Sample mode is active. These alerts are clearly labeled demo memory and are not live Sentinel telemetry.
        </div>
      ) : null}
      {status ? <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{status}</div> : null}
      {error ? <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}</div> : null}

      <div className="grid gap-4 md:grid-cols-5">
        {[
          ["Alerts", stats?.total_alerts ?? 0, "Tenant memory"],
          ["High Open", stats?.high_severity_open ?? 0, "Hard gate candidates"],
          ["Decisions", stats?.decisions_recorded ?? 0, "Local analyst memory"],
          ["FP Rate", `${stats?.false_positive_rate ?? 0}%`, "Recorded locally"],
          ["Rules", stats?.rules_seen ?? 0, "Rules observed"],
        ].map(([label, value, detail]) => (
          <Card key={String(label)}>
            <CardContent className="p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">{label}</p>
              <p className="mt-2 text-2xl font-semibold text-slate-950">{value}</p>
              <p className="mt-1 text-xs text-slate-500">{detail}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-5 xl:grid-cols-[420px_minmax(0,1fr)]">
        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Alert queue</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-2 sm:grid-cols-2">
              <Select options={severityOptions} value={severity} onChange={(event) => setSeverity(event.target.value)} />
              <Select options={decisionOptions} value={decision} onChange={(event) => setDecision(event.target.value)} />
              <Input placeholder="Rule contains..." value={rule} onChange={(event) => setRule(event.target.value)} />
              <Input placeholder="Entity contains..." value={entity} onChange={(event) => setEntity(event.target.value)} />
              <Button className="sm:col-span-2" variant="outline" onClick={loadAlerts}>
                <Search className="mr-2 h-4 w-4" />
                Apply filters
              </Button>
            </div>

            <div className="space-y-2">
              {loading ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Loading alerts...</div>
              ) : alerts.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
                  No alerts in local SOC memory. Sync Sentinel or load sample mode.
                </div>
              ) : (
                alerts.map((alert) => (
                  <button
                    key={alert.id}
                    type="button"
                    className={cn(
                      "w-full rounded-xl border p-3 text-left transition",
                      selectedAlertId === alert.id ? "border-indigo-200 bg-indigo-50/80" : "border-slate-100 bg-slate-50/70 hover:bg-white",
                    )}
                    onClick={() => setSelectedAlertId(alert.id)}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="line-clamp-2 text-sm font-semibold text-slate-950">{alert.title}</p>
                        <p className="mt-1 truncate text-xs text-slate-500">{alert.rule_name || "Unknown rule"}</p>
                      </div>
                      <Badge variant={severityVariant(alert.severity) as "red" | "yellow" | "green"}>{alert.severity}</Badge>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span>{alert.entity_count} entities</span>
                      <span>-</span>
                      <span>{formatDateTime(alert.last_seen_at)}</span>
                      {alert.latest_decision ? <Badge variant="blue">{alert.latest_decision.replace(/_/g, " ")}</Badge> : null}
                    </div>
                  </button>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader className="flex-row items-start justify-between gap-4">
              <div>
                <CardTitle>{detail?.title || selectedAlert?.title || "Select an alert"}</CardTitle>
                <p className="mt-1 text-sm text-slate-500">
                  {detail ? `${detail.rule_name || "Unknown rule"} - ${formatDateTime(detail.last_seen_at)}` : "Alert evidence appears here."}
                </p>
              </div>
              {detail ? <Badge variant={severityVariant(detail.severity) as "red" | "yellow" | "green"}>{detail.severity}</Badge> : null}
            </CardHeader>
            <CardContent>
              {!detail ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Choose an alert from the queue.</div>
              ) : (
                <div className="space-y-5">
                  <div className="rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-700 whitespace-pre-wrap">{detail.normalized_summary}</div>
                  <div className="flex flex-wrap gap-2">
                    {detail.entities.map((entity) => (
                      <Badge key={`${entity.entity_type}:${entity.entity_value}`} variant="outline">
                        {entity.entity_type}: {entity.entity_value}
                      </Badge>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={analyzing} onClick={runAnalysis}>
                      <Brain className={cn("mr-2 h-4 w-4", analyzing ? "animate-pulse" : "")} />
                      {analyzing ? "Analyzing..." : "Analyze with OpenClaw"}
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {analysis ? (
            <Card>
              <CardHeader>
                <CardTitle>Evidence-backed recommendation</CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">
                <div className="grid gap-4 md:grid-cols-3">
                  <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Recommendation</p>
                    <p className="mt-2 text-lg font-semibold capitalize text-slate-950">{recommendationLabel(analysis.recommendation)}</p>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Confidence</p>
                    <p className="mt-2 text-lg font-semibold capitalize text-slate-950">{analysis.confidence}</p>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Source</p>
                    <p className="mt-2 text-lg font-semibold text-slate-950">OpenClaw + Evidence</p>
                  </div>
                </div>

                <div className="rounded-xl border border-indigo-100 bg-indigo-50/60 p-4 text-sm leading-6 text-slate-700">
                  {analysis.openclaw_explanation}
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-slate-950">Safety gates</h3>
                  <div className="mt-3 grid gap-2 md:grid-cols-2">
                    {analysis.safety_gates.map((gate) => (
                      <div key={gate.key} className="flex gap-3 rounded-xl border border-slate-100 bg-white p-3">
                        {gate.triggered ? <AlertTriangle className="h-5 w-5 text-amber-600" /> : <ShieldCheck className="h-5 w-5 text-emerald-600" />}
                        <div>
                          <p className="text-sm font-semibold text-slate-900">{gate.label}</p>
                          <p className="text-xs leading-5 text-slate-500">{gate.detail}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-slate-950">Similar alert memory</h3>
                  <div className="mt-3 space-y-2">
                    {analysis.similar_alerts.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-slate-200 p-5 text-sm text-slate-500">No similar historical alerts found in this tenant.</div>
                    ) : (
                      analysis.similar_alerts.map((item) => (
                        <div key={item.alert_id} className="rounded-xl border border-slate-100 bg-white p-3">
                          <div className="flex items-start justify-between gap-3">
                            <div>
                              <p className="text-sm font-semibold text-slate-950">{item.title}</p>
                              <p className="mt-1 text-xs text-slate-500">{item.rule_name || "Unknown rule"} - score {item.similarity_score}</p>
                            </div>
                            {item.prior_decision ? <Badge variant="blue">{item.prior_decision.replace(/_/g, " ")}</Badge> : null}
                          </div>
                          {item.prior_notes ? <p className="mt-2 text-xs leading-5 text-slate-600">{item.prior_notes}</p> : null}
                        </div>
                      ))
                    )}
                  </div>
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-slate-950">IAM context</h3>
                  <pre className="mt-3 max-h-64 overflow-auto rounded-xl bg-slate-950 p-4 text-xs text-slate-100">
                    {JSON.stringify(analysis.iam_context, null, 2)}
                  </pre>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {detail ? (
            <Card>
              <CardHeader>
                <CardTitle>Human decision</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <Textarea
                  aria-label="Analyst decision notes"
                  placeholder="Add analyst notes. These notes stay local and do not update Sentinel."
                  value={decisionNote}
                  onChange={(event) => setDecisionNote(event.target.value)}
                />
                <div className="grid gap-2 sm:grid-cols-4">
                  {(Object.keys(decisionLabels) as SocDecision[]).map((item) => (
                    <Button
                      key={item}
                      variant={item === "true_positive" || item === "escalate" ? "destructive" : item === "false_positive" ? "outline" : "secondary"}
                      onClick={() => recordDecision(item)}
                    >
                      {item === "false_positive" ? <XCircle className="mr-2 h-4 w-4" /> : null}
                      {item === "benign_positive" ? <CheckCircle2 className="mr-2 h-4 w-4" /> : null}
                      {item === "true_positive" || item === "escalate" ? <ShieldAlert className="mr-2 h-4 w-4" /> : null}
                      {decisionLabels[item]}
                    </Button>
                  ))}
                </div>
                {detail.decisions.length ? (
                  <div className="space-y-2">
                    <p className="text-sm font-semibold text-slate-950">Decision history</p>
                    {detail.decisions.map((item) => (
                      <div key={item.id} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-sm">
                        <div className="flex items-center justify-between gap-3">
                          <Badge variant="outline">{item.decision.replace(/_/g, " ")}</Badge>
                          <span className="text-xs text-slate-500">{formatDateTime(item.created_at)}</span>
                        </div>
                        {item.notes ? <p className="mt-2 leading-5 text-slate-600">{item.notes}</p> : null}
                      </div>
                    ))}
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
