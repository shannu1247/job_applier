import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { summarize } from "@/components/resumes/ReviewPanel";
import { setCsrfToken } from "@/lib/api";
import type { Profile } from "@/lib/profile";
import type { Extraction, Resume } from "@/lib/resumes";
import { mockApi, renderApp, reply, type Req, setCsrfCookie } from "@/test/fakeApi";

const PROFILE: Profile = {
  id: "p1", full_name: "Ada L.", email: null, phone: null, location: null, college: null,
  degree: null, specialization: null, graduation_year: null, github_url: null,
  linkedin_url: null, portfolio_url: null, summary: null,
  skills: [{ id: "s1", name: "Python", canonical_name: "python", category: "language", proficiency: null, source: "manual" }],
  projects: [], experiences: [], educations: [], achievements: [],
};

const EXTRACTION: Extraction = {
  parser_version: "rules-1",
  personal: {
    full_name: "Ada Lovelace", email: "ada@example.com", phone: null,
    github_url: "https://github.com/ada", linkedin_url: null, portfolio_url: null, summary: null,
  },
  skills: [
    { name: "Python", category: "language", proficiency: null },
    { name: "React", category: "framework", proficiency: null },
    { name: "Docker", category: "tool", proficiency: null },
  ],
  projects: [{ title: "Heisenbug", description: null, tech_stack: ["Python"], url: null, highlights: ["Found bugs"] }],
  experiences: [{
    kind: "internship", company: "Acme", role: "", location: null, start_date: "2025-05-01",
    end_date: null, description: null, tech_stack: [],
  }],
  educations: [],
  achievements: [{ title: "Hackathon winner", description: null, achieved_on: null }],
  sections_found: ["projects", "experience", "skills"],
  warnings: ["Some experience entries are missing a company or role. Check them."],
};

function resume(over: Partial<Resume> = {}): Resume {
  return {
    id: "r1", label: "Main", original_filename: "Ada.pdf", size_bytes: 120_000, is_default: true,
    parse_status: "parsed", parse_error: null, created_at: "2026-12-05T10:00:00Z", ...over,
  };
}

function fakeResumeApi(initial: Resume[] = [], overrides: Record<string, (r: Req) => unknown> = {}) {
  const list = [...initial];
  return mockApi({
    "GET /profile": PROFILE,
    "GET /resumes": () => list,
    "GET /resumes/r1": () => ({ ...list.find((r) => r.id === "r1"), extraction: EXTRACTION }),
    "POST /resumes": () => {
      const r = resume();
      list.push(r);
      return reply(201, { ...r, extraction: EXTRACTION });
    },
    "POST /resumes/r2/default": () => {
      list.forEach((r) => (r.is_default = r.id === "r2"));
      return list[1];
    },
    "DELETE /resumes/r1": () => {
      list.splice(0, 1);
      return reply(204);
    },
    "POST /resumes/r1/apply-to-profile": () => ({
      personal_updated: ["email", "github_url"],
      added: { skills: 2, projects: 1, experiences: 1, educations: 0, achievements: 0 },
      skipped: { skills: 0, projects: 0, experiences: 0, educations: 0, achievements: 0 },
    }),
    ...overrides,
  });
}

const pdf = (name = "Ada.pdf", size = 1000) =>
  new File([new Uint8Array(size)], name, { type: "application/pdf" });

beforeEach(() => setCsrfCookie("csrf-r"));
afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfCookie(null);
  setCsrfToken(null);
});

