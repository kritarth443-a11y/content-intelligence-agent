import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AppShell, useDevPreview } from "@/components/shell";
import type { ApiAuthMe } from "@/lib/api-client";

const { mockReplace } = vi.hoisted(() => ({
  mockReplace: vi.fn(),
}));

const MOCK_AUTH: ApiAuthMe = {
  user: {
    id: "user-1",
    email: "alex@studio.example",
    full_name: "Alex Rivera",
    avatar_url: null,
    timezone: "UTC",
    is_active: true,
    is_email_verified: true,
    last_login_at: "2026-12-16T00:00:00Z",
    created_at: "2026-12-16T00:00:00Z",
  },
  active_workspace: {
    id: "ws-1",
    name: "Creator Studio",
    slug: "creator-studio",
    role: "owner",
    plan_code: "free",
    is_personal: true,
    owner_user_id: "user-1",
    created_at: "2026-12-16T00:00:00Z",
  },
  role: "owner",
  permissions: [
    "projects:read",
    "projects:write",
    "workspace:write",
    "members:write",
    "billing:manage",
  ],
  workspaces: [
    {
      id: "ws-1",
      name: "Creator Studio",
      slug: "creator-studio",
      role: "owner",
      plan_code: "free",
      is_personal: true,
      owner_user_id: "user-1",
      created_at: "2026-12-16T00:00:00Z",
    },
  ],
  csrf_token: "csrf-test-token",
};

let currentPathname = "/dashboard";

vi.mock("next/navigation", () => ({
  usePathname: () => currentPathname,
  useRouter: () => ({
    push: vi.fn(),
    replace: mockReplace,
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

function makeHealthResponse(status: "ok" | "degraded", httpStatus: number) {
  return new Response(
    JSON.stringify({
      status,
      service: "Content Intelligence Agent",
      version: "0.1.0",
      environment: "test",
      timestamp: "2026-12-16T00:00:00Z",
      dependencies: {
        database: {
          status: status === "ok" ? "up" : "down",
          latency_ms: status === "ok" ? 1.5 : 5.0,
          detail: status === "ok" ? null : "connection refused",
        },
        redis: { status: "up", latency_ms: 0.9, detail: null },
      },
    }),
    { status: httpStatus, headers: { "Content-Type": "application/json" } },
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockReplace.mockClear();
  currentPathname = "/dashboard";
  document.body.style.overflow = "";
});

describe("AppShell navigation and layout", () => {
  it("renders all 9 primary nav items, active aria-current='page', and active workspace card", async () => {
    currentPathname = "/dashboard";
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <h1>Dashboard Content</h1>
      </AppShell>,
    );

    const primaryNav = screen.getByRole("navigation", { name: "Primary" });
    const expectedLinks: Array<{ label: string; href: string }> = [
      { label: "Dashboard", href: "/dashboard" },
      { label: "Upload", href: "/upload" },
      { label: "Projects", href: "/projects" },
      { label: "Analysis", href: "/analysis" },
      { label: "Clips", href: "/clips" },
      { label: "Publishing", href: "/publishing" },
      { label: "Exports", href: "/exports" },
      { label: "Style Coach", href: "/style-coach" },
      { label: "Settings", href: "/settings" },
    ];

    for (const item of expectedLinks) {
      const link = within(primaryNav).getByRole("link", { name: item.label });
      expect(link).toHaveAttribute("href", item.href);
      if (item.label === "Dashboard") {
        expect(link).toHaveAttribute("aria-current", "page");
      } else {
        expect(link).not.toHaveAttribute("aria-current", "page");
      }
    }

    const projectsSection = screen.getByRole("region", { name: "Workspace Projects" });
    expect(within(projectsSection).getByText("Creator Studio")).toBeInTheDocument();
    expect(
      within(projectsSection).getByText(/Role: owner · Isolated tenant storage/i),
    ).toBeInTheDocument();
    expect(
      within(projectsSection).queryByText(/Creator Workflow Walkthrough/i),
    ).not.toBeInTheDocument();

    const skipLink = screen.getByRole("link", { name: "Skip to main content" });
    expect(skipLink).toHaveAttribute("href", "#main-content");

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });

  it("highlights Projects nav item and renders breadcrumb for dynamic /projects/[projectId] routes", async () => {
    currentPathname = "/projects/proj-123";
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Project Body</div>
      </AppShell>,
    );

    const primaryNav = screen.getByRole("navigation", { name: "Primary" });
    const projectsLink = within(primaryNav).getByRole("link", { name: "Projects" });
    const dashboardLink = within(primaryNav).getByRole("link", { name: "Dashboard" });
    expect(projectsLink).toHaveAttribute("aria-current", "page");
    expect(dashboardLink).not.toHaveAttribute("aria-current", "page");

    const breadcrumb = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(breadcrumb).getByRole("link", { name: "Projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
    expect(within(breadcrumb).getByText("Project Workspace")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });

  it("toggles desktop sidebar collapsed state via aria-expanded", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    const collapseToggle = screen.getByRole("button", { name: "Toggle sidebar" });
    expect(collapseToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("region", { name: "Workspace Projects" })).toBeInTheDocument();

    fireEvent.click(collapseToggle);
    expect(collapseToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("region", { name: "Workspace Projects" })).not.toBeInTheDocument();

    fireEvent.click(collapseToggle);
    expect(collapseToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("region", { name: "Workspace Projects" })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });

  it("mounts mobile drawer dialog on open and unmounts on Escape or close button", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    const openBtn = screen.getByRole("button", { name: "Open navigation menu" });
    fireEvent.click(openBtn);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(within(dialog).getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Role: owner · Isolated tenant storage/i),
    ).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(openBtn);
    const reopenedDialog = screen.getByRole("dialog");
    const closeBtn = within(reopenedDialog).getByRole("button", { name: "Close navigation menu" });
    fireEvent.click(closeBtn);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });
});

describe("TopBar controls, BackendHealthIndicator, and Profile Dropdown", () => {
  it("renders Upload Video CTA as a link without nested button and opens User Profile menu", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    const uploadCta = screen.getByRole("link", { name: "Upload Video" });
    expect(uploadCta).toHaveAttribute("href", "/upload");
    expect(uploadCta.querySelector("button")).toBeNull();

    const profileTrigger = screen.getByRole("button", { name: "User Profile" });
    expect(profileTrigger).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(profileTrigger);
    expect(profileTrigger).toHaveAttribute("aria-expanded", "true");

    const menu = screen.getByRole("menu");
    expect(screen.getByText("alex@studio.example")).toBeInTheDocument();
    expect(screen.getByText(/Creator Studio · owner/i)).toBeInTheDocument();
    expect(within(menu).queryByText("alex@studio.example")).not.toBeInTheDocument();

    const settingsItem = within(menu).getByRole("menuitem", {
      name: /Account & Workspace Settings/i,
    });
    expect(settingsItem).toHaveAttribute("href", "/settings");
    settingsItem.addEventListener("click", (event) => event.preventDefault(), { once: true });
    fireEvent.click(settingsItem);

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });

  it("displays API Online on 200 and toggles dependency disclosure with Refresh", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    expect(screen.getByText("API Checking...")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });

    const healthButton = screen.getByRole("button", { name: /API Online/i });
    expect(healthButton).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(healthButton);
    expect(healthButton).toHaveAttribute("aria-expanded", "true");

    const detailsRegion = document.getElementById(healthButton.getAttribute("aria-controls") ?? "");
    expect(detailsRegion).not.toBeNull();
    if (detailsRegion) {
      expect(within(detailsRegion).getByText(/UP \(1\.5 ms\)/i)).toBeInTheDocument();
      expect(within(detailsRegion).getByText(/UP \(0\.9 ms\)/i)).toBeInTheDocument();
      expect(
        within(detailsRegion).getByRole("link", { name: /View full diagnostics in Settings/i }),
      ).toHaveAttribute("href", "/settings");

      const callsBeforeRefresh = fetchSpy.mock.calls.length;
      fireEvent.click(within(detailsRegion).getByRole("button", { name: "Refresh" }));
      await waitFor(() => {
        expect(fetchSpy.mock.calls.length).toBeGreaterThan(callsBeforeRefresh);
      });
    }

    fireEvent.keyDown(document, { key: "Escape" });
    expect(healthButton).toHaveAttribute("aria-expanded", "false");
  });

  it("displays API Degraded on 503 readiness response", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      makeHealthResponse("degraded", 503),
    );

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    await waitFor(() => {
      expect(screen.getByText("API Degraded")).toBeInTheDocument();
    });

    const healthButton = screen.getByRole("button", { name: /API Degraded/i });
    fireEvent.click(healthButton);
    expect(screen.getByText(/DOWN \(5 ms\)/i)).toBeInTheDocument();
  });

  it("displays API Offline when readiness fetch fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Body</div>
      </AppShell>,
    );

    await waitFor(() => {
      expect(screen.getByText("API Offline")).toBeInTheDocument();
    });

    const healthButton = screen.getByRole("button", { name: /API Offline/i });
    fireEvent.click(healthButton);
    expect(screen.getByRole("alert")).toHaveTextContent("Connection refused");
  });
});

