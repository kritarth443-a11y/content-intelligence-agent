"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment } from "react";
import { BackendHealthIndicator } from "@/components/shell/BackendHealthIndicator";
import { ButtonLink, Dropdown, type DropdownItem } from "@/components/ui";
import { DEV_FIXTURE_WORKSPACE_PROFILE } from "@/lib/dev-fixtures/workspace";
import { getRouteHeaderMeta } from "@/lib/navigation";

export interface TopBarProps {
  onOpenMobileMenu: () => void;
}

const PROFILE_MENU_ITEMS: DropdownItem[] = [
  {
    id: "dashboard",
    label: "Workspace Dashboard",
    description: "Overview and live backend readiness",
    href: "/dashboard",
  },
  {
    id: "settings",
    label: "Workspace Settings",
    description: "Local defaults and system diagnostics",
    href: "/settings",
  },
];

export function TopBar({ onOpenMobileMenu }: TopBarProps) {
  const pathname = usePathname();
  const headerMeta = getRouteHeaderMeta(pathname);

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-zinc-800 bg-zinc-950/90 px-4 backdrop-blur sm:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-200 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 lg:hidden"
        >
          <svg
            aria-hidden="true"
            className="h-5 w-5"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5"
            />
          </svg>
        </button>

        <div className="min-w-0">
          <nav
            aria-label="Breadcrumb"
            className="hidden items-center gap-1.5 text-xs text-zinc-400 sm:flex"
          >
            {headerMeta.breadcrumbs.map((crumb, index) => (
              <Fragment key={`${crumb.label}-${index}`}>
                {index > 0 ? (
                  <span aria-hidden="true" className="text-zinc-600">
                    /
                  </span>
                ) : null}
                {crumb.href ? (
                  <Link
                    href={crumb.href}
                    className="transition-colors hover:text-zinc-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                  >
                    {crumb.label}
                  </Link>
                ) : (
                  <span
                    className={index === headerMeta.breadcrumbs.length - 1 ? "text-zinc-200" : ""}
                  >
                    {crumb.label}
                  </span>
                )}
              </Fragment>
            ))}
          </nav>
          <p className="truncate text-sm font-semibold text-zinc-100 sm:text-base">
            {headerMeta.title}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2.5 sm:gap-3">
        <BackendHealthIndicator />

        <ButtonLink href="/upload" variant="primary" size="sm" className="hidden sm:inline-flex">
          Upload Video
        </ButtonLink>

        <Dropdown
          align="right"
          items={PROFILE_MENU_ITEMS}
          header={
            <div>
              <p className="text-xs font-semibold text-zinc-100">
                {DEV_FIXTURE_WORKSPACE_PROFILE.workspaceLabel}
              </p>
              <p className="mt-0.5 text-xs text-zinc-400">
                {DEV_FIXTURE_WORKSPACE_PROFILE.displayName} · Auth arrives in Phase 10
              </p>
            </div>
          }
          renderTrigger={({ open, triggerProps }) => (
            <button
              {...triggerProps}
              aria-label="User Profile"
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
            >
              <span
                aria-hidden="true"
                className="flex h-5 w-5 items-center justify-center rounded-full bg-sky-500/20 text-[10px] font-semibold text-sky-300"
              >
                LD
              </span>
              <span className="hidden md:inline">User Profile</span>
              <svg
                aria-hidden="true"
                className={[
                  "h-3.5 w-3.5 text-zinc-400 transition-transform",
                  open ? "rotate-180" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path
                  fillRule="evenodd"
                  d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                  clipRule="evenodd"
                />
              </svg>
            </button>
          )}
        />
      </div>
    </header>
  );
}
