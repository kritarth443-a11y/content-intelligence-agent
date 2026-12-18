"use client";

import { useState, type ReactNode } from "react";
import { DevPreviewBanner } from "@/components/shell/DevPreviewBanner";
import { DevPreviewProvider } from "@/components/shell/DevPreviewContext";
import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import type { PreviewState } from "@/lib/types/domain";

export interface AppShellProps {
  children: ReactNode;
  initialPreviewState?: PreviewState;
}

export function AppShell({ children, initialPreviewState = "populated" }: AppShellProps) {
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  return (
    <DevPreviewProvider initialState={initialPreviewState}>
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
              {children}
            </div>
          </main>
        </div>
      </div>
    </DevPreviewProvider>
  );
}
