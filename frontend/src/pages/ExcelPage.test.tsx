import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { ExcelStatus, ImportChange, ImportResult, SyncRun } from "@/lib/excel";
import { mockApi, renderApp, reply, setCsrfCookie } from "@/test/fakeApi";

const RUN: SyncRun = {
  id: "run1", direction: "import", status: "preview", rows_written: 0, rows_changed: 2,
  error: null, created_at: "2026-12-11T10:00:00Z", finished_at: null,
};
const STATUS: ExcelStatus = {
  filename: "Job_Application_Tracker.xlsx", rows: 3,
  last_export: { ...RUN, id: "e1", direction: "export", status: "success", rows_written: 3, rows_changed: 0, finished_at: "2026-12-11T09:00:00Z" },
  editable_columns: ["Outcome", "Recruiter Response", "Interview Date", "Assessment Details", "Notes"],
};

function change(over: Partial<ImportChange>): ImportChange {
  return {
    id: "c1", kind: "change", row_number: 2, app_public_id: "APP-000002", company: "Nimbus Labs",
    title: "Backend Intern", field: "Outcome", old_value: "Pending", new_value: "Recruiter Replied",
    reason: null, applied: false, resolution: null, ...over,
  };
}

const PREVIEW: ImportResult = {
  run: RUN,
  changes: [
    change({}),
    change({ id: "c2", kind: "conflict", field: "Notes", old_value: "From the app", new_value: "From Excel",
             reason: "Also changed in the app since this file was made" }),
    change({ id: "c3", kind: "ignored", field: "Company Name", old_value: "Nimbus Labs", new_value: "Renamed",
             reason: "Company Name is kept by the app; edits there are not saved." }),
    change({ id: "c4", kind: "invalid", field: "Interview Date", old_value: null, new_value: "next friday",
             reason: "“next friday” is not a date; use YYYY-MM-DD, e.g. 2026-12-24" }),
  ],
};

async function uploadFile(user = userEvent.setup()) {
  renderApp("/excel");
  const file = new File(["PK fake"], "Job_Application_Tracker.xlsx");
  await user.upload(await screen.findByLabelText("Excel file (.xlsx)"), file);
  await user.click(screen.getByRole("button", { name: "Upload and preview" }));
  return within(await screen.findByRole("region", { name: "Import preview" }));
}

describe("Excel Job Tracker page", () => {
  beforeEach(() => setCsrfCookie("csrf-1"));

  it("shows the file, the editable columns, and downloads from the API", async () => {
    mockApi({ "GET /excel/status": STATUS, "GET /excel/sync-runs": [STATUS.last_export] });
    renderApp("/excel");
    expect(await screen.findByText(/application(s)? in the file/)).toHaveTextContent("3 applications in the file");
    expect(screen.getByText(/Recruiter Response, Interview Date/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download" })).toHaveAttribute("href", "/api/v1/excel/download");
    expect(await screen.findByRole("list", { name: "Recent activity" })).toHaveTextContent("Saved file (3 rows)");
  });

  it("rebuild reports a locked file in plain words", async () => {
    let status = STATUS;
    const calls = mockApi({
      "GET /excel/status": () => status,
      "GET /excel/sync-runs": [],
      "POST /excel/sync": () => {
        status = { ...STATUS, last_export: { ...STATUS.last_export!, status: "failed",
          error: "The tracker file could not be saved. If it is open in Excel, close it and press Rebuild." } };
        return status.last_export;
      },
    });
    const user = userEvent.setup();
    renderApp("/excel");
    await user.click(await screen.findByRole("button", { name: "Rebuild now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("If it is open in Excel, close it");
    expect(calls.find((c) => c.path === "/excel/sync")?.headers["X-CSRF-Token"]).toBe("csrf-1");
  });

  it("previews an upload, needs a choice for each conflict, then applies", async () => {
    const calls = mockApi({
      "GET /excel/status": STATUS,
      "GET /excel/sync-runs": [],
      "POST /excel/upload": () => reply(201, PREVIEW),
      "POST /excel/imports/run1/apply": () => ({
        run: { ...RUN, status: "success", rows_changed: 2, finished_at: "2026-12-11T10:01:00Z" },
        changes: PREVIEW.changes.map((c) =>
          c.id === "c1" ? { ...c, applied: true } : c.id === "c2" ? { ...c, applied: true, resolution: "file" } : c),
      }),
    });
    const user = userEvent.setup();
    const preview = await uploadFile(user);
    const sent = calls.find((c) => c.path === "/excel/upload")!;
    expect(sent.body).toBeInstanceOf(FormData);
    expect((sent.body as FormData).get("file")).toBeInstanceOf(File);

    const changes = within(preview.getByRole("region", { name: "Changes" }));
    expect(changes.getByText("Recruiter Replied")).toBeInTheDocument();
    const notUsed = within(preview.getByRole("region", { name: "Not used" }));
    expect(notUsed.getByText(/is not a date/)).toBeInTheDocument();
    expect(notUsed.getByText(/kept by the app/)).toBeInTheDocument();

    const apply = preview.getByRole("button", { name: "Apply" });
    expect(apply).toBeDisabled();
    expect(preview.getByText("Choose a value for each conflict first.")).toBeInTheDocument();
    await user.click(preview.getByRole("radio", { name: "Your file" }));
    expect(apply).toBeEnabled();
    await user.click(apply);

    expect(calls.find((c) => c.path === "/excel/imports/run1/apply")?.body).toEqual({ resolutions: { c2: "file" } });
    expect(await screen.findByText("Import finished")).toBeInTheDocument();
    expect(screen.getByText(/2 values saved/)).toBeInTheDocument();
  });

  it("cancels a preview without saving", async () => {
    const calls = mockApi({
      "GET /excel/status": STATUS,
      "GET /excel/sync-runs": [],
      "POST /excel/upload": () => reply(201, { run: RUN, changes: [change({})] }),
      "POST /excel/imports/run1/cancel": () => ({
        run: { ...RUN, status: "failed", error: "Cancelled by you; nothing was changed." }, changes: [change({})],
      }),
    });
    const user = userEvent.setup();
    const preview = await uploadFile(user);
    await user.click(preview.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByText("Cancelled by you; nothing was changed.")).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/apply"))).toBe(false);
  });

  it("shows why a file was refused", async () => {
    mockApi({
      "GET /excel/status": STATUS,
      "GET /excel/sync-runs": [],
      "POST /excel/upload": () => reply(422, { detail: "This is not an .xlsx file (save it as Excel Workbook)" }),
    });
    const user = userEvent.setup();
    renderApp("/excel");
    await user.upload(await screen.findByLabelText("Excel file (.xlsx)"), new File(["x"], "notes.xlsx"));
    await user.click(screen.getByRole("button", { name: "Upload and preview" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not an .xlsx file");
  });
});
