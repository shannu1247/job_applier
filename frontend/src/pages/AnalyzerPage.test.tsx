import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AnalyzeResult, Job, JobAnalysis, MatchReport, MatchResult, NewJob } from "@/lib/jobs";
import { mockApi, renderApp, reply, type Req, setCsrfCookie } from "@/test/fakeApi";

const POST = "Nimbus Labs is hiring a Backend Engineering Intern in Pune. Python, FastAPI and Postgres required.";

const ANALYSIS: JobAnalysis = {
  company_name: "Nimbus Labs", title: "Backend Engineering Intern", job_type: "internship",
  work_mode: "onsite", location: "Pune, India",
  required_skills: ["Python", "FastAPI", "PostgreSQL", "Git"], preferred_skills: ["Docker"],
  min_years: null, education_req: "B.Tech in CS", responsibilities: ["Build REST APIs"],
  recruiter_name: "Priya Raman", recruiter_email: "careers@nimbuslabs.example",
  application_url: null, salary: "₹35,000/month", summary: "Backend internship on billing software.",
  warnings: [], model: "openai/gpt-oss-120b", prompt_version: "jd_analyzer_v1",
};

function result(over: Partial<AnalyzeResult> = {}): AnalyzeResult {
  return { analysis: ANALYSIS, description: POST, duplicate: null, ...over };
}

function job(over: Partial<Job> = {}): Job {
  return {
    id: "j1", company_name: "Nimbus Labs", title: "Backend Engineering Intern", job_type: "internship",
    location: "Pune, India", source_platform: null, application_url: null, recruiter_name: null,
    recruiter_email: null, created_at: "2026-12-06T10:00:00Z", latest_description: null, analysis: null,
    match_score: null, ...over,
  };
}

function matchResult(over: Partial<MatchResult> = {}): MatchResult {
  return {
    resume_id: "r1", label: "Backend", is_default: false, score: 82,
    components: [
      { key: "required_skills", label: "Required skills", weight: 40, applicable: true, value: 0.75, max_points: 50, points: 37.5, reason: "You show 3 of 4 required skills." },
      { key: "experience", label: "Experience", weight: 20, applicable: false, value: 0, max_points: 0, points: 0, reason: "The post does not ask for a number of years." },
    ],
    skills: [
      { skill: "Python", required: true, credit: 1, how: "skill", source: "skills list" },
      { skill: "SQL", required: true, credit: 1, how: "implied", source: "via PostgreSQL" },
      { skill: "MongoDB", required: true, credit: 0.5, how: "related", source: "related: Firebase" },
      { skill: "Docker", required: true, credit: 0, how: "missing", source: null },
    ],
    matched_skills: ["Python", "SQL", "MongoDB"], missing_skills: ["Docker"],
    suggestions: ['"Docker" is in your profile but not in this resume. Add it if you used it.'],
    note: null, ...over,
  };
}

function report(over: Partial<MatchReport> = {}): MatchReport {
  return {
    job_id: "j1", scorer_version: "match-1", computed_at: "2026-12-06T10:00:00Z", stale: false,
    recommended_resume_id: "r1",
    results: [
      matchResult(),
      matchResult({ resume_id: null, label: "Your full profile", score: 90, suggestions: ["Lead with your project \"Billing API\"."] }),
    ],
    ...over,
  };
}

function fakeJobsApi(analyze: (r: Req) => unknown = () => result(), initial: Job[] = []) {
  const list = [...initial];
  return mockApi({
    "POST /jobs/analyze": analyze,
    "GET /jobs": () => ({ items: list, total: list.length, limit: 50, offset: 0 }),
    "POST /jobs": (r) => {
      const body = r.body as NewJob;
      const j = job({ id: `j${list.length + 1}`, company_name: body.company_name, title: body.title });
      list.push(j);
      return reply(201, j);
    },
    "GET /jobs/j1/match": () => reply(404, { detail: "This job has not been matched yet" }),
    "POST /jobs/j1/match": () => report(),
    "DELETE /jobs/j1": () => {
      list.splice(0, 1);
      return reply(204);
    },
  });
}

async function analyzePost(user = userEvent.setup()) {
  await user.type(await screen.findByLabelText("Job description"), POST);
  await user.click(screen.getByRole("button", { name: "Analyze" }));
  return within(await screen.findByRole("region", { name: "Analysis result" }));
}

