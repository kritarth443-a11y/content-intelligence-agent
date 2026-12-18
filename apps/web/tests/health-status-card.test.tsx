import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HealthStatusCard } from "@/components/HealthStatusCard";

describe("HealthStatusCard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders healthy dependency states when readiness returns 200", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "Content Intelligence Agent",
          version: "0.1.0",
          environment: "test",
          timestamp: "2026-12-15T00:00:00Z",
          dependencies: {
            database: { status: "up", latency_ms: 1.5, detail: null },
            redis: { status: "up", latency_ms: 0.9, detail: null },
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<HealthStatusCard />);

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
    expect(screen.getByText(/UP \(1\.5 ms\)/i)).toBeInTheDocument();
    expect(screen.getByText(/UP \(0\.9 ms\)/i)).toBeInTheDocument();
  });

  it("renders degraded status when readiness returns 503", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "degraded",
          service: "Content Intelligence Agent",
          version: "0.1.0",
          environment: "test",
          timestamp: "2026-12-15T00:00:00Z",
          dependencies: {
            database: { status: "down", latency_ms: 5.0, detail: "refused" },
            redis: { status: "up", latency_ms: 0.8, detail: null },
          },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<HealthStatusCard />);

    await waitFor(() => {
      expect(screen.getByText("DEGRADED")).toBeInTheDocument();
    });
    expect(screen.getByText(/DOWN \(5 ms\)/i)).toBeInTheDocument();
  });

  it("renders an alert when the backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("Network failure"));

    render(<HealthStatusCard />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Backend unreachable: Network failure/i);
    });
  });
});
