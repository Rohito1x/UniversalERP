export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: Array<{ field?: string; message: string; type?: string }>;
    request_id: string | null;
  };
}

export interface ComponentHealth {
  healthy: boolean;
  latency_ms: number;
  detail: string | null;
  error: string | null;
}

export interface ReadinessResponse {
  status: "ok" | "degraded";
  timestamp: string;
  checks: {
    database: ComponentHealth;
    redis: ComponentHealth;
  };
}

export interface WorkerHealthResponse {
  status: "ok" | "unavailable";
  workers_responding: number;
  latency_ms: number;
  timestamp: string;
  error: string | null;
}

export interface PlatformMetaResponse {
  name: string;
  version: string;
  api_version: string;
  environment: string;
  phase: number;
  default_country_code: string;
  default_currency_code: string;
  default_timezone: string;
  planned_domains: string[];
}
