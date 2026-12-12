import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Application } from "@/lib/applications";
import { mockApi, renderApp, setCsrfCookie } from "@/test/fakeApi";

function app(over: Partial<Application> = {}): Application {
  return {
    id: "a1", public_id: "APP-000002", method: "cold_email", pipeline_status: "email_sent", attempt_status: "none",
    attempt_error: null, display_status: "email_sent", email_sent: true, email_sent_at: "2026-12-03T10:00:00Z",
    submitted: false, submitted_at: null, submission_confirmation: null, date_applied: "2026-12-03",
    resume_filename: "Ada.pdf", match_score: 78, created_at: "2026-12-03T09:00:00Z", updated_at: "2026-12-03T10:00:00Z",
    job: { id: "j1", company_name: "Nimbus Labs", title: "Backend Intern", location: "Pune", application_url: null, recruiter_email: "hr@nimbus.example" },
    outcome: { outcome: "pending", recruiter_response: null, interview_date: null, assessment_details: null, notes: null, followup_info: null, updated_by_user_at: null },
    ...over,
  };
}

const page = (items: Application[]) => ({ items, total: items.length, limit: 200, offset: 0 });

describe("Application Tracker page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("lists applications and filters by status", async () => {
    const calls = mockApi({
      "GET /applications?limit=200": page([app(), app({ id: "a2", public_id: "APP-000003", method: "website", display_status: "application_submitted", attempt_status: "needs_check", job: { ...app().job, company_name: "Acme" } })]),
      "GET /applications?limit=200&status=email_sent": page([app()]),
    });
    const user = userEvent.setup();
    renderApp("/applications");
    const table = await screen.findByRole("table", { name: "Applications" });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table).toHaveTextContent("Check needed");
    await user.selectOptions(screen.getByLabelText("Status"), "email_sent");
    await screen.findByText("1 application");
    expect(calls.some((c) => c.path === "/applications?limit=200&status=email_sent")).toBe(true);
  });

  it("saves only the outcome fields you changed", async () => {
    let current = app();
    const calls = mockApi({
      "GET /applications?limit=200": () => page([current]),
      "GET /applications/a1/events": [{ id: "ev1", type: "email_sent", actor: "agent", payload: {}, created_at: "2026-12-03T10:00:00Z" }],
      "PATCH /applications/a1/outcome": (req) => {
        current = app({ display_status: "recruiter_replied", outcome: { ...app().outcome, ...(req.body as object) }, updated_at: "2026-12-12T10:00:00Z" });
        return current;
      },
    });
    const user = userEvent.setup();
    renderApp("/applications");
    await user.click(await screen.findByRole("button", { name: "APP-000002" }));
    const form = screen.getByRole("form", { name: "Outcome" });
    await user.selectOptions(within(form).getByLabelText("Outcome"), "recruiter_replied");
    await user.type(within(form).getByLabelText("Notes"), "Call on Monday");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ outcome: "recruiter_replied", notes: "Call on Monday" });
    const table = screen.getByRole("table", { name: "Applications" });
    expect(await within(table).findByText("Recruiter replied")).toBeInTheDocument();
  });
});
