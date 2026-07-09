"use client";

import { useEffect, useMemo, useState } from "react";
import { CalendarDays, RefreshCw, Search, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InlineLoading, Spinner } from "@/components/ui/spinner";
import { UserPicker, type PickedUser } from "@/components/app-review/user-picker";
import { cn } from "@/lib/utils";
import {
  api,
  formatDateTime,
  type CatalogApp,
  type ReviewCadence,
  type ReviewScheduleDetail,
} from "@/lib/api";

const CADENCE_OPTIONS: Array<{ value: ReviewCadence; label: string; hint: string }> = [
  { value: "one_time", label: "One-time", hint: "Runs once on the start date" },
  { value: "every_2_days", label: "Every 2 days", hint: "Test cadence" },
  { value: "monthly", label: "Monthly", hint: "Recurs every month" },
  { value: "every_3_months", label: "Every 3 months", hint: "Quarterly cadence" },
  { value: "every_6_months", label: "Every 6 months", hint: "Twice a year" },
  { value: "yearly", label: "Yearly", hint: "Once a year" },
];

export function CreateScheduleModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (schedule: ReviewScheduleDetail) => void;
}) {
  const [name, setName] = useState(() => {
    const month = new Date().toLocaleString("en-US", { month: "long", year: "numeric" });
    return `${month} scheduled review`;
  });
  const [catalog, setCatalog] = useState<CatalogApp[]>([]);
  const [syncedAt, setSyncedAt] = useState<string | null>(null);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Record<string, CatalogApp>>({});
  const [owner, setOwner] = useState<PickedUser | null>(null);
  const [cadence, setCadence] = useState<ReviewCadence>("monthly");
  const [startDate, setStartDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCatalog = async () => {
    setLoadingCatalog(true);
    try {
      const res = await api.getAppCatalog();
      setCatalog(res.apps);
      setSyncedAt(res.synced_at);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load app catalog.");
    } finally {
      setLoadingCatalog(false);
    }
  };

  useEffect(() => {
    void loadCatalog();
  }, []);

  // Trigger a live Graph refresh, then poll the cache until synced_at advances.
  const fetchLatest = async () => {
    setRefreshing(true);
    setError(null);
    const before = syncedAt;
    try {
      await api.refreshAppCatalog();
      for (let attempt = 0; attempt < 20; attempt += 1) {
        await new Promise((r) => setTimeout(r, 3000));
        const res = await api.getAppCatalog();
        if (res.synced_at && res.synced_at !== before) {
          setCatalog(res.apps);
          setSyncedAt(res.synced_at);
          break;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to refresh apps.");
    } finally {
      setRefreshing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter((a) => a.display_name.toLowerCase().includes(q));
  }, [catalog, query]);

  const selectedCount = Object.keys(selected).length;

  const toggle = (app: CatalogApp) => {
    setSelected((cur) => {
      const next = { ...cur };
      if (next[app.sp_object_id]) delete next[app.sp_object_id];
      else next[app.sp_object_id] = app;
      return next;
    });
  };

  const canSubmit = name.trim().length >= 3 && selectedCount > 0 && !!owner && !!startDate && !saving;

  const submit = async () => {
    if (!owner) return;
    setSaving(true);
    setError(null);
    try {
      const created = await api.createReviewSchedule({
        name: name.trim(),
        owner_email: owner.email,
        owner_name: owner.name,
        cadence,
        start_date: new Date(startDate).toISOString(),
        apps: Object.values(selected).map((a) => ({
          sp_object_id: a.sp_object_id,
          app_id: a.app_id,
          display_name: a.display_name,
        })),
      });
      onCreated(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create schedule.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-gray-100 px-6 py-4">
          <div>
            <h3 className="text-base font-semibold text-slate-950">Schedule a review</h3>
            <p className="text-xs text-slate-500">Pick apps, assign an owner, and choose how often the review should run automatically.</p>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {error ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{error}</div> : null}

          <label className="block text-sm font-medium text-slate-700">
            Schedule name
            <Input className="mt-2" value={name} onChange={(e) => setName(e.target.value)} />
          </label>

          {/* App picklist */}
          <div>
            <div className="flex items-center justify-between gap-2">
              <label className="text-sm font-medium text-slate-700">
                Applications <span className="text-rose-500">*</span>
                <span className="ml-2 text-xs font-normal text-slate-400">{selectedCount} selected</span>
              </label>
              <div className="flex items-center gap-2">
                <span className="text-[11px] text-slate-400">
                  {syncedAt ? `Cached ${formatDateTime(syncedAt)}` : "Not cached yet"}
                </span>
                <Button variant="outline" size="sm" onClick={() => void fetchLatest()} disabled={refreshing}>
                  {refreshing ? <Spinner size={14} /> : <RefreshCw className="mr-1.5 h-3.5 w-3.5" />}
                  Fetch latest apps
                </Button>
              </div>
            </div>

            <div className="relative mt-2">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search apps…"
                className="w-full rounded-lg border border-gray-200 py-2 pl-9 pr-3 text-sm outline-none focus:border-[#a9d466]"
              />
            </div>

            <div className="mt-2 max-h-64 overflow-y-auto rounded-xl border border-gray-200">
              {loadingCatalog ? (
                <div className="flex justify-center p-6">
                  <InlineLoading label="Loading apps…" />
                </div>
              ) : filtered.length === 0 ? (
                <div className="p-6 text-center text-sm text-slate-500">
                  {catalog.length === 0 ? "No cached apps. Click \u201cFetch latest apps\u201d to load them from Entra." : "No apps match your search."}
                </div>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {filtered.map((app) => {
                    const checked = !!selected[app.sp_object_id];
                    return (
                      <li key={app.sp_object_id}>
                        <label className={cn("flex cursor-pointer items-center gap-3 px-3 py-2 text-sm transition hover:bg-slate-50", checked && "bg-[#f7fce9]")}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggle(app)}
                            className="h-4 w-4 rounded border-slate-300"
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-medium text-slate-800">{app.display_name}</span>
                            <span className="block truncate text-xs text-slate-400">
                              {(app.app_source ?? "app")}{app.sso_type && app.sso_type !== "none" ? ` · ${app.sso_type.toUpperCase()}` : ""}
                              {app.account_enabled === false ? " · disabled" : ""}
                            </span>
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>

          {/* Owner */}
          <UserPicker value={owner} onChange={setOwner} label="App owner" placeholder="Search the owner…" required />

          {/* Cadence */}
          <div>
            <p className="text-sm font-medium text-slate-700">Cadence</p>
            <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {CADENCE_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setCadence(opt.value)}
                  className={cn(
                    "flex flex-col items-start rounded-xl border px-3 py-2 text-left transition",
                    cadence === opt.value ? "border-[#a9d466] bg-[#f7fce9]" : "border-gray-200 hover:bg-slate-50",
                  )}
                >
                  <span className="text-sm font-medium text-slate-800">{opt.label}</span>
                  <span className="text-[11px] text-slate-400">{opt.hint}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Start date */}
          <label className="block text-sm font-medium text-slate-700">
            <span className="inline-flex items-center gap-1.5">
              <CalendarDays className="h-4 w-4 text-slate-400" /> {cadence === "one_time" ? "Run date" : "First run date"}
            </span>
            <Input className="mt-2 max-w-xs" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-gray-100 px-6 py-3">
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" disabled={!canSubmit} onClick={() => void submit()}>
            {saving ? <Spinner size={14} className="text-white" /> : "Create schedule"}
          </Button>
        </div>
      </div>
    </div>
  );
}
