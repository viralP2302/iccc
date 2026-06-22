import { cn } from "@/lib/utils";

type BrandMarkProps = {
  className?: string;
  variant?: "color" | "mono-light" | "mono-dark";
};

const variants = {
  color: {
    outerLeft: "#F26A3D",
    innerLeft: "#E9492F",
    innerRight: "#3346B6",
    outerRight: "#4B53D0",
    center: "#3B1A1D",
  },
  "mono-light": {
    outerLeft: "#FFFFFF",
    innerLeft: "#FFFFFF",
    innerRight: "#FFFFFF",
    outerRight: "#FFFFFF",
    center: "#FFFFFF",
  },
  "mono-dark": {
    outerLeft: "#111827",
    innerLeft: "#111827",
    innerRight: "#111827",
    outerRight: "#111827",
    center: "#111827",
  },
} as const;

export function BrandMark({ className, variant = "color" }: BrandMarkProps) {
  const colors = variants[variant];

  return (
    <svg
      aria-hidden="true"
      className={cn("h-10 w-10", className)}
      fill="none"
      viewBox="0 0 64 64"
      xmlns="http://www.w3.org/2000/svg"
    >
      <path
        d="M28 10C17.5 10 9 19.9 9 32s8.5 22 19 22c-8.6-4.7-14.3-12.6-14.3-22S19.4 14.7 28 10Z"
        fill={colors.outerLeft}
      />
      <path
        d="M31 18c-7 0-12.7 6.3-12.7 14S24 46 31 46c-5.6-3.2-9.2-8-9.2-14S25.4 21.2 31 18Z"
        fill={colors.innerLeft}
      />
      <path
        d="M33 18c7 0 12.7 6.3 12.7 14S40 46 33 46c5.6-3.2 9.2-8 9.2-14S38.6 21.2 33 18Z"
        fill={colors.innerRight}
      />
      <path
        d="M36 10c10.5 0 19 9.9 19 22s-8.5 22-19 22c8.6-4.7 14.3-12.6 14.3-22S44.6 14.7 36 10Z"
        fill={colors.outerRight}
      />
      <path
        d="M28.9 26.6c-2.2 1.2-3.6 3.1-3.6 5.4s1.4 4.2 3.6 5.4c-1.5-1.2-2.3-2.8-2.3-5.4 0-2.6.8-4.2 2.3-5.4Z"
        fill={colors.center}
      />
      <path
        d="M35.1 26.6c2.2 1.2 3.6 3.1 3.6 5.4s-1.4 4.2-3.6 5.4c1.5-1.2 2.3-2.8 2.3-5.4 0-2.6-.8-4.2-2.3-5.4Z"
        fill={colors.center}
      />
    </svg>
  );
}
