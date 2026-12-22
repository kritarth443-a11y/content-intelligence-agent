import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AppShell } from "@/components/shell";
import { AuthProvider, LoginForm, RegisterForm } from "@/components/auth";
import {
  getApiCsrfToken,
  getApiWorkspaceId,
  sanitizeNextRedirect,
  setApiCsrfToken,
  setApiWorkspaceId,
  type ApiAuthMe,
} from "@/lib/api-client";

const { mockReplace, mockRefresh, getPathname, setPathname, getSearch } = vi.hoisted(() => {
  let pathname = "/dashboard";
  const search = new URLSearchParams();
  return {
    mockReplace: vi.fn(),
    mockRefresh: vi.fn(),
    getPathname: () => pathname,
    setPathname: (next: string) => {
      pathname = next;
    },
    getSearch: () => search,
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => getPathname(),
  useSearchParams: () => getSearch(),
  useRouter: () => ({
    push: vi.fn(),
    replace: mockReplace,
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: mockRefresh,
  }),
}));

const MOCK_AUTH: ApiAuthMe = {
  user: {
    id: "user-1",
    email: "alex@studio.example",
    full_name: "Alex Rivera",
    avatar_url: null,
    timezone: "UTC",
    is_active: true,
    is_email_verified: false,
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
  permissions: ["projects:read", "projects:write", "workspace:write", "members:write"],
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
    {
      id: "ws-2",
      name: "Client Editing Team",
      slug: "client-editing-team",
      role: "editor",
      plan_code: "pro",
      is_personal: false,
      owner_user_id: "user-2",
      created_at: "2026-12-16T00:00:00Z",
    },
  ],
  csrf_token: "csrf-live-token",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockReplace.mockClear();
  mockRefresh.mockClear();
  setPathname("/dashboard");
  setApiCsrfToken(null);
  setApiWorkspaceId(null);
});

describe("Phase 10 Authentication, CSRF, Redirect Safety, and Workspace Switching", () => {
  it("sanitizes next redirects to reject protocol-relative and external URLs", () => {
    expect(sanitizeNextRedirect("/projects/123?tab=clips")).toBe("/projects/123?tab=clips");
    expect(sanitizeNextRedirect("//evil.example/phish")).toBe("/dashboard");
    expect(sanitizeNextRedirect("https://evil.example/phish")).toBe("/dashboard");
    expect(sanitizeNextRedirect("/\\evil.example")).toBe("/dashboard");
    expect(sanitizeNextRedirect(null)).toBe("/dashboard");
  });

  it("redirects unauthenticated visitors on protected routes to /login?next=...", async () => {
    setPathname("/projects");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            error: { code: "authentication_required", message: "Sign in required." },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          status: "ok",
          service: "api",
          version: "0.1.0",
          environment: "test",
          timestamp: "",
          dependencies: {},
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    });

    render(
      <AppShell>
        <div>Secret Project Data</div>
      </AppShell>,
    );

    await waitFor(() => {
      expect(screen.getByText("Sign in required")).toBeInTheDocument();
    });
    expect(screen.queryByText("Secret Project Data")).not.toBeInTheDocument();
    expect(mockReplace).toHaveBeenCalledWith("/login?next=%2Fprojects");
  });

  it("submits login with credentials include, stores in-memory CSRF/workspace without localStorage, and switches workspace", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/login")) {
        expect(init?.credentials).toBe("include");
        return new Response(JSON.stringify(MOCK_AUTH), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/workspaces/ws-2/switch")) {
        return new Response(
          JSON.stringify({
            ...MOCK_AUTH,
            active_workspace: MOCK_AUTH.workspaces[1],
            role: "editor",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          status: "ok",
          service: "api",
          version: "0.1.0",
          environment: "test",
          timestamp: "",
          dependencies: {},
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    });
    const localStorage = {
      length: 0,
      getItem: vi.fn(),
      setItem: vi.fn(),
      removeItem: vi.fn(),
      clear: vi.fn(),
    };
    Object.defineProperty(window, "localStorage", { configurable: true, value: localStorage });

    render(
      <AuthProvider skipInitialFetch>
        <LoginForm />
      </AuthProvider>,
    );

    fireEvent.change(screen.getByLabelText(/^Email address/), {
      target: { value: "alex@studio.example" },
    });
    fireEvent.change(screen.getByLabelText(/^Password/), {
      target: { value: "StrongPassword!123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/dashboard");
    });

    expect(getApiCsrfToken()).toBe("csrf-live-token");
    expect(getApiWorkspaceId()).toBe("ws-1");
    expect(localStorage.setItem).not.toHaveBeenCalled();
    expect(fetchSpy).toHaveBeenCalled();

    cleanup();

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <div>Workspace Home</div>
      </AppShell>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Workspace Switcher" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Client Editing Team/i }));

    await waitFor(() => {
      expect(getApiWorkspaceId()).toBe("ws-2");
    });
  });

  it("validates minimum password length on RegisterForm", async () => {
    render(
      <AuthProvider skipInitialFetch>
        <RegisterForm />
      </AuthProvider>,
    );

    fireEvent.change(screen.getByLabelText(/^Full name/), { target: { value: "Alex Rivera" } });
    fireEvent.change(screen.getByLabelText(/^Email address/), {
      target: { value: "alex@studio.example" },
    });
    fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "short" } });
    fireEvent.click(screen.getByRole("button", { name: "Create Account" }));

    expect(screen.getByText(/Password must be at least 10 characters/i)).toBeInTheDocument();
  });
});
