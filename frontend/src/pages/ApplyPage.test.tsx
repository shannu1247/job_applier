import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { FormField, HelperStatus, Run } from "@/lib/automation";
import type { Job } from "@/lib/jobs";
import { mockApi, renderApp, reply, setCsrfCookie } from "@/test/fakeApi";

const JOB: Job = {
  id: "j1", company_name: "Nimbus Labs", title: "Backend Intern", job_type: "internship", location: "Pune",
  source_platform: null, application_url: "https://boards.greenhouse.io/nimbus/jobs/1", recruiter_name: null,
  recruiter_email: null, created_at: "2026-12-10T10:00:00Z", latest_description: null, analysis: null, match_score: null,
};

const HELPER_UP: HelperStatus = { configured: true, reachable: true, headless: false, detail: null };

function field(over: Partial<FormField>): FormField {
  return {
    id: "f1", type: "text", label: "First name", required: true, options: [], value: "Ada",
    profile_key: "first_name", source: "profile", note: "", filled: true, ai_writable: false, ...over,
  };
}

function run(over: Partial<Run> = {}): Run {
  return {
    id: "r1", application_id: "a1", app_public_id: "APP-000007", job_id: "j1", company: "Nimbus Labs",
    title: "Backend Intern", url: JOB.application_url!, adapter: "greenhouse", status: "awaiting_approval",
    message: "Filled. Check every field, then approve to submit.", error: null, evidence: null, page_title: "Apply",
    fields: [
      field({}),
      field({ id: "f2", label: "Why Nimbus?", value: "", source: "needs_you", filled: false, note: "Write this yourself." }),
    ],
    has_screenshot: true, screenshot_count: 1, submitted: false, submit_pressed_at: null,
    created_at: "2026-12-12T10:00:00Z", updated_at: "2026-12-12T10:00:00Z", ...over,
  };
}

const BASE = {
  "GET /automation/helper": HELPER_UP,
  "GET /jobs": { items: [JOB], total: 1, limit: 50, offset: 0 },
  "GET /resumes": [],
  "GET /automation/runs": [],
};

async function startRun(user = userEvent.setup()) {
  renderApp("/apply");
  await screen.findByRole("option", { name: "Backend Intern at Nimbus Labs" });
  await user.selectOptions(screen.getByLabelText("Job"), "j1");
  await user.click(screen.getByRole("button", { name: "Open and fill" }));
  return within(await screen.findByRole("region", { name: "Form review" }));
}

