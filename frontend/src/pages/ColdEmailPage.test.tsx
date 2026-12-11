import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { EmailDraft } from "@/lib/emails";
import type { Job } from "@/lib/jobs";
import type { Resume } from "@/lib/resumes";
import { mockApi, renderApp, reply, type Req, setCsrfCookie } from "@/test/fakeApi";

const JOB: Job = {
  id: "j1", company_name: "Nimbus Labs", title: "Backend Intern", job_type: "internship",
  location: "Pune", source_platform: null, application_url: null, recruiter_name: "Priya",
  recruiter_email: "careers@nimbus.example", created_at: "2026-12-06T10:00:00Z",
  latest_description: null, analysis: null, match_score: 82,
};

const RESUME: Resume = {
  id: "r1", label: "Backend", original_filename: "Ada.pdf", size_bytes: 1000, is_default: true,
  parse_status: "parsed", parse_error: null, created_at: "2026-12-05T10:00:00Z",
};

const MESSAGE =
  "Hi Priya,\n\n" + Array.from({ length: 70 }, (_, i) => `word${i}`).join(" ") + "\n\nThanks,";

function draft(over: Partial<EmailDraft> = {}): EmailDraft {
  return {
    id: "e1", job_id: "j1", company_name: "Nimbus Labs", job_title: "Backend Intern", kind: "cold",
    style: "direct", status: "draft", to_email: "careers@nimbus.example",
    subject: "Backend intern: FastAPI and PostgreSQL", message: MESSAGE, signature: "Ada Lovelace",
    word_count: 73,
    checks: [
      { key: "length", ok: true, message: "73 words (must be 60–120; greeting + message + sign-off, signature not counted)" },
      { key: "facts", ok: true, message: "Every name, skill and number comes from your profile or the post" },
    ],
    facts: ["Name: Ada Lovelace", 'Project "Billing API": built with FastAPI, PostgreSQL.'],
    resume: { id: "r1", label: "Backend", filename: "Ada.pdf" }, rounds: 1,
    model: "openai/gpt-oss-120b", edited: false, created_at: "2026-12-06T10:00:00Z",
    updated_at: "2026-12-06T10:00:00Z", ...over,
  };
}

function fakeEmailApi(overrides: Record<string, (r: Req) => unknown> = {}) {
  let list: EmailDraft[] = [];
  const calls = mockApi({
    "GET /jobs": { items: [JOB], total: 1, limit: 50, offset: 0 },
    "GET /resumes": [RESUME],
    "GET /emails?job_id=j1": () => list,
    "GET /emails": () => list,
    "POST /emails/drafts": () => {
      list = [draft()];
      return reply(201, list[0]);
    },
    "PATCH /emails/drafts/e1": (r) => {
      const changes = r.body as Partial<EmailDraft>;
      list = [draft({
        ...changes, edited: true, updated_at: "2026-12-06T11:00:00Z", word_count: 7,
        checks: [{ key: "length", ok: false, message: "7 words (must be 60–120; greeting + message + sign-off, signature not counted)" }],
      })];
      return list[0];
    },
    "POST /emails/drafts/e1/regenerate": (r) => {
      list = [draft({ style: (r.body as { style: "technical" }).style, subject: "New subject", updated_at: "2026-12-06T12:00:00Z" })];
      return list[0];
    },
    "DELETE /emails/drafts/e1": () => {
      list = [];
      return reply(204);
    },
    ...overrides,
  });
  return calls;
}

async function writeDraft(user = userEvent.setup()) {
  renderApp("/cold-email?job=j1");
  await user.click(await screen.findByText("Direct"));
  const button = screen.getByRole("button", { name: "Write draft" });
  await screen.findByRole("option", { name: "Default: Backend" });
  await user.click(button);
  return within(await screen.findByRole("region", { name: "Draft editor" }));
}

