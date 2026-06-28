import { Sparkles } from "lucide-react";

import type { SuggestionCard as SuggestionCardData } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

type Props = {
  card: SuggestionCardData;
  onUseSuggestion?: (value: string) => void;
};

export function SuggestionCard({ card, onUseSuggestion }: Props) {
  return (
    <div className="rounded-[22px] border border-emerald-200 bg-emerald-50/75 p-4 shadow-[0_14px_34px_-28px_rgba(5,150,105,0.18)]">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-950">{card.title}</p>
          <p className="mt-1 text-sm text-slate-600">
            {card.employee_name || card.role || "Access suggestions"}{card.department ? ` · ${card.department}` : ""}
          </p>
        </div>
        <Badge variant="green">{card.based_on || "Suggested"}</Badge>
      </div>
      <div className="space-y-2">
        {card.items.map((item) => (
          <div key={`${item.application}-${item.permission_level}`} className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white px-3 py-2.5 shadow-sm">
            <div>
              <p className="font-medium text-slate-900">{item.application}</p>
              <p className="text-sm text-slate-500">{item.permission_level}</p>
            </div>
            <div className="flex items-center gap-2">
              {item.confidence ? <Badge variant="outline">{item.confidence}</Badge> : null}
              {onUseSuggestion ? (
                <Button className="gap-2" onClick={() => onUseSuggestion(`${item.application} ${item.permission_level}`)} size="sm" variant="outline">
                  <Sparkles className="h-4 w-4" />
                  Use
                </Button>
              ) : null}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
