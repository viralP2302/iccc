"use client";

import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";

import { Spinner } from "@/components/ui/spinner";
import { api, type GraphUserResult } from "@/lib/api";

export type PickedUser = { email: string; name: string };

/**
 * Debounced Entra user search + select (reused for approver and app-owner pickers).
 * Mirrors the add/remove-access search UX: type >= 2 chars, 300ms debounce,
 * pick from a dropdown, selected user shows as a clearable chip.
 */
export function UserPicker({
  value,
  onChange,
  label = "User",
  placeholder = "Search a person…",
  required = false,
}: {
  value: PickedUser | null;
  onChange: (user: PickedUser | null) => void;
  label?: string;
  placeholder?: string;
  required?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<GraphUserResult[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const q = query.trim();
    if (value || q.length < 2) {
      setResults([]);
      setOpen(false);
      return;
    }
    let active = true;
    setLoading(true);
    const handle = setTimeout(async () => {
      try {
        const res = await api.searchUser(q);
        if (active) {
          setResults(res);
          setOpen(true);
        }
      } catch {
        if (active) setResults([]);
      } finally {
        if (active) setLoading(false);
      }
    }, 300);
    return () => {
      active = false;
      clearTimeout(handle);
    };
  }, [query, value]);

  if (value) {
    return (
      <div>
        <label className="text-xs font-medium text-slate-600">{label}</label>
        <div className="mt-1 flex items-center justify-between gap-2 rounded-lg border border-[#a9d466] bg-[#f7fce9] px-3 py-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-slate-900">{value.name}</p>
            <p className="truncate text-xs text-slate-500">{value.email}</p>
          </div>
          <button
            type="button"
            onClick={() => {
              onChange(null);
              setQuery("");
            }}
            className="inline-flex h-6 w-6 items-center justify-center rounded-md text-slate-400 transition hover:bg-white hover:text-rose-600"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="relative">
      <label className="text-xs font-medium text-slate-600">
        {label} {required ? <span className="text-rose-500">*</span> : null}
      </label>
      <div className="relative mt-1">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          placeholder={placeholder}
          className="w-full rounded-lg border border-gray-200 py-2 pl-9 pr-8 text-sm outline-none focus:border-[#a9d466]"
        />
        {loading ? <Spinner size={14} className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400" /> : null}
      </div>
      {open && results.length > 0 ? (
        <div className="absolute z-10 mt-1 max-h-52 w-full overflow-y-auto rounded-lg border border-gray-200 bg-white py-1 shadow-lg">
          {results.map((u) => (
            <button
              key={u.id}
              type="button"
              onClick={() => {
                onChange({ email: u.email, name: u.display_name });
                setOpen(false);
                setQuery("");
              }}
              className="flex w-full flex-col items-start px-3 py-1.5 text-left transition hover:bg-slate-50"
            >
              <span className="text-sm text-slate-900">{u.display_name}</span>
              <span className="text-xs text-slate-500">{u.email}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
