import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { App } from "@/App";
import { createQueryClient } from "@/lib/queryClient";

export type Req = {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
};

/** A handler returns a Response, or any value to send as 200 JSON. */
export type Handler = ((req: Req) => unknown) | object;

export function reply(status: number, body?: unknown): Response {
  if (status === 204) return new Response(null, { status });
  return new Response(JSON.stringify(body ?? null), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export const TEST_USER = { id: "u1", email: "me@example.com" };

/**
 * Replace fetch with a router over "METHOD /path" keys (path without /api/v1).
 * Returns the list of calls so tests can check what the UI sent.
 */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Req[] = [];
  const all: Record<string, Handler> = {
    "GET /auth/me": TEST_USER,
    "GET /health/ready": { status: "ok", checks: { database: "ok", redis: "ok" } },
    ...routes,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const req: Req = {
        method: init.method ?? "GET",
        path: url.replace(/^\/api\/v1/, ""),
        body: typeof init.body === "string" ? JSON.parse(init.body) : init.body,
        headers: (init.headers as Record<string, string>) ?? {},
      };
      calls.push(req);
      const handler = all[`${req.method} ${req.path}`];
      if (handler === undefined) return reply(404, { detail: "Not Found" });
      const out = typeof handler === "function" ? handler(req) : handler;
      return out instanceof Response ? out : reply(200, out);
    }),
  );
  return calls;
}

export function renderApp(path: string | { pathname: string; state?: unknown } = "/") {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export function setCsrfCookie(value: string | null) {
  document.cookie =
    value === null ? "ja_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/" : `ja_csrf=${value}; path=/`;
}
