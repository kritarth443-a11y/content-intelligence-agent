import type { ReactNode } from "react";

export interface SuccessBannerProps {
  title?: string;
  message: string;
  action?: ReactNode;
  onDismiss?: () => void;
  className?: string;
}

export function SuccessBanner({
  title,
  message,
  action,
  onDismiss,
  className,
}: SuccessBannerProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={[
        "flex flex-col gap-3 rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-3.5 text-sm text-emerald-100 sm:flex-row sm:items-center sm:justify-between",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className="flex items-start gap-3">
        <svg
          aria-hidden="true"
          className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400"
          viewBox="0 0 20 20"
          fill="currentColor"
        >
          <path
            fillRule="evenodd"
            d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.857-9.809a.75.75 0 00-1.214-.882l-3.483 4.79-1.88-1.88a.75.75 0 10-1.06 1.061l2.5 2.5a.75.75 0 001.137-.089l4-5.5z"
            clipRule="evenodd"
          />
        </svg>
        <div>
          {title ? <p className="font-semibold text-emerald-100">{title}</p> : null}
          <p className={title ? "mt-0.5 text-emerald-200/90" : "text-emerald-100"}>{message}</p>
        </div>
      </div>
      {action || onDismiss ? (
        <div className="flex items-center gap-2 self-end sm:self-center">
          {action}
          {onDismiss ? (
            <button
              type="button"
              onClick={onDismiss}
              aria-label="Dismiss success banner"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-emerald-200 transition-colors hover:bg-emerald-900/60 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <svg aria-hidden="true" className="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
                <path d="M6.28 5.22a.75.75 0 00-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 101.06 1.06L10 11.06l3.72 3.72a.75.75 0 101.06-1.06L11.06 10l3.72-3.72a.75.75 0 00-1.06-1.06L10 8.94 6.28 5.22z" />
              </svg>
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
