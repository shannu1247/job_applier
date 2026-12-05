import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setCsrfToken } from "@/lib/api";
import type { Profile } from "@/lib/profile";
import { mockApi, renderApp, reply, type Req, setCsrfCookie } from "@/test/fakeApi";

function makeProfile(): Profile {
  return {
    id: "p1",
    full_name: "Ada Lovelace",
    email: "ada@example.com",
    phone: null,
    location: "Nagpur, India",
    college: null,
    degree: "B.Tech",
    specialization: null,
    graduation_year: 2027,
    github_url: null,
    linkedin_url: null,
    portfolio_url: null,
    summary: null,
    skills: [
      { id: "s1", name: "Python", canonical_name: "python", category: "language", proficiency: null, source: "manual" },
    ],
    projects: [
      {
        id: "pr1", title: "Heisenbug", description: "A debugger", tech_stack: ["Python"],
        url: null, highlights: [], source: "resume",
      },
    ],
    experiences: [
      {
        id: "e1", kind: "internship", company: "Acme", role: "Intern", location: null,
        start_date: "2026-05-01", end_date: null, description: null, tech_stack: [], source: "manual",
      },
    ],
    educations: [],
    achievements: [],
  };
}

/** A tiny in-memory backend so lists really change after a save. */
function fakeProfileApi(overrides: Record<string, (req: Req) => unknown> = {}) {
  const state = makeProfile();
  let n = 0;
  const collectionRoutes = Object.fromEntries(
    (["skills", "projects", "experiences", "educations", "achievements"] as const).flatMap((key) => {
      const list = state[key] as unknown as Record<string, unknown>[];
      return [
        [`POST /profile/${key}`, (r: Req) => {
          const item = { id: `new${++n}`, source: "manual", ...(r.body as object) };
          list.push(item);
          return reply(201, item);
        }],
        ...list.map((it) => [`PUT /profile/${key}/${it.id}`, (r: Req) => {
          Object.assign(it, r.body as object);
          return it;
        }]),
        ...list.map((it) => [`DELETE /profile/${key}/${it.id}`, () => {
          list.splice(list.indexOf(it), 1);
          return reply(204);
        }]),
      ];
    }),
  );
  return mockApi({
    "GET /profile": () => structuredClone(state),
    "PUT /profile": (r: Req) => Object.assign(state, r.body as object),
    ...collectionRoutes,
    ...overrides,
  });
}

const section = (name: string) =>
  screen.getByRole("heading", { name: new RegExp(`^${name}`) }).closest(".rounded-xl") as HTMLElement;

beforeEach(() => setCsrfCookie("csrf-abc"));
afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfCookie(null);
  setCsrfToken(null);
});

