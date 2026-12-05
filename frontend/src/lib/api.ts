/**
 * Thin fetch wrapper for the backend. All calls go to /api/v1 on the same
 * origin (Vite proxies it in development), and send cookies for auth.
 * No secrets ever live in frontend code.
 */
export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: unknown,
  ) {
    super(`API error ${status}`);
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: { Accept: "application/json" },
    ...init,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export type Readiness = {
  status: "ok" | "error";
  checks: Record<string, "ok" | "error">;
};