describe("Resume Management page", () => {
  it("uploads a PDF with its name and the CSRF header, then opens the review", async () => {
    const calls = fakeResumeApi();
    renderApp("/resumes");
    expect(await screen.findByText(/No resumes yet/)).toBeInTheDocument();
    await userEvent.upload(screen.getByLabelText("PDF file"), pdf());
    await userEvent.type(screen.getByLabelText("Name (optional)"), "Backend roles");
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));

    expect(await screen.findByRole("heading", { name: "Review what was found" })).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/resumes")!;
    expect(post.headers["X-CSRF-Token"]).toBe("csrf-r");
    expect(post.headers["Content-Type"]).toBeUndefined(); // browser sets multipart boundary
    const form = post.body as FormData;
    expect((form.get("file") as File).name).toBe("Ada.pdf");
    expect(form.get("label")).toBe("Backend roles");
    expect(screen.getByRole("listitem", { name: "Resume Main" })).toBeInTheDocument();
  });

  it("refuses non-PDF and oversized files before uploading", async () => {
    const calls = fakeResumeApi();
    const user = userEvent.setup({ applyAccept: false });
    renderApp("/resumes");
    const input = await screen.findByLabelText("PDF file");
    await user.upload(input, new File(["hi"], "notes.docx"));
    expect(screen.getByRole("alert")).toHaveTextContent("Only PDF files are accepted.");
    await user.upload(input, pdf("big.pdf", 5 * 1024 * 1024 + 1));
    expect(screen.getByRole("alert")).toHaveTextContent("larger than 5 MB");
    expect(screen.getByRole("button", { name: "Upload" })).toBeDisabled();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows the server's reason when an upload is refused", async () => {
    fakeResumeApi([], { "POST /resumes": () => reply(409, { detail: "You already uploaded this exact file." }) });
    renderApp("/resumes");
    await userEvent.upload(await screen.findByLabelText("PDF file"), pdf());
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You already uploaded this exact file.");
  });

  it("marks a resume that could not be read, without a review button", async () => {
    fakeResumeApi([resume({ parse_status: "failed", parse_error: "It may be a scanned image." })]);
    renderApp("/resumes");
    const row = await screen.findByRole("listitem", { name: "Resume Main" });
    expect(within(row).getByText("Could not read")).toBeInTheDocument();
    expect(within(row).getByText("It may be a scanned image.")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: /Review/ })).not.toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Download" })).toHaveAttribute("href", "/api/v1/resumes/r1/download");
  });

  it("review: sensible defaults, edits are sent, only ticked items go to the server", async () => {
    const calls = fakeResumeApi([resume()]);
    renderApp("/resumes");
    await userEvent.click(await screen.findByRole("button", { name: "Review & add to profile" }));
    await screen.findByRole("heading", { name: "Review what was found" });
    expect(screen.getByText(/missing a company or role/)).toBeInTheDocument();

    // Name is already filled in the profile -> not ticked; empty email -> ticked.
    expect(screen.getByRole("checkbox", { name: "Use Full name" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Use Contact email" })).toBeChecked();
    // Python is already a skill.
    const python = screen.getByRole("checkbox", { name: /Python/ });
    expect(python).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /Docker/ })); // untick
    await userEvent.click(screen.getByRole("checkbox", { name: "Add achievement Hackathon winner" })); // untick

    // The experience has no role: fill it in.
    await userEvent.click(screen.getByRole("button", { name: /Edit experience/ }));
    await userEvent.type(screen.getByLabelText("Role *"), "SWE Intern");
    await userEvent.clear(screen.getByLabelText("Contact email"));
    await userEvent.type(screen.getByLabelText("Contact email"), "ada@work.example.com");

    await userEvent.click(screen.getByRole("button", { name: /Add 5 selected items to profile/ }));
    expect(await screen.findByText(/Added 2 details, 2 skills, 1 project, 1 experience\./)).toBeInTheDocument();
    const post = calls.find((c) => c.path === "/resumes/r1/apply-to-profile")!;
    expect(post.headers["X-CSRF-Token"]).toBe("csrf-r");
    expect(post.body).toEqual({
      personal: { email: "ada@work.example.com", github_url: "https://github.com/ada" },
      skills: [{ name: "React", category: "framework", proficiency: null }],
      projects: [{ title: "Heisenbug", description: null, tech_stack: ["Python"], url: null, highlights: ["Found bugs"] }],
      experiences: [{
        kind: "internship", company: "Acme", role: "SWE Intern", location: null,
        start_date: "2025-05-01", end_date: null, description: null, tech_stack: [],
      }],
      educations: [],
      achievements: [],
    });
  });

  it("review: a ticked item with a missing required field blocks the save", async () => {
    const calls = fakeResumeApi([resume()]);
    renderApp("/resumes");
    await userEvent.click(await screen.findByRole("button", { name: "Review & add to profile" }));
    await userEvent.click(await screen.findByRole("button", { name: /Add \d+ selected items/ }));
    expect(screen.getByText(/Fix these first: Experience #1: Role is required\./)).toBeInTheDocument();
    expect(screen.getByLabelText("Role *")).toBeInTheDocument(); // the broken item was opened
    expect(calls.some((c) => c.path.endsWith("apply-to-profile"))).toBe(false);
  });

  it("makes another resume the default and deletes after confirmation", async () => {
    const calls = fakeResumeApi([resume(), resume({ id: "r2", label: "ML", is_default: false })]);
    renderApp("/resumes");
    const ml = await screen.findByRole("listitem", { name: "Resume ML" });
    await userEvent.click(within(ml).getByRole("button", { name: "Make default" }));
    expect(await within(ml).findByText("Default")).toBeInTheDocument();

    const main = screen.getByRole("listitem", { name: "Resume Main" });
    await userEvent.click(within(main).getByRole("button", { name: "Delete" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(within(main).getByRole("button", { name: "Yes, delete" }));
    expect(await screen.findByRole("listitem", { name: "Resume ML" })).toBeInTheDocument();
    expect(screen.queryByRole("listitem", { name: "Resume Main" })).not.toBeInTheDocument();
  });
});

describe("apply summary", () => {
  it("counts what was added and skipped", () => {
    expect(
      summarize({
        personal_updated: [],
        added: { skills: 1, projects: 0, experiences: 0, educations: 0, achievements: 0 },
        skipped: { skills: 2, projects: 1, experiences: 0, educations: 0, achievements: 0 },
      }),
    ).toBe("Added 1 skill. Skipped 3 items already in your profile.");
  });
});
