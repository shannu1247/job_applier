import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NAV_ITEMS } from "./lib/navigation";
import { mockApi, renderApp, reply } from "./test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

describe("app shell", () => {
  it("lists all 11 spec pages plus analytics in the sidebar", async () => {
    mockApi({});
    renderApp("/");
    const nav = (await screen.findAllByRole("navigation", { name: "Main" }))[0];
    for (const item of NAV_ITEMS) {
      expect(within(nav).getByRole("link", { name: item.label })).toBeInTheDocument();
    }
    expect(NAV_ITEMS).toHaveLength(12);
  });

  it("navigates to a page from the sidebar", async () => {
    mockApi({});
    renderApp("/");
    const nav = (await screen.findAllByRole("navigation", { name: "Main" }))[0];
    await userEvent.click(within(nav).getByRole("link", { name: "Excel Job Tracker" }));
    expect(screen.getByRole("heading", { name: "Excel Job Tracker" })).toBeInTheDocument();
    expect(screen.getByText(/Phase 10/)).toBeInTheDocument();
  });

  it("shows a not-found page for unknown routes", async () => {
    mockApi({});
    renderApp("/nope");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it("shows the logged-in email in the sidebar", async () => {
    mockApi({});
    renderApp("/");
    expect((await screen.findAllByText("me@example.com"))[0]).toBeInTheDocument();
  });
});

describe("system status", () => {
  it("shows each backend check when healthy", async () => {
    mockApi({});
    renderApp("/");
    expect(await screen.findByText("Database: ok")).toBeInTheDocument();
    expect(screen.getByText("Task queue: ok")).toBeInTheDocument();
  });

  it("shows which check failed on 503", async () => {
    mockApi({
      "GET /health/ready": () => reply(503, { status: "error", checks: { database: "error", redis: "ok" } }),
    });
    renderApp("/");
    expect(await screen.findByText("Database: error")).toBeInTheDocument();
  });

  it("says the API is unreachable when the health call fails", async () => {
    mockApi({
      "GET /health/ready": () => {
        throw new TypeError("network");
      },
    });
    renderApp("/");
    expect(await screen.findByText("API unreachable")).toBeInTheDocument();
  });
});
