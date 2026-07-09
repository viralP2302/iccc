import { Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";

/** Tiny, consistent loading spinner used across the product. */
export function Spinner({ className, size = 16 }: { className?: string; size?: number }) {
  return <Loader2 className={cn("animate-spin text-slate-400", className)} style={{ width: size, height: size }} aria-hidden />;
}

/** Spinner + optional label, for inline "loading…" states. */
export function InlineLoading({ label, className, size = 14 }: { label?: string; className?: string; size?: number }) {
  return (
    <span className={cn("inline-flex items-center gap-2 text-sm text-slate-500", className)} role="status">
      <Spinner size={size} />
      {label ? <span>{label}</span> : null}
    </span>
  );
}