describe("Job Application Automation page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("explains how to start the helper when it is not running", async () => {
    mockApi({
      ...BASE,
      "GET /automation/helper": { configured: true, reachable: false, headless: null, detail: "Start the browser helper: run python -m browser_worker" },
    });
    renderApp("/apply");
    expect(await screen.findByText("The browser helper is not running.")).toBeInTheDocument();
    expect(screen.getByText(/python -m browser_worker/)).toBeInTheDocument();
  });

  it("writes an open question with AI as a suggestion you save yourself", async () => {
    const notes = field({ id: "f3", type: "textarea", label: "Message / additional notes", value: "", required: false,
      source: "needs_you", filled: false, note: "Question for you.", ai_writable: true });
    let current = run({ fields: [field({}), notes] });
    const calls = mockApi({
      ...BASE,
      "POST /automation/runs": () => reply(201, current),
      "GET /automation/runs/r1": () => current,
      "POST /automation/runs/r1/answer": {
        field_id: "f3", answer: "I am a B.Tech student.", note: "Written by AI from your profile, resume and the job post. Read it.",
        checks: [{ key: "facts", ok: true, message: "ok" }],
      },
      "PATCH /automation/runs/r1/fields": (req) => {
        const values = (req.body as { values: Record<string, string> }).values;
        current = run({ fields: [field({}), { ...notes, value: values.f3, source: "you", filled: true }] });
        return current;
      },
    });
    const user = userEvent.setup();
    const review = await startRun(user);
    expect(review.getAllByRole("button", { name: /with AI/ })).toHaveLength(1); // not for "First name"

    await user.click(review.getByRole("button", { name: "Write Message / additional notes with AI" }));
    expect(await review.findByDisplayValue("I am a B.Tech student.")).toBeInTheDocument();
    expect(review.getByText(/Written by AI/)).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/answer"))?.body).toEqual({ field_id: "f3" });
    expect(calls.some((c) => c.method === "PATCH")).toBe(false); // only a suggestion so far

    await user.click(review.getByRole("button", { name: "Save my changes to the page" }));
    expect(await screen.findByText("Typed by you")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ values: { f3: "I am a B.Tech student." } });
  });

  it("fills, lets you fix fields, and submits only after you approve", async () => {
    let current = run();
    const calls = mockApi({
      ...BASE,
      "POST /automation/runs": () => reply(201, current),
      "GET /automation/runs/r1": () => current,
      "PATCH /automation/runs/r1/fields": (req) => {
        const values = (req.body as { values: Record<string, string> }).values;
        current = run({ fields: [field({}), field({ id: "f2", label: "Why Nimbus?", value: values.f2, source: "you" })] });
        return current;
      },
      "POST /automation/runs/r1/approve-submit": () => {
        current = run({ status: "submitted", submitted: true, message: "The site confirmed your application.", evidence: "Thank you for applying" });
        return current;
      },
    });
    const user = userEvent.setup();
    const review = await startRun(user);

    expect(calls.find((c) => c.method === "POST" && c.path === "/automation/runs")?.body).toEqual({ job_id: "j1" });
    expect(review.getByText("Needs you")).toBeInTheDocument();
    expect(review.getByText(/Still needed: Why Nimbus\?/)).toBeInTheDocument();

    const approve = review.getByRole("button", { name: "Approve and submit" });
    await user.click(review.getByLabelText(/I checked every field/));
    expect(approve).toBeDisabled(); // a required field is still empty

    await user.type(review.getByLabelText("Why Nimbus?"), "Your API work");
    await user.click(review.getByRole("button", { name: "Save my changes to the page" }));
    expect(await screen.findByText("Typed by you")).toBeInTheDocument();
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toEqual({ values: { f2: "Your API work" } });

    expect(calls.some((c) => c.path.endsWith("/approve-submit"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Approve and submit" }));
    expect(await screen.findByText("The site confirmed your application.")).toBeInTheDocument();
    expect(screen.getByText(/Thank you for applying/)).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith("/approve-submit"))).toHaveLength(1);
  });

  it("asks you what happened when the result is unclear", async () => {
    let current = run({ status: "unconfirmed", fields: [field({})], message: "Submitted, but the site showed no clear confirmation." });
    const calls = mockApi({
      ...BASE,
      "POST /automation/runs": () => reply(201, current),
      "GET /automation/runs/r1": () => current,
      "POST /automation/runs/r1/confirm-submitted": () => {
        current = { ...current, status: "submitted", submitted: true, message: "You confirmed the application was submitted." };
        return current;
      },
    });
    const user = userEvent.setup();
    renderApp("/apply");
    await screen.findByRole("option", { name: "Backend Intern at Nimbus Labs" });
  await user.selectOptions(screen.getByLabelText("Job"), "j1");
    await user.click(screen.getByRole("button", { name: "Open and fill" }));
    await user.click(await screen.findByRole("button", { name: /Yes, it was submitted/ }));
    expect(await screen.findByText("You confirmed the application was submitted.")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/automation/runs/r1/confirm-submitted")).toBe(true);
  });

  it("shows the helper's errors in plain words", async () => {
    mockApi({
      ...BASE,
      "POST /automation/runs": reply(503, { detail: "The browser helper is not running." }),
    });
    const user = userEvent.setup();
    renderApp("/apply");
    await screen.findByRole("option", { name: "Backend Intern at Nimbus Labs" });
  await user.selectOptions(screen.getByLabelText("Job"), "j1");
    await user.click(screen.getByRole("button", { name: "Open and fill" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The browser helper is not running.");
  });

  it("lists recent runs", async () => {
    mockApi({ ...BASE, "GET /automation/runs": [run({ status: "manual", fields: [] })] });
    renderApp("/apply");
    const list = await screen.findByRole("list", { name: "Recent applications" });
    expect(list).toHaveTextContent("Backend Intern at Nimbus Labs");
    expect(list).toHaveTextContent("Apply yourself");
  });
});
