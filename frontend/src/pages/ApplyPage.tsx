import { CheckCircle2, ExternalLink, Play, RefreshCw, Send, Sparkles, X } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import {
  type AnswerSuggestion,
  type FormField as Field,
  NEEDS_YOUR_CHECK,
  RUN_STATUS,
  type Run,
  SOURCE_INFO,
  screenshotUrl,
  useApproveSubmit,
  useCancelRun,
  useConfirmSubmitted,
  useHelperStatus,
  useNotSubmitted,
  useRun,
  useRuns,
  useStartRun,
  useUpdateFields,
  useWriteAnswer,
} from "@/lib/automation";
import { useJobs } from "@/lib/jobs";
import { useResumes } from "@/lib/resumes";
import { cn } from "@/lib/utils";

const when = (iso: string) => new Date(iso).toLocaleString();

function HelperCard() {
  const helper = useHelperStatus();
  const h = helper.data;
  if (!h) return helper.isError ? <Alert>{errorMessage(helper.error)}</Alert> : null;
  if (h.reachable)
    return (
      <Alert variant="success">
        Browser helper is running{h.headless ? " (hidden window mode)" : ": the browser window will open on this computer"}.
      </Alert>
    );
  return (
    <Alert>
      <p className="font-medium">The browser helper is not running.</p>
      <p>{h.detail}</p>
      <Button size="sm" variant="outline" className="mt-2" onClick={() => helper.refetch()}>
        <RefreshCw /> Check again
      </Button>
    </Alert>
  );
}

