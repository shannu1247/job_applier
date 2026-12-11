/**
 * Thin fetch wrapper for the backend. All calls go to /api/v1 on the same
 * origin (Vite proxies it in development), and send cookies for auth.
 * No secrets ever live in frontend code.
 *
 * CSRF: the backend sets a readable `ja_csrf` cookie at login. Every call that
 * changes data echoes it in the `X-CSRF-Token` header (double-submit check).
 */
export const API_BASE = "/api/v1";
const CSRF_COOKIE = "ja_csrf";
const CSRF_HEADER = "X-CSRF-Token";

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: unknown,
  ) {
    super(`API error ${status}`);
  }
}

// Fallback for when the cookie cannot be read (set from the login response).
let csrfFromLogin: string | null = null;

export function setCsrfToken(token: string | null) {
  csrfFromLogin = token;
}

function readCookie(name: string): string | null {
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : null;
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export async function apiRequest<T>(
  method: Method,
  path: string,
  body?: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...extraHeaders };
  const isForm = body instanceof FormData;
  // FormData sets its own multipart Content-Type (with the boundary).
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const csrf = readCookie(CSRF_COOKIE) ?? csrfFromLogin;
    if (csrf) headers[CSRF_HEADER] = csrf;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

export const apiGet = <T>(path: string) => apiRequest<T>("GET", path);
export const apiPost = <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
  apiRequest<T>("POST", path, body, headers);
export const apiPut = <T>(path: string, body?: unknown) => apiRequest<T>("PUT", path, body);
export const apiDelete = (path: string) => apiRequest<void>("DELETE", path);
export const apiPatch = <T>(path: string, body?: unknown) => apiRequest<T>("PATCH", path, body);

type ValidationIssue = { loc?: (string | number)[]; msg?: string };

/** Turn any error into one short sentence a person can act on. */
export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    const detail = (e.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI validation errors: [{loc: ["body", "field"], msg: "..."}]
      return (detail as ValidationIssue[])
        .map((d) => {
          const field = d.loc?.filter((p) => p !== "body").join(".");
          const msg = (d.msg ?? "is invalid").replace(/^Value error, /, "");
          return field ? `${field.replaceAll("_", " ")}: ${msg}` : msg;
        })
        .join("; ");
    }
    if (e.status === 401) return "Your session has ended. Please log in again.";
    if (e.status === 403) return "This action was blocked. Reload the page and try again.";
    return `Something went wrong (error ${e.status}).`;
  }
  if (e instanceof TypeError) return "Cannot reach the server. Is the backend running?";
  return "Something went wrong.";
}

export type Readiness = {
  status: "ok" | "error";
  checks: Record<string, "ok" | "error">;
};
