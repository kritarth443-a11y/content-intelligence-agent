export type LoadingStateVariant = "skeleton" | "spinner";

export interface LoadingStateProps {
  variant?: LoadingStateVariant;
  label?: string;
  rows?: number;
  className?: string;
}

export function LoadingState({
  variant = "spinner",
  label = "Loading...",
  rows = 3,
  className,
}: LoadingStateProps) {
  const safeRows = Math.max(1, Math.min(rows, 12));

  if (variant === "skeleton") {
    return (
      <div
        role="status"
        aria-live="polite"
        aria-label={label}
        className={["rounded-xl border border-zinc-800 bg-zinc-900/50 p-6", className]
          .filter(Boolean)
          .join(" ")}
      >
        <span className="sr-only">{label}</span>
        <div aria-hidden="true" className="space-y-3">
          {Array.from({ length: safeRows }).map((_, index) => (
            <div
              key={index}
              className={[
                "h-4 animate-pulse rounded bg-zinc-800",
                index === safeRows - 1 ? "w-2/3" : "w-full",
              ].join(" ")}
            />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={[
        "flex items-center gap-3 rounded-xl border border-zinc-800 bg-zinc-900/50 px-5 py-4 text-sm text-zinc-300",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <svg
        aria-hidden="true"
        className="h-5 w-5 shrink-0 animate-spin text-sky-400"
        viewBox="0 0 24 24"
        fill="none"
      >
        <circle
          className="opacity-25"
          cx="12"
          cy="12"
          r="10"
          stroke="currentColor"
          strokeWidth="3"
        />
        <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8v3a5 5 0 00-5 5H4z" />
      </svg>
      <span>{label}</span>
    </div>
  );
}