function PreviewStateObserver() {
  const { previewState, resetPreviewState } = useDevPreview();
  return (
    <div>
      <span data-testid="preview-state-value">{previewState}</span>
      <button type="button" onClick={resetPreviewState}>
        Reset Preview State
      </button>
    </div>
  );
}

describe("DevPreviewBanner and DevPreviewProvider", () => {
  it("renders DevPreviewBanner in AppShell and switches preview states cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthResponse("ok", 200));

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <PreviewStateObserver />
      </AppShell>,
    );

    const previewRegion = screen.getByRole("region", { name: "Development preview controls" });
    expect(within(previewRegion).getByText("Phase 2 UI Preview")).toBeInTheDocument();
    expect(within(previewRegion).getByText("Controlled Dev Fixture")).toBeInTheDocument();

    const populatedBtn = within(previewRegion).getByRole("button", { name: "Populated" });
    const loadingBtn = within(previewRegion).getByRole("button", { name: "Loading" });
    const emptyBtn = within(previewRegion).getByRole("button", { name: "Empty" });
    const errorBtn = within(previewRegion).getByRole("button", { name: "Error" });

    expect(populatedBtn).toHaveAttribute("aria-pressed", "true");
    expect(loadingBtn).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("preview-state-value")).toHaveTextContent("populated");

    fireEvent.click(loadingBtn);
    expect(loadingBtn).toHaveAttribute("aria-pressed", "true");
    expect(populatedBtn).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("preview-state-value")).toHaveTextContent("loading");

    fireEvent.click(emptyBtn);
    expect(emptyBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("preview-state-value")).toHaveTextContent("empty");

    fireEvent.click(errorBtn);
    expect(errorBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("preview-state-value")).toHaveTextContent("error");

    fireEvent.click(screen.getByRole("button", { name: "Reset Preview State" }));
    expect(populatedBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("preview-state-value")).toHaveTextContent("populated");

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
    });
  });
});
