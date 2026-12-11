import { CheckCircle2, Download, RefreshCw, Upload } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import {
  DOWNLOAD_URL,
  type ImportChange,
  type ImportResult,
  useApplyImport,
  useCancelImport,
  useExcelStatus,
  useRebuild,
  useSyncRuns,
  useUploadTracker,
} from "@/lib/excel";
import { cn } from "@/lib/utils";

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "");
const show = (v: string | null) => (v ? v : <span className="text-muted-foreground">empty</span>);

function TrackerCard() {
  const status = useExcelStatus();
  const rebuild = useRebuild();
  const s = status.data;
  const last = s?.last_export;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Job_Application_Tracker.xlsx</CardTitle>
        <CardDescription>
          Every email you sent and every application you submitted, one row each. The file is rebuilt from the app
          each time you download it, so it is never out of date.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {status.isError && <Alert>{errorMessage(status.error)}</Alert>}
        {s && (
          <p className="text-sm">
            <strong>{s.rows}</strong> application{s.rows === 1 ? "" : "s"} in the file. You may edit only the green
            columns: {s.editable_columns.join(", ")}. Then upload the file below.
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button asChild>
            <a href={DOWNLOAD_URL} download>
              <Download /> Download
            </a>
          </Button>
          <Button variant="outline" disabled={rebuild.isPending} onClick={() => rebuild.mutate()}>
            <RefreshCw /> {rebuild.isPending ? "Rebuilding…" : "Rebuild now"}
          </Button>
          {last && (
            <span className="text-xs text-muted-foreground">
              Last saved {when(last.finished_at ?? last.created_at)} ·{" "}
              {last.status === "success" ? "OK" : "not saved"}
            </span>
          )}
        </div>
        {last?.status === "failed" && last.error && <Alert>{last.error}</Alert>}
        {rebuild.error && <Alert>{errorMessage(rebuild.error)}</Alert>}
      </CardContent>
    </Card>
  );
}

function ChangeTable({ title, rows, children }: { title: string; rows: ImportChange[]; children?: (c: ImportChange) => React.ReactNode }) {
  if (rows.length === 0) return null;
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">
        {title} ({rows.length})
      </h3>
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full text-left text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              <th className="p-2">Row</th>
              <th className="p-2">Application</th>
              <th className="p-2">Column</th>
              <th className="p-2">In the app</th>
              <th className="p-2">In your file</th>
              <th className="p-2">{children ? "Keep" : "Note"}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id} className="border-t align-top">
                <td className="p-2">{c.row_number ?? ""}</td>
                <td className="p-2">
                  {c.app_public_id && <div className="font-mono text-xs">{c.app_public_id}</div>}
                  {c.company && <div>{c.company}{c.title && ` · ${c.title}`}</div>}
                </td>
                <td className="p-2">{c.field}</td>
                <td className="max-w-56 break-words p-2">{show(c.old_value)}</td>
                <td className="max-w-56 break-words p-2">{show(c.new_value)}</td>
                <td className="p-2">
                  {children ? children(c) : (
                    <span className={cn("text-xs", c.applied ? "text-success" : "text-muted-foreground")}>
                      {c.applied ? "Saved" : c.reason}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Preview({ result, onDone }: { result: ImportResult; onDone: () => void }) {
  const apply = useApplyImport();
  const cancel = useCancelImport();
  const [choices, setChoices] = useState<Record<string, "file" | "app">>({});
  const shown = apply.data ?? cancel.data ?? result;
  const done = shown.run.status !== "preview";
  const by = (k: ImportChange["kind"]) => shown.changes.filter((c) => c.kind === k);
  const changes = by("change");
  const conflicts = by("conflict");
  const notUsed = [...by("invalid"), ...by("ignored")];
  const open = conflicts.filter((c) => !choices[c.id]).length;
  const busy = apply.isPending || cancel.isPending;

  return (
    <Card role="region" aria-label="Import preview">
      <CardHeader>
        <CardTitle>{done ? "Import finished" : "Check the changes before saving"}</CardTitle>
        <CardDescription>
          {done
            ? shown.run.status === "success"
              ? `${shown.run.rows_changed} value${shown.run.rows_changed === 1 ? "" : "s"} saved. The tracker file was rebuilt.`
              : shown.run.error
            : "Nothing is saved until you press Apply."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        {!done && changes.length === 0 && conflicts.length === 0 && (
          <Alert variant="info">No edits found in your columns. Nothing to apply.</Alert>
        )}
        <ChangeTable title="Changes" rows={changes} />
        <ChangeTable title="Conflicts: changed in Excel and in the app" rows={conflicts}>
          {done
            ? (c) => <span className="text-xs">{c.resolution === "file" ? "Your file" : "The app"}{c.applied ? " · saved" : ""}</span>
            : (c) => (
                <div className="flex flex-col gap-1 text-xs" role="radiogroup" aria-label={`Keep for ${c.app_public_id} ${c.field}`}>
                  {(["file", "app"] as const).map((v) => (
                    <label key={v} className="flex items-center gap-1">
                      <input type="radio" name={`conflict-${c.id}`} checked={choices[c.id] === v}
                        onChange={() => setChoices({ ...choices, [c.id]: v })} />
                      {v === "file" ? "Your file" : "The app"}
                    </label>
                  ))}
                </div>
              )}
        </ChangeTable>
        <ChangeTable title="Not used" rows={notUsed} />

        {(apply.error || cancel.error) && <Alert>{errorMessage(apply.error ?? cancel.error)}</Alert>}
        <div className="flex flex-wrap gap-2">
          {!done && (
            <>
              <Button disabled={busy || open > 0 || changes.length + conflicts.length === 0}
                onClick={() => apply.mutate({ runId: result.run.id, resolutions: choices })}>
                <CheckCircle2 /> {apply.isPending ? "Saving…" : "Apply"}
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => cancel.mutate(result.run.id)}>
                Cancel
              </Button>
              {open > 0 && <span className="self-center text-sm text-muted-foreground">Choose a value for each conflict first.</span>}
            </>
          )}
          {done && <Button variant="outline" onClick={onDone}>Close</Button>}
        </div>
      </CardContent>
    </Card>
  );
}

function UploadCard({ onPreview }: { onPreview: (r: ImportResult) => void }) {
  const upload = useUploadTracker();
  const [file, setFile] = useState<File | null>(null);
  const input = useRef<HTMLInputElement>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(file, {
      onSuccess: (r) => {
        onPreview(r);
        setFile(null);
        if (input.current) input.current.value = "";
      },
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload your edited file</CardTitle>
        <CardDescription>
          Rows are matched by their hidden App ID, so sorting, filtering or adding your own columns is fine. Edits to
          other columns are listed but not saved.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3" aria-label="Upload tracker">
          <FormField id="tracker-file" label="Excel file (.xlsx)">
            <Input id="tracker-file" ref={input} type="file" className="h-auto py-1.5"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </FormField>
          <Button type="submit" disabled={!file || upload.isPending}>
            <Upload /> {upload.isPending ? "Reading…" : "Upload and preview"}
          </Button>
        </form>
        {upload.error && <Alert className="mt-3">{errorMessage(upload.error)}</Alert>}
      </CardContent>
    </Card>
  );
}

function History() {
  const runs = useSyncRuns();
  if (!runs.data?.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent activity</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-1 text-sm" aria-label="Recent activity">
          {runs.data.slice(0, 10).map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2">
              <span className="text-muted-foreground">{when(r.created_at)}</span>
              <span>{r.direction === "export" ? `Saved file (${r.rows_written} rows)` : `Upload (${r.rows_changed} changes)`}</span>
              <Badge variant={r.status === "success" ? "success" : r.status === "failed" ? "destructive" : "muted"}>
                {r.status === "preview" ? "waiting for Apply" : r.status === "success" ? "OK" : "not saved"}
              </Badge>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export function ExcelPage() {
  const [preview, setPreview] = useState<ImportResult | null>(null);
  return (
    <>
      <PageHeader title="Excel Job Tracker" description="Download the tracker, edit your outcomes in Excel, and upload it back." />
      <div className="flex flex-col gap-6">
        <TrackerCard />
        <UploadCard onPreview={setPreview} />
        {preview && <Preview key={preview.run.id} result={preview} onDone={() => setPreview(null)} />}
        <History />
      </div>
    </>
  );
}
