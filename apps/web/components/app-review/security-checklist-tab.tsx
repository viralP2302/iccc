"use client";

import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { InlineLoading, Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import { api, formatDateTime, type SecurityRule } from "@/lib/api";

const OUTCOME_LABEL: Record<string, string> = { flag: "Flag", manual: "Needs manual review", safe: "Safe" };
const OUTCOME_BADGE: Record<string, "red" | "yellow" | "green"> = { flag: "red", manual: "yellow", safe: "green" };

// Rule keys that use a numeric threshold.
const THRESHOLD_KEYS = new Set(["many_direct_users"]);

export function SecurityChecklistTab() {
  const [rules, setRules] = useState<SecurityRule[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setError(null);
    try {
      setRules(await api.getSecurityRules());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load security rules.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const onSaved = (updated: SecurityRule) =>
    setRules((cur) => cur.map((r) => (r.id === updated.id ? updated : r)));

  return (
    <div className="space-y-4">
      {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-[#eef7dc] text-[#2f4700]">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div>
              <CardTitle>Security checklist</CardTitle>
              <p className="text-xs text-slate-500">
                Rules that classify each app as Safe, Flag, or Needs manual review during scheduled runs. Editing requires a security admin role.
              </p>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex justify-center rounded-xl border border-dashed border-slate-200 p-8">
              <InlineLoading label="Loading rules…" />
            </div>
          ) : rules.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">No rules defined.</div>
          ) : (
            <div className="space-y-3">
              {rules.map((rule) => (
                <RuleRow key={rule.id} rule={rule} onSaved={onSaved} onError={setError} />
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function RuleRow({
  rule,
  onSaved,
  onError,
}: {
  rule: SecurityRule;
  onSaved: (rule: SecurityRule) => void;
  onError: (msg: string) => void;
}) {
  const [enabled, setEnabled] = useState(rule.enabled);
  const [severity, setSeverity] = useState(rule.severity);
  const [outcome, setOutcome] = useState(rule.outcome);
  const [threshold, setThreshold] = useState<string>(rule.threshold != null ? String(rule.threshold) : "");
  const [saving, setSaving] = useState(false);

  const hasThreshold = THRESHOLD_KEYS.has(rule.key);
  const dirty =
    enabled !== rule.enabled ||
    severity !== rule.severity ||
    outcome !== rule.outcome ||
    (hasThreshold && String(rule.threshold ?? "") !== threshold);

  const save = async () => {
    setSaving(true);
    try {
      const updated = await api.updateSecurityRule(rule.id, {
        enabled,
        severity,
        outcome,
        threshold: hasThreshold ? (threshold.trim() === "" ? null : Number(threshold)) : undefined,
      });
      onSaved(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Unable to save rule (security admin required).");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className={cn("rounded-xl border p-4 transition", enabled ? "border-gray-200 bg-white" : "border-gray-200 bg-slate-50/60")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-slate-900">{rule.label}</span>
            <Badge variant={OUTCOME_BADGE[outcome] ?? "gray"}>{OUTCOME_LABEL[outcome] ?? outcome}</Badge>
            {!enabled ? <Badge variant="gray">disabled</Badge> : null}
          </div>
          {rule.description ? <p className="mt-1 text-xs text-slate-500">{rule.description}</p> : null}
          {rule.updated_by_email ? (
            <p className="mt-1 text-[11px] text-slate-400">Last edited by {rule.updated_by_email} · {formatDateTime(rule.updated_at)}</p>
          ) : null}
        </div>
        <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-600">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} className="h-4 w-4 rounded border-slate-300" />
          Enabled
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-slate-600">
          Severity
          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value as SecurityRule["severity"])}
            className="mt-1 block rounded-lg border border-gray-200 px-2 py-1.5 text-sm outline-none focus:border-[#a9d466]"
          >
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </label>
        <label className="text-xs font-medium text-slate-600">
          Outcome
          <select
            value={outcome}
            onChange={(e) => setOutcome(e.target.value as SecurityRule["outcome"])}
            className="mt-1 block rounded-lg border border-gray-200 px-2 py-1.5 text-sm outline-none focus:border-[#a9d466]"
          >
            <option value="flag">Flag</option>
            <option value="manual">Needs manual review</option>
            <option value="safe">Safe</option>
          </select>
        </label>
        {hasThreshold ? (
          <label className="text-xs font-medium text-slate-600">
            Threshold
            <Input
              type="number"
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="mt-1 w-28"
            />
          </label>
        ) : null}
        <div className="ml-auto">
          <Button size="sm" disabled={!dirty || saving} onClick={() => void save()}>
            {saving ? <Spinner size={14} className="text-white" /> : "Save"}
          </Button>
        </div>
      </div>
    </div>
  );
}
