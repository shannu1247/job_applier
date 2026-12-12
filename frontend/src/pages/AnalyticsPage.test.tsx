import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ticks } from "@/components/charts/charts";
import type { MethodStats, StatusCount, Summary, WeekPoint } from "@/lib/analytics";
import { mockApi, renderApp } from "@/test/fakeApi";

const SUMMARY: Summary = {
  tracked: 7, applied: 6, applied_last_7_days: 2, cold_emails_sent: 4, websites_submitted: 2, responded: 3,
  response_rate: 50, interviews: 1, interview_rate: 17, selected: 0, rejected: 1, awaiting: 2,
  followups_due: 1, needs_check: 0,
};
const WEEKS: WeekPoint[] = [
  { week_start: "2026-11-23", cold_email: 0, website: 0, responded: 0 },
  { week_start: "2026-11-30", cold_email: 1, website: 2, responded: 2 },
  { week_start: "2026-12-07", cold_email: 2, website: 0, responded: 1 },
];
const STATUSES: StatusCount[] = [
  { status: "email_sent", count: 2 },
  { status: "recruiter_replied", count: 1 },
];
const METHODS: MethodStats[] = [
  { method: "cold_email", applied: 4, responded: 2, response_rate: 50 },
  { method: "website", applied: 0, responded: 0, response_rate: null },
];

function api() {
  return mockApi({
    "GET /analytics/summary": SUMMARY,
    "GET /analytics/timeseries?weeks=12": WEEKS,
    "GET /analytics/timeseries?weeks=4": WEEKS.slice(1),
    "GET /analytics/status-breakdown": STATUSES,
    "GET /analytics/by-method": METHODS,
  });
}

describe("Analytics page", () => {
  it("shows the key numbers, the weekly chart with a table, statuses and rates", async () => {
    api();
    renderApp("/analytics");
    const kpis = await screen.findByRole("region", { name: "Key numbers" });
    expect(kpis).toHaveTextContent("Applied6");
    expect(kpis).toHaveTextContent("Response rate50%");
    expect(kpis).toHaveTextContent("3 of 6 answered");

    expect(await screen.findByRole("img", { name: /Applications per week, last 12 weeks/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Legend")).toHaveTextContent("Cold emailWebsite");
    const table = screen.getByRole("table", { name: "Applications per week" });
    expect(within(table).getAllByRole("row")).toHaveLength(4);

    const bars = await screen.findByRole("list", { name: "Applications by status" });
    expect(bars).toHaveTextContent("Email sent2");
    const meters = screen.getByRole("list", { name: "Response rate by method" });
    expect(meters).toHaveTextContent("Cold email50%");
    expect(meters).toHaveTextContent("Website–");
  });

  it("shows a tooltip with every series on hover and changes the range", async () => {
    const calls = api();
    const user = userEvent.setup();
    renderApp("/analytics");
    const week = await screen.findByLabelText(/: Cold email 1, Website 2$/);
    await user.hover(week);
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("1Cold email");
    expect(tip).toHaveTextContent("2Website");
    await user.selectOptions(screen.getByLabelText("Time range"), "4");
    expect(await screen.findByRole("img", { name: /last 4 weeks/ })).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/analytics/timeseries?weeks=4")).toBe(true);
  });

  it("dashboard shows the numbers and what needs you", async () => {
    api();
    renderApp("/");
    expect(await screen.findByRole("region", { name: "Key numbers" })).toHaveTextContent("Interviews1");
    expect(await screen.findByRole("link", { name: "1 follow-up is due" })).toHaveAttribute("href", "/follow-ups");
  });
});

describe("axis ticks", () => {
  it("are clean integers covering the max", () => {
    expect(ticks(0)).toEqual([0, 1]);
    expect(ticks(3)).toEqual([0, 1, 2, 3]);
    expect(ticks(7)).toEqual([0, 2, 4, 6, 8]);
    expect(ticks(37)).toEqual([0, 10, 20, 30, 40]);
  });
});
