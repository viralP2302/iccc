import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-slate-100 text-slate-700",
        outline: "border-gray-200 bg-white text-slate-600",
        indigo: "border-[#d4ec9d] bg-[#effad8] text-[#2f4700]",
        green: "border-emerald-100 bg-emerald-50 text-emerald-700",
        yellow: "border-amber-100 bg-amber-50 text-amber-700",
        red: "border-rose-100 bg-rose-50 text-rose-700",
        blue: "border-sky-100 bg-sky-50 text-sky-700",
        violet: "border-violet-100 bg-violet-50 text-violet-700",
        gray: "border-slate-200 bg-slate-100 text-slate-600",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
