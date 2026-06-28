import { cn } from "@/lib/utils";

type BrandMarkProps = {
  className?: string;
  variant?: "color" | "mono-light" | "mono-dark";
};

const variants = {
  color: {
    outerLeft: "#8BD80B",
    innerLeft: "#B7E84B",
    innerRight: "#B9C2D3",
    outerRight: "#6F7888",
    center: "#1B1B1A",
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

export function InceptionWordmark({ className }: { className?: string }) {
  return (
    <div
      aria-label="Inception42"
      className={cn(
        "relative h-12 w-44 overflow-hidden rounded-xl bg-[#1b1b1a] ring-1 ring-white/10",
        className,
      )}
      role="img"
    >
      <div
        className="absolute inset-0 bg-[url('/brand/inception42-background.jpg')] bg-[length:720px_auto] bg-[position:0.8rem_0.7rem] bg-no-repeat"
      />
    </div>
  );
}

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
