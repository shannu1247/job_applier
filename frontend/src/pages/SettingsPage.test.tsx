import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { GmailStatus } from "@/lib/gmail";
import { createQueryClient } from "@/lib/queryClient";
import { SettingsPage } from "@/pages/SettingsPage";
import { mockApi, renderApp, setCsrfCookie } from "@/test/fakeApi";

const STATUS: GmailStatus = {
  configured: true, connected: false, account_email: null, can_send: false, connected_at: null,
  redirect_uri: "http://localhost:8000/api/v1/integrations/google/callback",
};

function renderSettings(path = "/settings", go = vi.fn()) {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <SettingsPage go={go} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return go;
}

describe("Settings: Gmail", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("connect sends you to Google's consent screen", async () => {
    mockApi({
      "GET /integrations/google/status": STATUS,
      "GET /integrations/google/connect": { url: "https://accounts.google.com/o/oauth2/v2/auth?x=1" },
    });
    const go = renderSettings();
    expect(await screen.findByText("Not connected")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Connect Gmail" }));
    expect(go).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/v2/auth?x=1");
  });

  it("shows the connected account and disconnects after confirming", async () => {
    let status: GmailStatus = { ...STATUS, connected: true, account_email: "ada@gmail.com", can_send: true, connected_at: "2026-12-11T10:00:00Z" };
    const calls = mockApi({
      "GET /integrations/google/status": () => status,
      "POST /integrations/google/disconnect": () => {
        status = STATUS;
        return { revoked_at_google: true };
      },
    });
    const user = userEvent.setup();
    renderSettings("/settings?gmail=connected");
    expect(await screen.findByText("ada@gmail.com")).toBeInTheDocument();
    expect(screen.getByText("Gmail is connected.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Disconnect" }));
    await user.click(screen.getByRole("button", { name: "Yes, disconnect" }));
    expect(await screen.findByText("Not connected")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/integrations/google/disconnect")?.headers["X-CSRF-Token"]).toBe("csrf-1");
  });

  it("explains a failed connect and a missing setup", async () => {
    mockApi({ "GET /integrations/google/status": { ...STATUS, configured: false } });
    renderSettings("/settings?gmail=error&reason=You%20cancelled%20on%20Google's%20screen.");
    expect(await screen.findByRole("alert")).toHaveTextContent("You cancelled on Google's screen.");
    expect(await screen.findByText(/Gmail is not set up yet/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect Gmail" })).not.toBeInTheDocument();
  });

  it("is reachable from the menu", async () => {
    mockApi({ "GET /integrations/google/status": STATUS, "GET /emails": [] });
    renderApp("/settings");
    expect(await screen.findByRole("heading", { name: "Settings" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Connect Gmail" })).toBeInTheDocument();
  });
});