describe("Job Analyzer page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("needs enough text or a link before analyzing", async () => {
    fakeJobsApi();
    const user = userEvent.setup();
    renderApp("/analyzer");
    const button = await screen.findByRole("button", { name: "Analyze" });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText("Job description"), "too short");
    expect(button).toBeDisabled();
    expect(screen.getByText(/Paste at least 50 characters/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Job description"));
    await user.type(screen.getByLabelText(/Link to the posting/), "https://acme.example/jobs/1");
    expect(button).toBeEnabled();
  });

  it("shows the analysis for review and saves the edited result", async () => {
    const calls = fakeJobsApi();
    const user = userEvent.setup();
    renderApp("/analyzer");
    const review = await analyzePost(user);

    expect(calls.find((c) => c.path === "/jobs/analyze")?.body).toEqual({ text: POST });
    expect(review.getByLabelText("Company *")).toHaveValue("Nimbus Labs");
    expect(review.getByLabelText("Recruiter email")).toHaveValue("careers@nimbuslabs.example");
    expect(review.getByText("Build REST APIs")).toBeInTheDocument();

    // Edit: drop Git, add Docker as required (it must leave the nice-to-have list), fix the title.
    await user.click(review.getByRole("button", { name: "Remove Git" }));
    await user.type(review.getByLabelText("Add to required skills"), "Docker{Enter}");
    await user.clear(review.getByLabelText("Job title *"));
    await user.type(review.getByLabelText("Job title *"), "Backend Intern");
    await user.click(review.getByRole("button", { name: "Save job" }));

    expect(await screen.findByText("Saved: Backend Intern at Nimbus Labs.")).toBeInTheDocument();
    const saved = calls.find((c) => c.method === "POST" && c.path === "/jobs")!;
    const body = saved.body as NewJob;
    expect(saved.headers["X-CSRF-Token"]).toBe("csrf-1");
    expect(body.title).toBe("Backend Intern");
    expect(body.description).toBe(POST);
    expect(body.analysis.required_skills).toEqual(["Python", "FastAPI", "PostgreSQL", "Docker"]);
    expect(body.analysis.preferred_skills).toEqual([]);
    expect(body.application_url).toBeNull();
    // The review closes and the saved list shows the job.
    expect(screen.queryByRole("region", { name: "Analysis result" })).not.toBeInTheDocument();
    const row = await screen.findByRole("listitem", { name: "Job Backend Intern at Nimbus Labs" });
    // Its match opens and is scored right away (nothing stored yet -> POST).
    expect(await within(row).findByText(/Best resume for this job/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/jobs/j1/match")).toBe(true);
  });

  it("warns about a duplicate and shows analyzer warnings", async () => {
    fakeJobsApi(() =>
      result({
        duplicate: { job_id: "j1", company_name: "Nimbus Labs", title: "Backend Engineering Intern", created_at: "2026-12-01T00:00:00Z" },
        analysis: { ...ANALYSIS, company_name: null, warnings: ["No company name was found. Please fill it in."] },
      }),
    );
    renderApp("/analyzer");
    const review = await analyzePost();
    expect(review.getByText(/You already saved this job/)).toBeInTheDocument();
    expect(review.getByText("No company name was found. Please fill it in.")).toBeInTheDocument();
    // Company is required before saving.
    expect(review.getByRole("button", { name: "Save job" })).toBeDisabled();
  });

  it("rejects impossible years of experience", async () => {
    fakeJobsApi();
    const user = userEvent.setup();
    renderApp("/analyzer");
    const review = await analyzePost(user);
    await user.type(review.getByLabelText("Minimum years of experience"), "99");
    expect(review.getByText("Use a number from 0 to 50.")).toBeInTheDocument();
    expect(review.getByRole("button", { name: "Save job" })).toBeDisabled();
  });

  it("shows the server's message when the AI is busy or a link cannot be read", async () => {
    fakeJobsApi(() => reply(503, { detail: "The free AI service is busy (rate limit). Try again in about 20 seconds.", retry_after_seconds: 20 }));
    renderApp("/analyzer");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Job description"), POST);
    await user.click(screen.getByRole("button", { name: "Analyze" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in about 20 seconds.");
    expect(screen.queryByRole("region", { name: "Analysis result" })).not.toBeInTheDocument();
  });

  it("shows a save conflict clearly", async () => {
    mockApi({
      "POST /jobs/analyze": result(),
      "GET /jobs": { items: [], total: 0, limit: 50, offset: 0 },
      "POST /jobs": () => reply(409, { detail: "This job already exists", existing_job_id: "j9" }),
    });
    renderApp("/analyzer");
    const user = userEvent.setup();
    const review = await analyzePost(user);
    await user.click(review.getByRole("button", { name: "Save job" }));
    expect(await review.findByRole("alert")).toHaveTextContent("This job is already saved. This job already exists");
  });

  it("lists, searches and deletes saved jobs", async () => {
    const calls = fakeJobsApi(undefined, [job({ application_url: "https://nimbuslabs.example/jobs/7" })]);
    const user = userEvent.setup();
    renderApp("/analyzer");
    const row = await screen.findByRole("listitem", { name: "Job Backend Engineering Intern at Nimbus Labs" });
    expect(within(row).getByRole("link", { name: "Open" })).toHaveAttribute("href", "https://nimbuslabs.example/jobs/7");

    await user.click(within(row).getByRole("button", { name: "Delete" }));
    await user.click(within(row).getByRole("button", { name: "Yes, delete" }));
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/jobs/j1")).toBe(true);
    expect(await screen.findByText("No saved jobs yet.")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Search saved jobs"), "nim");
    expect(calls.some((c) => c.path === "/jobs?q=nim")).toBe(true);
  });

  describe("match panel", () => {
    function matchApi(routes: Record<string, (r: Req) => unknown>) {
      return mockApi({
        "GET /jobs": { items: [job({ match_score: 82 })], total: 1, limit: 50, offset: 0 },
        ...routes,
      });
    }

    async function openMatch() {
      const user = userEvent.setup();
      renderApp("/analyzer");
      const row = await screen.findByRole("listitem", { name: "Job Backend Engineering Intern at Nimbus Labs" });
      expect(within(row).getByLabelText("Match score 82")).toBeInTheDocument();
      await user.click(within(row).getByRole("button", { name: "Match" }));
      return { user, row };
    }

    it("shows the stored match with breakdown, evidence and suggestions", async () => {
      const calls = matchApi({ "GET /jobs/j1/match": () => report() });
      const { user } = await openMatch();
      const panel = await screen.findByRole("region", { name: "Match result" });
      expect(within(panel).getByText("Backend", { selector: "strong" })).toBeInTheDocument();
      expect(within(panel).getByText("82 / 100")).toBeInTheDocument();
      const table = within(panel).getByRole("table", { name: "Score breakdown for Backend" });
      expect(within(table).getByText("38 / 50")).toBeInTheDocument();
      expect(within(table).getByText("not asked")).toBeInTheDocument();
      expect(within(panel).getByLabelText("SQL: shown (via PostgreSQL)")).toBeInTheDocument();
      expect(within(panel).getByLabelText("MongoDB: partly shown (related: Firebase)")).toBeInTheDocument();
      expect(within(panel).getByLabelText("Docker: missing")).toBeInTheDocument();
      expect(within(panel).getByText(/"Docker" is in your profile but not in this resume/)).toBeInTheDocument();

      await user.click(within(panel).getByRole("tab", { name: /Your full profile/ }));
      expect(within(panel).getByRole("table", { name: "Score breakdown for Your full profile" })).toBeInTheDocument();
      expect(within(panel).getByText(/Lead with your project/)).toBeInTheDocument();
      // A fresh stored match is not recomputed.
      expect(calls.some((c) => c.method === "POST" && c.path === "/jobs/j1/match")).toBe(false);
    });

    it("recomputes once when the stored match is out of date, and on demand", async () => {
      const calls = matchApi({
        "GET /jobs/j1/match": () => report({ stale: true }),
        "POST /jobs/j1/match": () => report({ results: [matchResult({ score: 95 })] }),
      });
      const { user } = await openMatch();
      const panel = await screen.findByRole("region", { name: "Match result" });
      expect(await within(panel).findByText("95 / 100")).toBeInTheDocument();
      const posts = () => calls.filter((c) => c.method === "POST" && c.path === "/jobs/j1/match").length;
      expect(posts()).toBe(1);
      await user.click(within(panel).getByRole("button", { name: "Recalculate" }));
      await vi.waitFor(() => expect(posts()).toBe(2));
    });

    it("explains when the job must be analyzed first, or there is no resume", async () => {
      matchApi({
        "GET /jobs/j1/match": () => reply(404, { detail: "This job has not been matched yet" }),
        "POST /jobs/j1/match": () => reply(409, { detail: "This job has not been analyzed yet. Analyze it first, then match." }),
      });
      const { row } = await openMatch();
      expect(await within(row).findByText(/Analyze it first, then match/)).toBeInTheDocument();
    });

    it("shows the full profile when there is no readable resume", async () => {
      matchApi({
        "GET /jobs/j1/match": () =>
          report({ recommended_resume_id: null, results: [matchResult({ resume_id: null, label: "Your full profile" })] }),
      });
      const { row } = await openMatch();
      expect(await within(row).findByText(/No readable resume yet/)).toBeInTheDocument();
      expect(within(row).queryByText(/Best resume for this job/)).not.toBeInTheDocument();
    });
  });
});
