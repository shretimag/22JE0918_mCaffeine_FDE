export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "reachable" | "unreachable";
}

export async function checkBackendHealth(): Promise<{
  ok: boolean;
  httpStatus: number;
  data: HealthResponse | null;
  error?: string;
}> {
  try {
    const res = await fetch(`${API_BASE_URL}/health`, {
      method: "GET",
      credentials: "include",
      cache: "no-store",
    });
    const data = (await res.json()) as HealthResponse;
    return {
      ok: res.ok && data.status === "ok",
      httpStatus: res.status,
      data,
    };
  } catch (err) {
    return {
      ok: false,
      httpStatus: 0,
      data: null,
      error: err instanceof Error ? err.message : "Network error reaching API",
    };
  }
}
