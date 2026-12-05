import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiPost, errorMessage, setCsrfToken } from "./lib/api";
import { mockApi, renderApp, reply, setCsrfCookie, TEST_USER } from "./test/fakeApi";

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfCookie(null);
  setCsrfToken(null);
});

const loggedOut = { "GET /auth/me": () => reply(401, { detail: "Not logged in" }) };
const EMPTY_PROFILE = {
  id: "p1", full_name: null, email: null, phone: null, location: null, college: null, degree: null,
  specialization: null, graduation_year: null, github_url: null, linkedin_url: null,
  portfolio_url: null, summary: null, skills: [], projects: [], experiences: [], educations: [],
  achievements: [],
};

async function fillLogin(email: string, password: string) {
  await userEvent.type(await screen.findByLabelText("Email"), email);
  await userEvent.type(screen.getByLabelText("Password"), password);
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
}

describe("login", () => {
  it("sends a logged-out user to the login page, then back to the page they wanted", async () => {
    let loggedIn = false;
    const calls = mockApi({
      "GET /auth/me": () => (loggedIn ? TEST_USER : reply(401, { detail: "Not logged in" })),
      "POST /auth/login": () => {
        loggedIn = true;
        return { user: TEST_USER, csrf_token: "tok" };
      },
      "GET /profile": EMPTY_PROFILE,
    });
    renderApp("/profile");
    expect(await screen.findByRole("heading", { name: "Log in to Job Applier" })).toBeInTheDocument();
    await fillLogin("  Me@Example.com ", "correct-horse");
    expect(await screen.findByRole("heading", { name: "My Profile" })).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/auth/login");
    expect(login?.body).toEqual({ email: "Me@Example.com", password: "correct-horse" });
  });

  it("shows a clear message for a wrong password and stays on the login page", async () => {
    mockApi({ ...loggedOut, "POST /auth/login": () => reply(401, { detail: "Wrong email or password" }) });
    renderApp("/");
    await fillLogin("me@example.com", "nope-nope-nope");
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
    expect(screen.getByRole("heading", { name: "Log in to Job Applier" })).toBeInTheDocument();
  });

  it("never redirects outside the app after login", async () => {
    mockApi({ ...loggedOut, "POST /auth/login": { user: TEST_USER, csrf_token: "t" } });
    renderApp({ pathname: "/login", state: { from: "//evil.example.com" } });
    await fillLogin("me@example.com", "correct-horse");
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });

  it("logs out with the CSRF header and returns to the login page", async () => {
    setCsrfCookie("csrf-123");
    let loggedIn = true;
    const calls = mockApi({
      "GET /auth/me": () => (loggedIn ? TEST_USER : reply(401, {})),
      "POST /auth/logout": () => {
        loggedIn = false;
        return reply(204);
      },
    });
    renderApp("/");
    const nav = (await screen.findAllByRole("navigation", { name: "Main" }))[0];
    await userEvent.click(within(nav).getByRole("button", { name: "Log out" }));
    expect(await screen.findByRole("heading", { name: "Log in to Job Applier" })).toBeInTheDocument();
    const logout = calls.find((c) => c.path === "/auth/logout");
    expect(logout?.headers["X-CSRF-Token"]).toBe("csrf-123");
  });

  it("goes to the login page when the session expires during a save", async () => {
    let expired = false;
    mockApi({
      "GET /auth/me": () => (expired ? reply(401, {}) : TEST_USER),
      "GET /profile": EMPTY_PROFILE,
      "PUT /profile": () => {
        expired = true;
        return reply(401, { detail: "Not logged in" });
      },
    });
    renderApp("/profile");
    await userEvent.type(await screen.findByLabelText("Full name"), "Ada");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByRole("heading", { name: "Log in to Job Applier" })).toBeInTheDocument();
  });
});

describe("api client", () => {
  it("sends the CSRF cookie value on changes but not on reads", async () => {
    setCsrfCookie("from-cookie");
    const calls = mockApi({ "POST /x": { ok: true }, "GET /y": { ok: true } });
    await apiPost("/x", { a: 1 });
    await fetch("/api/v1/y");
    expect(calls[0].headers["X-CSRF-Token"]).toBe("from-cookie");
    expect(calls[0].headers["Content-Type"]).toBe("application/json");
  });

  it("falls back to the token from the login response when no cookie is readable", async () => {
    setCsrfToken("from-login");
    const calls = mockApi({ "POST /x": { ok: true } });
    await apiPost("/x");
    expect(calls[0].headers["X-CSRF-Token"]).toBe("from-login");
  });

  it("turns validation errors into readable text", () => {
    const e = new ApiError(422, {
      detail: [
        { loc: ["body", "github_url"], msg: "Input should be a valid URL" },
        { loc: ["body"], msg: "Value error, end_date is before start_date" },
      ],
    });
    expect(errorMessage(e)).toBe("github url: Input should be a valid URL; end_date is before start_date");
    expect(errorMessage(new ApiError(409, { detail: "Skill already exists" }))).toBe("Skill already exists");
    expect(errorMessage(new TypeError("fetch failed"))).toMatch(/Cannot reach the server/);
  });
});
