import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { EmailDraft } from "@/lib/emails";
import { mockApi, renderApp, setCsrfCookie } from "@/test/fakeApi";

function email(id: string, over: Partial<EmailDraft>): EmailDraft {
  return {
    id, job_id: "j1", company_name: "Nimbus Labs", job_title: "Backend Intern", kind: "cold",
    style: "natural", status: "draft", to_email: "hr@nimbus.example", subject: `Subject ${id}`,
    message: "Hi team,\n\nBody.\n\nThanks,", signature: "Ada Lovelace", word_count: 70, checks: [],
    facts: [], resume: { id: "r1", label: "Backend", filename: "Ada.pdf" }, rounds: 1, model: null,
    edited: false, created_at: "2026-12-10T10:00:00Z", updated_at: "2026-12-10T10:00:00Z", ...over,
  };
}

describe("Email History", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("lists emails with their status and filters them", async () => {
    mockApi({
      "GET /emails": [
        email("a", { status: "sent", sent_at: "2026-12-11T10:00:00Z", sent_from: "ada@gmail.com" }),
        email("b", { status: "failed", error: "Gmail refused the email (400)" }),
        email("c", { status: "draft" }),
      ],
    });
    const user = userEvent.setup();
    renderApp("/emails");
    const list = within(await screen.findByRole("list", { name: "Emails" }));
    expect(list.getAllByRole("listitem")).toHaveLength(3);
    expect(list.getByRole("button", { name: /Subject a/ })).toHaveTextContent("Sent");
    expect(list.getByRole("button", { name: /Subject b/ })).toHaveTextContent("Not sent");

    await user.click(screen.getByRole("tab", { name: "Sent" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: /Subject a/ }));
    expect(screen.getByText(/Sent from ada@gmail\.com/)).toHaveTextContent("attachment: Ada.pdf");

    await user.click(screen.getByRole("tab", { name: "Needs attention (1)" }));
    await user.click(screen.getByRole("button", { name: /Subject b/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("Gmail refused the email (400)");
    expect(screen.getByRole("link", { name: "Open in the Cold Email Generator" })).toHaveAttribute("href", "/cold-email?job=j1");
  });

  it("resolves an unclear send", async () => {
    let list = [email("a", { status: "needs_check", error: "No answer from Gmail." })];
    const calls = mockApi({
      "GET /emails": () => list,
      "POST /emails/a/resolve": () => {
        list = [email("a", { status: "failed", error: "Not in your Sent folder (you checked)." })];
        return list[0];
      },
    });
    const user = userEvent.setup();
    renderApp("/emails");
    await user.click(await screen.findByRole("button", { name: "No, it is not there" }));
    expect(calls.find((c) => c.path === "/emails/a/resolve")?.body).toEqual({ was_sent: false });
    expect(await screen.findByText("Not sent")).toBeInTheDocument();
  });
});
