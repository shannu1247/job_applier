import { type FormEvent, useState } from "react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select, Textarea } from "@/components/ui/form";
import { METHOD_LABEL, STATUS_LABEL } from "@/lib/analytics";
import { errorMessage } from "@/lib/api";
import {
  type AppFilters,
  type Application,
  OUTCOMES,
  type Outcome,
  useApplications,
  useEvents,
  useUpdateOutcome,
} from "@/lib/applications";
import { cn } from "@/lib/utils";

const day = (iso: string | null) => (iso ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString() : "");

const ATTEMPT: Record<string, string> = {
  failed: "Last attempt failed",
  needs_check: "Check needed",
  unconfirmed: "Not confirmed",
  in_progress: "In progress",
};

function OutcomeEditor({ app, onClose }: { app: Application; onClose: () => void }) {
  const update = useUpdateOutcome();
  const events = useEvents(app.id);
  const o = app.outcome;
  const [outcome, setOutcome] = useState<Outcome>(o.outcome);
  const [response, setResponse] = useState(o.recruiter_response ?? "");
  const [interview, setInterview] = useState(o.interview_date ?? "");
  const [assessment, setAssessment] = useState(o.assessment_details ?? "");
  const [notes, setNotes] = useState(o.notes ?? "");

  function save(e: FormEvent) {
    e.preventDefault();
    const changes: Record<string, unknown> = {};
    if (outcome !== o.outcome) changes.outcome = outcome;
    if (response !== (o.recruiter_response ?? "")) changes.recruiter_response = response || null;
    if (interview !== (o.interview_date ?? "")) changes.interview_date = interview || null;
    if (assessment !== (o.assessment_details ?? "")) changes.assessment_details = assessment || null;
    if (notes !== (o.notes ?? "")) changes.notes = notes || null;
    if (Object.keys(changes).length === 0) return onClose();
    update.mutate({ id: app.id, changes }, { onSuccess: onClose });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {app.job.title} at {app.job.company_name} <span className="font-mono text-sm text-muted-foreground">{app.public_id}</span>
        </CardTitle>
        <CardDescription>
          {METHOD_LABEL[app.method]} · {app.email_sent ? `email sent ${day(app.email_sent_at)}` : app.submitted ? `submitted ${day(app.submitted_at)}${app.submission_confirmation === "user_confirmed" ? " (confirmed by you)" : ""}` : "not sent yet"}
          {app.resume_filename && ` · resume ${app.resume_filename}`}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {app.attempt_error && <Alert>{app.attempt_error}</Alert>}
        <form onSubmit={save} aria-label="Outcome" className="grid gap-4 sm:grid-cols-2">
          <FormField id="o-outcome" label="Outcome">
            <Select id="o-outcome" value={outcome} onChange={(e) => setOutcome(e.target.value as Outcome)}>
              {OUTCOMES.map((x) => (
                <option key={x.value} value={x.value}>
                  {x.label}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="o-interview" label="Interview date">
            <Input id="o-interview" type="date" value={interview} onChange={(e) => setInterview(e.target.value)} />
          </FormField>
          <FormField id="o-response" label="Recruiter response" className="sm:col-span-2">
            <Textarea id="o-response" rows={2} value={response} onChange={(e) => setResponse(e.target.value)} />
          </FormField>
          <FormField id="o-assessment" label="Assessment details" className="sm:col-span-2">
            <Textarea id="o-assessment" rows={2} value={assessment} onChange={(e) => setAssessment(e.target.value)} />
          </FormField>
          <FormField id="o-notes" label="Notes" className="sm:col-span-2">
            <Textarea id="o-notes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </FormField>
          {update.error && <Alert className="sm:col-span-2">{errorMessage(update.error)}</Alert>}
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save"}
            </Button>
            <Button type="button" variant="ghost" onClick={onClose}>
              Close
            </Button>
          </div>
        </form>
        {!!events.data?.length && (
          <details className="text-sm">
            <summary className="cursor-pointer text-xs text-muted-foreground">History ({events.data.length})</summary>
            <ul aria-label="History" className="mt-2 flex flex-col gap-1">
              {events.data.map((ev) => (
                <li key={ev.id} className="text-xs">
                  <span className="text-muted-foreground">{new Date(ev.created_at).toLocaleString()}</span> ·{" "}
                  {ev.type.replaceAll("_", " ")} <span className="text-muted-foreground">({ev.actor === "user" ? "you" : ev.actor})</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}

export function ApplicationsPage() {
  const [filters, setFilters] = useState<AppFilters>({ q: "", status: "", method: "" });
  const [selected, setSelected] = useState<string | null>(null);
  const list = useApplications(filters);
  const app = list.data?.items.find((a) => a.id === selected);
  const set = (k: keyof AppFilters) => (v: string) => setFilters((f) => ({ ...f, [k]: v }));

  return (
    <>
      <PageHeader title="Application Tracker" description="Every application and its status. You set the outcome; the app records what it sent." />
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-end gap-3" aria-label="Filters" role="group">
          <FormField id="f-q" label="Search">
            <Input id="f-q" placeholder="Company or role" value={filters.q} onChange={(e) => set("q")(e.target.value)} />
          </FormField>
          <FormField id="f-status" label="Status">
            <Select id="f-status" value={filters.status} onChange={(e) => set("status")(e.target.value)}>
              <option value="">All</option>
              {Object.entries(STATUS_LABEL).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="f-method" label="Method">
            <Select id="f-method" value={filters.method} onChange={(e) => set("method")(e.target.value)}>
              <option value="">All</option>
              <option value="cold_email">Cold email</option>
              <option value="website">Website</option>
            </Select>
          </FormField>
        </div>
        {app && <OutcomeEditor key={`${app.id}-${app.updated_at}`} app={app} onClose={() => setSelected(null)} />}
        {list.isError && <Alert>{errorMessage(list.error)}</Alert>}
        {list.data && list.data.items.length === 0 && (
          <p className="text-sm text-muted-foreground">No applications match. Applications appear here when you write an email or start a website application.</p>
        )}
        {!!list.data?.items.length && (
          <div className="overflow-x-auto rounded-md border bg-card">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Applications</caption>
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  <th className="p-2">ID</th>
                  <th className="p-2">Company</th>
                  <th className="p-2">Role</th>
                  <th className="p-2">Method</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Applied</th>
                  <th className="p-2">Match</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((a) => (
                  <tr key={a.id} className={cn("cursor-pointer border-t hover:bg-muted/40", selected === a.id && "bg-accent")}
                    onClick={() => setSelected(a.id)}>
                    <td className="p-2 font-mono text-xs">
                      <button type="button" className="underline" onClick={() => setSelected(a.id)}>
                        {a.public_id}
                      </button>
                    </td>
                    <td className="p-2">{a.job.company_name}</td>
                    <td className="p-2">{a.job.title}</td>
                    <td className="p-2">{METHOD_LABEL[a.method]}</td>
                    <td className="p-2">
                      <span className="flex flex-wrap gap-1">
                        <Badge variant={["rejected", "no_response"].includes(a.display_status) ? "muted" : a.display_status === "selected" ? "success" : "default"}>
                          {STATUS_LABEL[a.display_status] ?? a.display_status}
                        </Badge>
                        {ATTEMPT[a.attempt_status] && <Badge variant="destructive">{ATTEMPT[a.attempt_status]}</Badge>}
                      </span>
                    </td>
                    <td className="p-2">{day(a.date_applied)}</td>
                    <td className="p-2 tabular-nums">{a.match_score ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="p-2 text-xs text-muted-foreground">{list.data.total} application{list.data.total === 1 ? "" : "s"}</p>
          </div>
        )}
      </div>
    </>
  );
}