describe("My Profile page", () => {
  it("shows saved details and every list section", async () => {
    fakeProfileApi();
    renderApp("/profile");
    expect(await screen.findByLabelText("Full name")).toHaveValue("Ada Lovelace");
    expect(screen.getByLabelText("Graduation year")).toHaveValue("2027");
    for (const title of ["Skills", "Projects", "Experience", "Education", "Achievements"]) {
      expect(screen.getByRole("heading", { name: new RegExp(`^${title}`) })).toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "Edit skill Python" })).toBeInTheDocument();
    expect(screen.getByText("Intern · Acme")).toBeInTheDocument();
    expect(screen.getByText("From resume")).toBeInTheDocument(); // the Heisenbug project
  });

  it("saves personal details with the CSRF header, blanks as null and the year as a number", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    const save = await screen.findByRole("button", { name: "Save details" });
    expect(save).toBeDisabled(); // nothing changed yet
    await userEvent.clear(screen.getByLabelText("Location"));
    await userEvent.type(screen.getByLabelText("GitHub"), "https://github.com/ada");
    await userEvent.click(save);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT" && c.path === "/profile")!;
    expect(put.headers["X-CSRF-Token"]).toBe("csrf-abc");
    expect(put.body).toMatchObject({
      full_name: "Ada Lovelace",
      location: null,
      github_url: "https://github.com/ada",
      graduation_year: 2027,
      summary: null,
    });
    expect(Object.keys(put.body as object)).toHaveLength(12);
  });

  it("blocks a bad graduation year before calling the server", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    const year = await screen.findByLabelText("Graduation year");
    await userEvent.clear(year);
    await userEvent.type(year, "27");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(screen.getByRole("alert")).toHaveTextContent("4-digit year");
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("shows the server's validation message", async () => {
    fakeProfileApi({
      "PUT /profile": () =>
        reply(422, { detail: [{ loc: ["body", "linkedin_url"], msg: "Input should be a valid URL" }] }),
    });
    renderApp("/profile");
    await userEvent.type(await screen.findByLabelText("LinkedIn"), "not a url");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("linkedin url: Input should be a valid URL");
  });

  it("adds a skill and shows it in the list", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const skills = section("Skills");
    await userEvent.click(within(skills).getByRole("button", { name: "Add skill" }));
    const form = within(skills).getByRole("form", { name: "New skill" });
    await userEvent.type(within(form).getByLabelText("Skill *"), " FastAPI ");
    await userEvent.selectOptions(within(form).getByLabelText("Category"), "framework");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await within(skills).findByRole("button", { name: "Edit skill FastAPI" })).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/profile/skills")!;
    expect(post.body).toEqual({ name: "FastAPI", category: "framework", proficiency: null });
    expect(post.headers["X-CSRF-Token"]).toBe("csrf-abc");
  });

  it("shows a duplicate-skill error from the server", async () => {
    fakeProfileApi({ "POST /profile/skills": () => reply(409, { detail: "This skill already exists" }) });
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const skills = section("Skills");
    await userEvent.click(within(skills).getByRole("button", { name: "Add skill" }));
    await userEvent.type(within(skills).getByLabelText("Skill *"), "python");
    await userEvent.click(within(skills).getByRole("button", { name: "Save" }));
    expect(await within(skills).findByRole("alert")).toHaveTextContent("This skill already exists");
  });

  it("requires a project title before saving", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const projects = section("Projects");
    await userEvent.click(within(projects).getByRole("button", { name: "Add project" }));
    await userEvent.click(within(projects).getByRole("button", { name: "Save" }));
    expect(within(projects).getByRole("alert")).toHaveTextContent("Title is required.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("edits a project: comma list becomes an array, one highlight per line", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const projects = section("Projects");
    await userEvent.click(within(projects).getByRole("button", { name: "Edit project Heisenbug" }));
    const form = within(projects).getByRole("form", { name: "Edit project" });
    const stack = within(form).getByLabelText("Tech stack");
    expect(stack).toHaveValue("Python");
    await userEvent.type(stack, ", LangGraph,, ");
    await userEvent.type(within(form).getByLabelText("Highlights"), "Found 12 bugs{enter}{enter}Used by 3 teams");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await within(projects).findByText("LangGraph")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT" && c.path === "/profile/projects/pr1")!;
    expect(put.body).toMatchObject({
      title: "Heisenbug",
      tech_stack: ["Python", "LangGraph"],
      highlights: ["Found 12 bugs", "Used by 3 teams"],
      url: null,
    });
  });

  it("asks for confirmation before deleting", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const exp = section("Experience");
    await userEvent.click(within(exp).getByRole("button", { name: "Edit experience Intern at Acme" }));
    await userEvent.click(within(exp).getByRole("button", { name: "Delete" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(within(exp).getByRole("button", { name: "Yes, delete" }));
    expect(await within(exp).findByText("Nothing added yet.")).toBeInTheDocument();
    const del = calls.find((c) => c.method === "DELETE")!;
    expect(del.path).toBe("/profile/experiences/e1");
    expect(del.headers["X-CSRF-Token"]).toBe("csrf-abc");
  });

  it("cancel closes the form without saving", async () => {
    const calls = fakeProfileApi();
    renderApp("/profile");
    await screen.findByLabelText("Full name");
    const ach = section("Achievements");
    await userEvent.click(within(ach).getByRole("button", { name: "Add achievement" }));
    await userEvent.type(within(ach).getByLabelText("Title *"), "Hackathon winner");
    await userEvent.click(within(ach).getByRole("button", { name: "Cancel" }));
    expect(within(ach).queryByRole("form")).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});
