import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { EmailDraft } from "@/lib/emails";
import type { Candidate, Followup } from "@/lib/followups";
import { mockApi, renderApp, reply, setCsrfCookie } from "@/test/fakeApi";

const CAND: Candidate = {
  application_id: "a1", app_public_id: "APP-000002", company: "Nimbus Labs", title: "Backend Intern",
  to_email: "hr@nimbus.example", original_email_id: "e1", last_sent_at: "2026-12-03T10:00:00Z",
  days_since: 9, followups_sent: 0,
};

const PLANNED: Followup = {
  id: "f1", application_id: "a1", app_public_id: "APP-000002", company: "Nimbus Labs", title: "Backend Intern",
  to_email: "hr@nimbus.example", original_email_id: "e1", interval_days: 7, due_at: "2026-12-10T10:00:00Z",
  due: true, status: "scheduled", followup_email_id: null, email_status: null, created_at: "2026-12-12T10:00:00Z",
};

const MESSAGE =
  "Hi Nimbus Labs team,\n\nI am following up on my email of 3 December about the Backend Intern role at Nimbus Labs.\n\nThank you for your time.\n\nRegards,";

const DRAFT: EmailDraft = {
  id: "e2", job_id: "j1", company_name: "Nimbus Labs", job_title: "Backend Intern", kind: "followup", style: null,
  status: "draft", to_email: "hr@nimbus.example", subject: "Re: Backend intern", message: MESSAGE,
  signature: "Ada Lovelace", word_count: 30, checks: [{ key: "length", ok: true, message: "30 words" }], facts: [],
  resume: null, rounds: 0, model: "template", edited: false, created_at: "2026-12-12T10:00:00Z",
  updated_at: "2026-12-12T10:00:00Z",
};

describe("Follow-up Emails page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("plans a follow-up, writes the draft and opens it for review", async () => {
    let planned: Followup[] = [];
    let emails: EmailDraft[] = [];
    const calls = mockApi({
      "GET /followups/candidates?min_days=7": () => (planned.length ? [] : [CAND]),
      "GET /followups": () => planned,
      "GET /emails": () => emails,
      "POST /followups": () => {
        planned = [PLANNED];
        return reply(201, PLANNED);
      },
      "POST /followups/f1/draft": () => {
        emails = [DRAFT];
        planned = [{ ...PLANNED, status: "drafted", followup_email_id: "e2", email_status: "draft" }];
        return DRAFT;
      },
    });
    const user = userEvent.setup();
    renderApp("/follow-ups");

    const list = await screen.findByRole("list", { name: "Candidates" });
    expect(list).toHaveTextContent("Backend Intern at Nimbus Labs");
    expect(list).toHaveTextContent("last email 9 days ago");
    await user.click(within(list).getByRole("button", { name: /Plan follow-up/ }));
    expect(calls.find((c) => c.method === "POST" && c.path === "/followups")?.body).toEqual({
      application_id: "a1",
      interval_days: 7,
    });

    const planned_ = await screen.findByRole("list", { name: "Follow-ups" });
    expect(planned_).toHaveTextContent("Due now");
    await user.click(within(planned_).getByRole("button", { name: /Write follow-up/ }));

    expect(await screen.findByDisplayValue("Re: Backend intern")).toBeInTheDocument();
    expect(screen.getByText("From the follow-up template")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Write again/ })).not.toBeInTheDocument();
    expect(screen.getByText("Nothing waiting for a follow-up.")).toBeInTheDocument();
  });

  it("cancels a planned follow-up", async () => {
    let planned: Followup[] = [PLANNED];
    const calls = mockApi({
      "GET /followups/candidates?min_days=7": [],
      "GET /followups": () => planned,
      "GET /emails": [],
      "POST /followups/f1/cancel": () => {
        planned = [{ ...PLANNED, status: "cancelled", due: false }];
        return planned[0];
      },
    });
    const user = userEvent.setup();
    renderApp("/follow-ups");
    await user.click(await screen.findByRole("button", { name: "Cancel follow-up for Nimbus Labs" }));
    expect(await screen.findByText("Cancelled")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/followups/f1/cancel")).toBe(true);
  });

  it("shows server errors in plain words", async () => {
    mockApi({
      "GET /followups/candidates?min_days=7": [CAND],
      "GET /followups": [],
      "GET /emails": [],
      "POST /followups": reply(409, { detail: "A follow-up is already planned for this application." }),
    });
    const user = userEvent.setup();
    renderApp("/follow-ups");
    await user.click(await screen.findByRole("button", { name: /Plan follow-up/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already planned");
  });
});
