import { Search, UserCheck } from "lucide-react";

import type { GraphManagerResult, GraphUserResult } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type ManagerRoutingPanelProps = {
  manager: GraphManagerResult | null;
  loading: boolean;
  error: string | null;
  query: string;
  results: GraphUserResult[];
  onQueryChange: (value: string) => void;
  onSearch: () => void;
  onSelect: (person: GraphUserResult) => void;
};

export function ManagerRoutingPanel({
  manager,
  loading,
  error,
  query,
  results,
  onQueryChange,
  onSearch,
  onSelect,
}: ManagerRoutingPanelProps) {
  const hasManager = Boolean(manager?.email);

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-900">Approval routing</p>
          <p className="mt-1 text-sm text-slate-500">
            Approver is resolved from Microsoft Graph when available. Search below to manually route this request.
          </p>
        </div>
        {hasManager ? (
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
            <UserCheck className="h-3.5 w-3.5" />
            Approver selected
          </span>
        ) : null}
      </div>

      <div className="mt-4 rounded-xl border border-white bg-white px-4 py-3">
        {loading ? (
          <p className="text-sm text-slate-500">Resolving approver from Graph...</p>
        ) : hasManager ? (
          <div>
            <p className="font-semibold text-slate-900">{manager?.display_name || manager?.email}</p>
            <p className="mt-1 text-sm text-slate-500">{manager?.email}</p>
            {manager?.job_title ? <p className="mt-1 text-xs text-slate-500">{manager.job_title}</p> : null}
          </div>
        ) : (
          <p className="text-sm text-amber-700">{error || "Approver not returned by Microsoft Graph. Select an approver manually or use IAM operations fallback."}</p>
        )}
      </div>

      <div className="mt-4 flex gap-3">
        <Input
          placeholder="Search approver override"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              onSearch();
            }
          }}
        />
        <Button className="rounded-xl" disabled={loading} onClick={onSearch} type="button" variant="outline">
          <Search className="mr-2 h-4 w-4" />
          Search
        </Button>
      </div>

      {results.length > 0 ? (
        <div className="mt-3 grid gap-2">
          {results.slice(0, 4).map((person) => (
            <button
              className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-left transition hover:border-[#bfe56f] hover:bg-[#effad8]"
              key={person.id}
              onClick={() => onSelect(person)}
              type="button"
            >
              <p className="font-semibold text-slate-900">{person.display_name}</p>
              <p className="mt-1 text-sm text-slate-500">{person.email}</p>
              <p className="mt-1 text-xs text-slate-500">{person.job_title || "Title unavailable"}</p>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
