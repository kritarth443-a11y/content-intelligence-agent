import { getApiBaseUrl } from "@/lib/config";

export type DependencyState = "up" | "down";
export type OverallHealthState = "ok" | "degraded";

export interface DependencyCheck {
  status: DependencyState;
  latency_ms: number | null;
  detail: string | null;
}

export interface ReadinessReport {
  status: OverallHealthState;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  dependencies: Record<string, DependencyCheck>;
}

export class ApiClientError extends Error {
  readonly statusCode: number | null;

  constructor(message: string, statusCode: number | null = null) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
  }
}

export async function fetchReadinessReport(signal?: AbortSignal): Promise<ReadinessReport> {
  const url = `${getApiBaseUrl()}/api/v1/health/ready`;
  const response = await fetch(url, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  if (response.status !== 200 && response.status !== 503) {
    throw new ApiClientError(`Unexpected health status (${response.status}).`, response.status);
  }

  const data = (await response.json()) as ReadinessReport;
  return data;
}
