import { AlertTriangle, RotateCcw } from "lucide-react";

import type { ErrorCard as ErrorCardData } from "@/lib/api";
import { Button } from "@/components/ui/button";

type Props = {
  card: ErrorCardData;
  onRetry?: () => void;
};

export function ErrorCard({ card, onRetry }: Props) {
  return (
    <div className="rounded-[22px] border border-rose-200 bg-rose-50/75 p-4 shadow-[0_14px_34px_-28px_rgba(225,29,72,0.16)]">
      <div className="flex items-start gap-3">
        <div className="rounded-full bg-white p-2 text-rose-600 shadow-sm">
          <AlertTriangle className="h-4 w-4" />
        </div>
        <div className="flex-1">
          <p className="text-sm font-semibold text-slate-950">{card.title}</p>
          <p className="mt-1 text-sm text-slate-600">{card.message}</p>
          {card.recoverable && onRetry ? (
            <Button className="mt-3 gap-2 rounded-xl" onClick={onRetry} size="sm" variant="outline">
              <RotateCcw className="h-4 w-4" />
              {card.retry_label || "Retry"}
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
