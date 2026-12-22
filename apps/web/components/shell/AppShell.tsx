"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { AuthGuard, AuthProvider } from "@/components/auth";
import { BackendHealthIndicator } from "@/components/shell/BackendHealthIndicator";
import { DevPreviewBanner } from "@/components/shell/DevPreviewBanner";
import { DevPreviewProvider } from "@/components/shell/DevPreviewContext";
import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import type { ApiAuthMe } from "@/lib/api-client";
import { isPublicAuthRoute } from "@/lib/navigation";
import type { PreviewState } from "@/lib/types/domain";

export interface AppShellProps {
  children: ReactNode;
  initialPreviewState?: PreviewState;
  initialAuth?: ApiAuthMe | null;
  skipAuthFetch?: boolean;
}

export function AppShell({
  children,
  initialPreviewState = "populated",
  initialAuth = null,
  skipAuthFetch = false,
}: AppShellProps) {
  const pathname = usePathname();
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  const isPublic = isPublicAuthRoute(pathname);

  return (
    <AuthProvider initialAuth={initialAuth} skipInitialFetch={skipAuthFetch}>
      <DevPreviewProvider initialState={initialPreviewState}>
        {isPublic ? (
          <div className="flex min-h-screen flex-col bg-zinc-950 text-zinc-100">
            <a
              href="#main-content"
              className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-zinc-950 focus:outline-none focus:ring-2 focus:ring-sky-300"
            >
              Skip to main content
            </a>
            <header className="flex h-16 items-center justify-between border-b border-zinc-800 bg-zinc-950/90 px-4 sm:px-6">
              <Link
                href="/login"
                className="flex items-center gap-2.5 text-sm font-semibold tracking-tight text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                <span
                  aria-hidden="true"
                  className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/20 text-xs font-bold text-sky-300 ring-1 ring-sky-400/30"
                >
                  CI
                </span>
                <span>Content Intel</span>
              </Link>
              <BackendHealthIndicator />
            </header>
            <main
              id="main-content"
              tabIndex={-1}
              className="flex flex-1 items-center justify-center px-4 py-10 focus:outline-none sm:px-6"
            >
              <div className="w-full max-w-lg">{children}</div>
            </main>
          </div>
        ) : (
          <div className="relative flex min-h-screen bg-zinc-950 text-zinc-100">
            <a
              href="#main-content"
              className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-zinc-950 focus:outline-none focus:ring-2 focus:ring-sky-300"
            >
              Skip to main content
            </a>

            <Sidebar
              collapsed={isSidebarCollapsed}
              onToggleCollapse={() => setIsSidebarCollapsed((prev) => !prev)}
              isMobileMenuOpen={isMobileMenuOpen}
              onCloseMobileMenu={() => setIsMobileMenuOpen(false)}
            />

            <div className="flex min-w-0 flex-1 flex-col">
              <TopBar onOpenMobileMenu={() => setIsMobileMenuOpen(true)} />
              <main
                id="main-content"
                tabIndex={-1}
                className="flex-1 px-4 py-6 focus:outline-none sm:px-6 lg:px-8"
              >
                <div className="mx-auto w-full max-w-6xl">
                  <DevPreviewBanner />
                  <AuthGuard>{children}</AuthGuard>
                </div>
              </main>
            </div>
          </div>
        )}
      </DevPreviewProvider>
    </AuthProvider>
  );
}