describe("Cold Email page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("writes a draft for the chosen job with the recruiter's email prefilled", async () => {
    const calls = fakeEmailApi();
    const editor = await writeDraft();
    const sent = calls.find((c) => c.method === "POST" && c.path === "/emails/drafts")!;
    expect(sent.body).toEqual({ job_id: "j1", to_email: "careers@nimbus.example", style: "direct" });
    expect(sent.headers["X-CSRF-Token"]).toBe("csrf-1");

    expect(editor.getByLabelText("Subject")).toHaveValue("Backend intern: FastAPI and PostgreSQL");
    expect(editor.getByText(/73 words \(must be 60–120/)).toBeInTheDocument();
    expect(editor.getByText("Attachment: Ada.pdf (Backend)")).toBeInTheDocument();
    expect(editor.getByText('Project "Billing API": built with FastAPI, PostgreSQL.')).toBeInTheDocument();
    expect(editor.getByText(/Nothing is sent until you approve it/)).toBeInTheDocument();
    // The list shows it too.
    expect(await screen.findByRole("button", { name: /Backend intern: FastAPI and PostgreSQL/ })).toHaveTextContent("checks ok");
  });

  it("counts words live and saves only what changed; the server's checks come back", async () => {
    const calls = fakeEmailApi();
    const user = userEvent.setup();
    const editor = await writeDraft(user);
    expect(editor.getByText(/^73 words · must be 60–120/)).toBeInTheDocument();
    const save = editor.getByRole("button", { name: "Save changes" });
    expect(save).toBeDisabled();

    await user.clear(editor.getByLabelText("Message (greeting, body and sign-off)"));
    await user.type(editor.getByLabelText("Message (greeting, body and sign-off)"), "Hi Priya, a short note.");
    expect(editor.getByText(/^5 words · must be 60–120/)).toHaveClass("text-destructive");
    expect(editor.getByText(/unsaved changes/)).toBeInTheDocument();
    await user.click(save);

    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.body).toEqual({ message: "Hi Priya, a short note." });
    const fresh = within(await screen.findByRole("region", { name: "Draft editor" }));
    expect(await fresh.findByText(/^7 words \(must be 60–120/)).toBeInTheDocument();
    expect(fresh.getByText("Edited by you")).toBeInTheDocument();
  });

  it("writes a new version in another style, and deletes a draft", async () => {
    const calls = fakeEmailApi();
    const user = userEvent.setup();
    const editor = await writeDraft(user);
    await user.selectOptions(editor.getByLabelText("Style for a new version"), "technical");
    await user.click(editor.getByRole("button", { name: "Write again" }));
    expect(calls.find((c) => c.path === "/emails/drafts/e1/regenerate")?.body).toEqual({ style: "technical" });
    const fresh = within(await screen.findByRole("region", { name: "Draft editor" }));
    expect(await fresh.findByDisplayValue("New subject")).toBeInTheDocument();

    await user.click(fresh.getByRole("button", { name: "Delete" }));
    await user.click(fresh.getByRole("button", { name: "Yes, delete draft" }));
    expect(await screen.findByText("No drafts yet.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Draft editor" })).not.toBeInTheDocument();
  });

  it("shows failed checks in the list and the server's reason when a draft cannot be written", async () => {
    fakeEmailApi({
      "POST /emails/drafts": () => reply(409, { detail: "Analyze this job first: the email is built from its analysis." }),
      "GET /emails?job_id=j1": () => [draft({ checks: [{ key: "facts", ok: false, message: "Not in your facts or the post: Kubernetes" }] })],
    });
    const user = userEvent.setup();
    renderApp("/cold-email?job=j1");
    expect(await screen.findByRole("button", { name: /Backend intern/ })).toHaveTextContent("1 check failed");
    await screen.findByRole("option", { name: "Default: Backend" });
    await user.click(screen.getByRole("button", { name: "Write draft" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Analyze this job first");
  });

  it("needs a job and a recipient", async () => {
    fakeEmailApi();
    const user = userEvent.setup();
    renderApp("/cold-email");
    const button = await screen.findByRole("button", { name: "Write draft" });
    expect(button).toBeDisabled();
    await screen.findByRole("option", { name: "Backend Intern at Nimbus Labs" });
    await user.selectOptions(screen.getByLabelText("Job"), "j1");
    expect(screen.getByLabelText("Send to")).toHaveValue("careers@nimbus.example");
    await user.clear(screen.getByLabelText("Send to"));
    expect(button).toBeDisabled();
  });
});

const CONNECTED = {
  configured: true, connected: true, account_email: "ada@gmail.com", can_send: true,
  connected_at: "2026-12-11T10:00:00Z", redirect_uri: "http://localhost:8000/x",
};

describe("Approve and send", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("sends only after you confirm, with a fresh idempotency key, and shows the proof", async () => {
    let list: EmailDraft[] = [];
    const calls = fakeEmailApi({
      "GET /integrations/google/status": () => CONNECTED,
      "GET /emails?job_id=j1": () => list,
      "POST /emails/drafts": () => {
        list = [draft()];
        return reply(201, list[0]);
      },
      "POST /emails/drafts/e1/approve-and-send": () => {
        list = [draft({ status: "sent", sent_from: "ada@gmail.com", sent_at: "2026-12-11T10:05:00Z",
                        updated_at: "2026-12-11T10:05:00Z" })];
        return list[0];
      },
    });
    const user = userEvent.setup();
    const editor = await writeDraft(user);
    await user.click(await editor.findByRole("button", { name: "Approve and send" }));
    expect(editor.getByText(/careers@nimbus\.example/, { selector: "strong" })).toBeInTheDocument();
    expect(editor.getByText("ada@gmail.com", { selector: "strong" })).toBeInTheDocument();
    expect(editor.getByText("Ada.pdf", { selector: "strong" })).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/approve-and-send"))).toBe(false); // not yet

    await user.click(editor.getByRole("button", { name: "Yes, send now" }));
    const sendCall = calls.find((c) => c.path === "/emails/drafts/e1/approve-and-send")!;
    expect(sendCall.headers["Idempotency-Key"]).toMatch(/^[a-f0-9]{32}$/);
    expect(sendCall.headers["X-CSRF-Token"]).toBe("csrf-1");
    const fresh = within(await screen.findByRole("region", { name: "Draft editor" }));
    expect(await fresh.findByText(/Sent from ada@gmail\.com/)).toBeInTheDocument();
    expect(fresh.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
  });

  it("is blocked by unsaved changes or failed checks, and asks to connect Gmail first", async () => {
    fakeEmailApi({ "GET /integrations/google/status": () => CONNECTED });
    const user = userEvent.setup();
    const editor = await writeDraft(user);
    await user.type(editor.getByLabelText("Subject"), " now");
    expect(await editor.findByRole("button", { name: "Approve and send" })).toBeDisabled();
    expect(editor.getByText("Save your changes first.")).toBeInTheDocument();
  });

  it("links to Settings when Gmail is not connected", async () => {
    fakeEmailApi({ "GET /integrations/google/status": () => ({ ...CONNECTED, connected: false, account_email: null }) });
    const editor = await writeDraft();
    expect(await editor.findByRole("link", { name: "connect Gmail in Settings" })).toHaveAttribute("href", "/settings");
    expect(editor.queryByRole("button", { name: "Approve and send" })).not.toBeInTheDocument();
  });

  it("an unclear send asks you to check your Sent folder", async () => {
    let current = draft({ status: "needs_check", error: "No answer from Gmail." });
    const calls = fakeEmailApi({
      "GET /integrations/google/status": () => CONNECTED,
      "GET /emails?job_id=j1": () => [current],
      "POST /emails/e1/resolve": () => {
        current = draft({ status: "sent", confirmed_by_user: true, sent_at: "2026-12-11T10:05:00Z", updated_at: "2026-12-11T10:06:00Z" });
        return current;
      },
    });
    const user = userEvent.setup();
    renderApp("/cold-email?job=j1");
    await user.click(await screen.findByRole("button", { name: /Backend intern/ }));
    const check = within(await screen.findByRole("region", { name: "Check needed" }));
    expect(check.getByText(/No answer from Gmail/)).toBeInTheDocument();
    await user.click(check.getByRole("button", { name: "It is in my Sent folder" }));
    expect(calls.find((c) => c.path === "/emails/e1/resolve")?.body).toEqual({ was_sent: true });
    expect(await screen.findByText(/You confirmed it is in your Sent folder/)).toBeInTheDocument();
  });

  it("shows why a send failed and lets you fix it", async () => {
    fakeEmailApi({
      "GET /integrations/google/status": () => CONNECTED,
      "GET /emails?job_id=j1": () => [draft({ status: "failed", error: "Gmail refused the email (400: Invalid To header)" })],
    });
    const user = userEvent.setup();
    renderApp("/cold-email?job=j1");
    await user.click(await screen.findByRole("button", { name: /Backend intern/ }));
    const editor = within(await screen.findByRole("region", { name: "Draft editor" }));
    expect(await editor.findByText(/Not sent: Gmail refused the email/)).toBeInTheDocument();
    expect(editor.getByLabelText("To")).toBeEnabled();
    expect(await editor.findByRole("button", { name: "Approve and send" })).toBeEnabled();
  });
});
