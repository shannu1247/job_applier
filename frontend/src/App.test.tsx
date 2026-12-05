import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import { NAV_ITEMS } from "./lib/navigation";

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function mockFetch(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("app shell", () => {
  it("lists all 11 spec pages plus analytics in the sidebar", () => {
    mockFetch(200, { status: "ok", checks: {} });
    renderAt("/");
    const nav = screen.getAllByRole("navigation", { name: "Main" })[0];
    for (const item of NAV_ITEMS) {
      expect(within(nav).getByRole("link", { name: item.label })).toBeInTheDocument();
    }
    expect(NAV_ITEMS).toHaveLength(12);
  });

  it("navigates to a page from the sidebar", async () => {
    mockFetch(200, { status: "ok", checks: {} });
    renderAt("/");
    const nav = screen.getAllByRole("navigation", { name: "Main" })[0];
    await userEvent.click(within(nav).getByRole("link", { name: "Excel Job Tracker" }));
    expect(screen.getByRole("heading", { name: "Excel Job Tracker" })).toBeInTheDocument();
    expect(screen.getByText(/Phase 10/)).toBeInTheDocument();
  });

  it("shows a not-found page for unknown routes", () => {
    mockFetch(200, { status: "ok", checks: {} });
    renderAt("/nope");
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });
});

describe("system status", () => {
  it("shows each backend check when healthy", async () => {
    mockFetch(200, { status: "ok", checks: { database: "ok", redis: "ok" } });
    renderAt("/");
    expect(await screen.findByText("Database: ok")).toBeInTheDocument();
    expect(screen.getByText("Task queue: ok")).toBeInTheDocument();
  });

  it("shows which check failed on 503", async () => {
    mockFetch(503, { status: "error", checks: { database: "error", redis: "ok" } });
    renderAt("/");
    expect(await screen.findByText("Database: error")).toBeInTheDocument();
  });

  it("says the API is unreachable when fetch fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    renderAt("/");
    expect(await screen.findByText("API unreachable")).toBeInTheDocument();
  });
});
