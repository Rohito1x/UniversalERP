import type {
  PlatformMetaResponse,
  ReadinessResponse,
  WorkerHealthResponse,
} from "@/types/api";

async function fetchJson<T>(path: string, allowStatusCodes: number[] = []): Promise<T> {
  const response = await fetch(path, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
  });

  if (!response.ok && !allowStatusCodes.includes(response.status)) {
    throw new Error(`HTTP ${response.status} while loading ${path}`);
  }
  return (await response.json()) as T;
}

export function fetchReadiness(): Promise<ReadinessResponse> {
  // 503 still returns a valid ReadinessResponse JSON body describing degraded checks.
  return fetchJson<ReadinessResponse>("/api/v1/health/ready", [503]);
}

export function fetchWorkerHealth(): Promise<WorkerHealthResponse> {
  return fetchJson<WorkerHealthResponse>("/api/v1/health/worker?timeout=1.5", [503]);
}

export function fetchPlatformMeta(): Promise<PlatformMetaResponse> {
  return fetchJson<PlatformMetaResponse>("/api/v1/meta");
}
