import type { ReactNode } from "react";

export type NotificationVariant = "info" | "success" | "warning" | "error";

interface NotificationBaseProps {
  variant?: NotificationVariant;
  title?: string;
  onDismiss?: () => void;
  className?: string;
  action?: ReactNode;
}

export type NotificationProps = NotificationBaseProps &
  ({ message: string; description?: never } | { description: string; message?: never });

const VARIANT_STYLES: Record<NotificationVariant, string> = {
  info: "border-sky-500/40 bg-sky-950/35 text-sky-100",
  success: "border-emerald-500/40 bg-emerald-950/35 text-emerald-100",
  warning: "border-amber-500/40 bg-amber-950/35 text-amber-100",
  error: "border-rose-500/40 bg-rose-950/40 text-rose-100",
};

const ICON_COLORS: Record<NotificationVariant, string> = {
  info: "text-sky-400",
  success: "text-emerald-400",
  warning: "text-amber-400",
  error: "text-rose-400",
};

function NotificationIcon({ variant }: { variant: NotificationVariant }): ReactNode {
  const iconClass = `h-5 w-5 shrink-0 ${ICON_COLORS[variant]}`;

  if (variant === "success") {
    return (
      <svg aria-hidden="true" className={iconClass} viewBox="0 0 20 20" fill="currentColor">
        <path
          fillRule="evenodd"
          d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.857-9.809a.75.75 0 00-1.214-.882l-3.483 4.79-1.88-1.88a.75.75 0 10-1.06 1.061l2.5 2.5a.75.75 0 001.137-.089l4-5.5z"
          clipRule="evenodd"
        />
      </svg>
    );
  }

  if (variant === "warning" || variant === "error") {
    return (
      <svg aria-hidden="true" className={iconClass} viewBox="0 0 20 20" fill="currentColor">
        <path
          fillRule="evenodd"
          d="M8.485 2.495c.673-1.167 2.357-1.167 3.03 0l6.28 10.875c.673 1.167-.17 2.625-1.516 2.625H3.72c-1.347 0-2.189-1.458-1.515-2.625L8.485 2.495zM10 6a.75.75 0 01.75.75v3.5a.75.75 0 01-1.5 0v-3.5A.75.75 0 0110 6zm0 9a1 1 0 100-2 1 1 0 000 2z"
          clipRule="evenodd"
        />
      </svg>
    );
  }

  return (
    <svg aria-hidden="true" className={iconClass} viewBox="0 0 20 20" fill="currentColor">
      <path
        fillRule="evenodd"
        d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a.75.75 0 000 1.5h.253a.25.25 0 01.244.304l-.459 2.066A1.75 1.75 0 0010.747 15H11a.75.75 0 000-1.5h-.253a.25.25 0 01-.244-.304l.459-2.066A1.75 1.75 0 009.253 9H9z"
        clipRule="evenodd"
      />
    </svg>
  );
}

export function Notification({
  variant = "info",
  title,
  message,
  description,
  action,
  onDismiss,
  className,
}: NotificationProps) {
  const isAssertive = variant === "error" || variant === "warning";
  const content = message ?? description;

  return (
    <div
      role={isAssertive ? "alert" : "status"}
      aria-live={isAssertive ? "assertive" : "polite"}
      className={[
        "flex items-start gap-3 rounded-xl border px-4 py-3 text-sm",
        VARIANT_STYLES[variant],
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <NotificationIcon variant={variant} />
      <div className="min-w-0 flex-1">
        {title ? <p className="font-semibold">{title}</p> : null}
        <p className={title ? "mt-0.5 text-zinc-200/90" : ""}>{content}</p>
        {action ? <div className="mt-2">{action}</div> : null}
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-zinc-300 transition-colors hover:bg-zinc-800/70 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          <svg aria-hidden="true" className="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
            <path d="M6.28 5.22a.75.75 0 00-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 101.06 1.06L10 11.06l3.72 3.72a.75.75 0 101.06-1.06L11.06 10l3.72-3.72a.75.75 0 00-1.06-1.06L10 8.94 6.28 5.22z" />
          </svg>
        </button>
      ) : null}
    </div>
  );
}