function StartForm({ onStarted }: { onStarted: (r: Run) => void }) {
  const jobs = useJobs("");
  const resumes = useResumes();
  const start = useStartRun();
  const [jobId, setJobId] = useState("");
  const [url, setUrl] = useState("");
  const [resumeId, setResumeId] = useState("");
  const job = jobs.data?.items.find((j) => j.id === jobId);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!jobId) return;
    start.mutate(
      { job_id: jobId, ...(url.trim() && { url: url.trim() }), ...(resumeId && { resume_id: resumeId }) },
      { onSuccess: onStarted },
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Fill an application form</CardTitle>
        <CardDescription>
          The app opens the job's application page in a browser on this computer and fills what it knows from your
          profile and resume. You review every field. Nothing is submitted until you approve, and submit is pressed only
          once. LinkedIn and Workday are never filled automatically; CAPTCHAs and logins are left to you.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" aria-label="Start application">
          <FormField id="apply-job" label="Job">
            <Select id="apply-job" value={jobId} onChange={(e) => { setJobId(e.target.value); setUrl(""); start.reset(); }}>
              <option value="">Choose a saved job…</option>
              {jobs.data?.items.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.title} at {j.company_name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="apply-resume" label="Resume to upload">
            <Select id="apply-resume" value={resumeId} onChange={(e) => setResumeId(e.target.value)}>
              <option value="">Default resume</option>
              {resumes.data?.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                  {r.is_default ? " (default)" : ""}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField
            id="apply-url"
            label="Application page"
            className="sm:col-span-2"
            hint={job?.application_url ? `Leave empty to use ${job.application_url}` : "This job has no link saved; paste one."}
          >
            <Input id="apply-url" type="url" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
          </FormField>
          {start.error && <Alert className="sm:col-span-2">{errorMessage(start.error)}</Alert>}
          <div className="sm:col-span-2">
            <Button type="submit" disabled={!jobId || start.isPending}>
              <Play /> {start.isPending ? "Opening and filling… (up to a minute)" : "Open and fill"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function FieldInput({ f, value, onChange, disabled }: {
  f: Field;
  value: string;
  onChange: (v: string) => void;
  disabled: boolean;
}) {
  const id = `field-${f.id}`;
  if (f.type === "file")
    return <span className="text-sm">{f.filled ? "Resume attached" : "No file attached"}</span>;
  if (f.options.length > 0)
    return (
      <Select id={id} aria-label={f.label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        <option value="">—</option>
        {f.options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </Select>
    );
  if (f.type === "textarea" || f.ai_writable)
    return (
      <Textarea id={id} aria-label={f.label} rows={f.type === "textarea" ? 5 : 3} value={value} disabled={disabled}
        onChange={(e) => onChange(e.target.value)} />
    );
  return <Input id={id} aria-label={f.label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
}

function WriteWithAI({ run, f, onAnswer }: { run: Run; f: Field; onAnswer: (text: string) => void }) {
  const write = useWriteAnswer();
  const [result, setResult] = useState<AnswerSuggestion | null>(null);
  function go() {
    write.mutate(
      { id: run.id, fieldId: f.id },
      {
        onSuccess: (r) => {
          setResult(r);
          if (r.answer) onAnswer(r.answer);
        },
      },
    );
  }
  const failed = result?.checks.filter((c) => !c.ok) ?? [];
  return (
    <div className="mt-2 flex flex-col gap-1">
      <Button type="button" variant="outline" size="sm" className="self-start" disabled={write.isPending} onClick={go}
        aria-label={`Write ${f.label} with AI`}>
        <Sparkles /> {write.isPending ? "Writing…" : result?.answer ? "Write again" : "Write with AI"}
      </Button>
      {write.error && <p className="text-xs text-destructive">{errorMessage(write.error)}</p>}
      {result && (
        <p className={cn("text-xs", failed.length || !result.answer ? "text-destructive" : "text-muted-foreground")}>
          {result.note}
        </p>
      )}
    </div>
  );
}

function Review({ run }: { run: Run }) {
  const update = useUpdateFields();
  const approve = useApproveSubmit();
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [checked, setChecked] = useState(false);
  const editable = run.status === "awaiting_approval";
  const missing = run.fields.filter((f) => f.required && !f.filled && edits[f.id] === undefined);
  const dirty = Object.keys(edits).length > 0;

  useEffect(() => setEdits({}), [run.id]);

  function save() {
    update.mutate({ id: run.id, values: edits }, { onSuccess: () => setEdits({}) });
  }

  return (
    <section aria-label="Form review" className="flex flex-col gap-3">
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full text-left text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              <th className="p-2">Field</th>
              <th className="p-2">Value</th>
              <th className="p-2">Where it came from</th>
            </tr>
          </thead>
          <tbody>
            {run.fields.map((f) => (
              <tr key={f.id} className="border-t align-top">
                <td className="p-2">
                  {f.label}
                  {f.required && <span className="text-destructive"> *</span>}
                </td>
                <td className="min-w-56 p-2">
                  <FieldInput
                    f={f}
                    value={edits[f.id] ?? f.value}
                    disabled={!editable}
                    onChange={(v) => setEdits((e) => ({ ...e, [f.id]: v }))}
                  />
                </td>
                <td className="p-2">
                  <Badge variant={f.source === "needs_you" || f.source === "sensitive" ? "destructive" : "muted"}>
                    {SOURCE_INFO[f.source] ?? f.source}
                  </Badge>
                  {f.note && <p className="mt-1 text-xs text-muted-foreground">{f.note}</p>}
                  {editable && f.ai_writable && (
                    <WriteWithAI run={run} f={f} onAnswer={(text) => setEdits((e) => ({ ...e, [f.id]: text }))} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {update.error && <Alert>{errorMessage(update.error)}</Alert>}
      {approve.error && <Alert>{errorMessage(approve.error)}</Alert>}
      {editable && (
        <div className="flex flex-col gap-3">
          {dirty && (
            <Button variant="outline" className="self-start" disabled={update.isPending} onClick={save}>
              {update.isPending ? "Typing into the page…" : "Save my changes to the page"}
            </Button>
          )}
          {missing.length > 0 && (
            <p className="text-sm text-destructive">
              Still needed: {missing.map((f) => f.label).join(", ")}
            </p>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
            I checked every field here and in the browser window
          </label>
          <Button
            className="self-start"
            disabled={!checked || dirty || missing.length > 0 || approve.isPending}
            onClick={() => approve.mutate(run.id)}
          >
            <Send /> {approve.isPending ? "Submitting…" : "Approve and submit"}
          </Button>
        </div>
      )}
    </section>
  );
}

function RunPanel({ runId, onClose }: { runId: string; onClose: () => void }) {
  const q = useRun(runId);
  const confirm = useConfirmSubmitted();
  const notSubmitted = useNotSubmitted();
  const cancel = useCancelRun();
  const run = q.data;
  if (!run) return q.isError ? <Alert>{errorMessage(q.error)}</Alert> : <p className="text-sm">Loading…</p>;
  const info = RUN_STATUS[run.status];
  const canCancel = ["started", "filling", "awaiting_approval", "blocked_captcha", "blocked_login", "manual"].includes(run.status);
  const ask = NEEDS_YOUR_CHECK.includes(run.status) && !run.submitted;
  const err = confirm.error ?? notSubmitted.error ?? cancel.error;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {run.title ?? "Application"}
          {run.company && <span className="text-muted-foreground"> at {run.company}</span>}
          <Badge variant={info.tone}>{info.label}</Badge>
        </CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-2">
          {run.app_public_id && <span className="font-mono">{run.app_public_id}</span>}
          <a href={run.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 underline">
            {run.adapter && run.adapter !== "manual" ? `${run.adapter} page` : "Application page"} <ExternalLink className="size-3" />
          </a>
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {run.message && (
          <Alert variant={run.status === "submitted" ? "success" : info.tone === "destructive" ? "error" : "info"}>
            {run.message}
          </Alert>
        )}
        {run.error && run.status !== "submitted" && (
          <pre className="whitespace-pre-wrap rounded-md bg-muted p-2 text-xs">{run.error}</pre>
        )}
        {run.evidence && (
          <p className="text-sm">
            <CheckCircle2 className="mr-1 inline size-4 text-success" />
            The site said: “{run.evidence}”
          </p>
        )}
        {run.fields.length > 0 && <Review run={run} />}
        {run.has_screenshot && (
          <figure className="flex flex-col gap-1">
            <img src={screenshotUrl(run)} alt="Screenshot of the application page" className="max-h-96 self-start rounded-md border object-contain" />
            <figcaption className="text-xs text-muted-foreground">What the browser showed last.</figcaption>
          </figure>
        )}
        {ask && (
          <div className="flex flex-col gap-2 rounded-md border p-3">
            <p className="text-sm font-medium">Did the application go through? Check the browser window or your email.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={confirm.isPending} onClick={() => confirm.mutate(run.id)}>
                <CheckCircle2 /> Yes, it was submitted
              </Button>
              <Button size="sm" variant="outline" disabled={notSubmitted.isPending} onClick={() => notSubmitted.mutate(run.id)}>
                No, it was not
              </Button>
            </div>
          </div>
        )}
        {err && <Alert>{errorMessage(err)}</Alert>}
        <div className="flex flex-wrap gap-2">
          {canCancel && (
            <Button variant="outline" size="sm" disabled={cancel.isPending} onClick={() => cancel.mutate(run.id)}>
              <X /> Cancel and close the browser
            </Button>
          )}
          {run.status === "awaiting_approval" && (
            <Button variant="ghost" size="sm" disabled={q.isFetching} onClick={() => q.refetch()}>
              <RefreshCw /> Re-read the page
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={onClose}>
            Hide
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function RecentRuns({ current, onOpen }: { current: string | null; onOpen: (id: string) => void }) {
  const runs = useRuns();
  if (!runs.data?.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent</CardTitle>
      </CardHeader>
      <CardContent>
        <ul aria-label="Recent applications" className="flex flex-col divide-y">
          {runs.data.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => onOpen(r.id)}
                className={cn("flex w-full flex-wrap items-center gap-2 py-2 text-left text-sm hover:bg-muted/50", current === r.id && "font-medium")}
              >
                <span>
                  {r.title ?? "Application"} {r.company && `at ${r.company}`}
                </span>
                <Badge variant={RUN_STATUS[r.status].tone}>{RUN_STATUS[r.status].label}</Badge>
                <span className="ml-auto text-xs text-muted-foreground">{when(r.created_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export function ApplyPage() {
  const [runId, setRunId] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Job Application Automation"
        description="Fill application forms for review before you submit."
      />
      <HelperCard />
      <StartForm onStarted={(r) => setRunId(r.id)} />
      {runId && <RunPanel runId={runId} onClose={() => setRunId(null)} />}
      <RecentRuns current={runId} onOpen={setRunId} />
    </div>
  );
}
