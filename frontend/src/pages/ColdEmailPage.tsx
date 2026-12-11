import { Mail, PenLine } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router";

import { DraftEditor } from "@/components/emails/DraftEditor";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { type EmailDraft, type EmailStyle, STATUS_INFO, STYLE_INFO, useCreateDraft, useEmails } from "@/lib/emails";
import { useJobs } from "@/lib/jobs";
import { useResumes } from "@/lib/resumes";
import { cn } from "@/lib/utils";

function NewDraftForm({ jobId, setJobId, onCreated }: {
  jobId: string;
  setJobId: (id: string) => void;
  onCreated: (d: EmailDraft) => void;
}) {
  const jobs = useJobs("");
  const resumes = useResumes();
  const create = useCreateDraft();
  const job = jobs.data?.items.find((j) => j.id === jobId);
  const [to, setTo] = useState<string | null>(null); // null = use the job's recruiter email
  const [style, setStyle] = useState<EmailStyle>("natural");
  const [resumeId, setResumeId] = useState<string>("");

  const recipient = to ?? job?.recruiter_email ?? "";
  const defaultResume = resumes.data?.find((r) => r.is_default);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!jobId || !recipient.trim()) return;
    create.mutate(
      { job_id: jobId, to_email: recipient.trim(), style, ...(resumeId && { resume_id: resumeId }) },
      { onSuccess: (d) => d && onCreated(d) },
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Write a cold email</CardTitle>
        <CardDescription>
          The AI may only use facts from the resume you attach (or your profile) and the job post. Every draft is
          checked for length, banned phrases and made-up facts.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" aria-label="New draft">
          <FormField id="draft-job" label="Job">
            <Select id="draft-job" value={jobId} onChange={(e) => { setJobId(e.target.value); setTo(null); create.reset(); }}>
              <option value="">Choose a saved job…</option>
              {jobs.data?.items.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.title} at {j.company_name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="draft-to" label="Send to" hint={job && !job.recruiter_email ? "The post has no email; add one." : undefined}>
            <Input id="draft-to" type="email" value={recipient} maxLength={320} placeholder="recruiter@company.com"
              onChange={(e) => setTo(e.target.value)} />
          </FormField>
          <FormField id="draft-resume" label="Resume to attach">
            <Select id="draft-resume" value={resumeId} onChange={(e) => setResumeId(e.target.value)}>
              <option value="">
                {defaultResume ? `Default: ${defaultResume.label}` : "No resume (use my profile)"}
              </option>
              {resumes.data?.filter((r) => !r.is_default).map((r) => (
                <option key={r.id} value={r.id}>{r.label}</option>
              ))}
            </Select>
          </FormField>
          <fieldset className="flex flex-col gap-1.5">
            <legend className="mb-1.5 text-sm font-medium">Style</legend>
            <div className="flex flex-wrap gap-2">
              {(Object.keys(STYLE_INFO) as EmailStyle[]).map((s) => (
                <label key={s} title={STYLE_INFO[s].hint}
                  className={cn("cursor-pointer rounded-md border px-3 py-1.5 text-sm", style === s && "border-primary bg-primary/10")}>
                  <input type="radio" name="style" value={s} checked={style === s} onChange={() => setStyle(s)} className="sr-only" />
                  {STYLE_INFO[s].label}
                </label>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{STYLE_INFO[style].hint}</p>
          </fieldset>
          <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
            <Button type="submit" disabled={!jobId || !recipient.trim() || create.isPending}>
              <PenLine />
              {create.isPending ? "Writing…" : "Write draft"}
            </Button>
            {create.isPending && <span className="text-sm text-muted-foreground">Two AI passes plus checks: about 5–30 seconds.</span>}
          </div>
        </form>
        {create.error && <Alert className="mt-3">{errorMessage(create.error)}</Alert>}
      </CardContent>
    </Card>
  );
}

function DraftList({ jobId, selected, onSelect }: { jobId: string; selected: string | null; onSelect: (id: string) => void }) {
  const emails = useEmails(jobId || null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{jobId ? "Emails for this job" : "All emails"}</CardTitle>
      </CardHeader>
      <CardContent>
        {emails.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
        {emails.isError && <Alert>{errorMessage(emails.error)}</Alert>}
        {emails.data?.length === 0 && <p className="text-sm text-muted-foreground">No drafts yet.</p>}
        {emails.data && emails.data.length > 0 && (
          <ul className="flex flex-col gap-2">
            {emails.data.map((d) => {
              const failed = d.checks.filter((c) => !c.ok).length;
              return (
                <li key={d.id}>
                  <button type="button" onClick={() => onSelect(d.id)} aria-current={selected === d.id}
                    className={cn("flex w-full flex-wrap items-center gap-2 rounded-lg border p-3 text-left text-sm hover:bg-muted",
                      selected === d.id && "border-primary")}>
                    <Mail className="size-4 text-muted-foreground" />
                    <span className="font-medium">{d.subject}</span>
                    <span className="text-muted-foreground">
                      {d.job_title} at {d.company_name} · to {d.to_email} · {d.word_count} words
                    </span>
                    <span className="ml-auto flex gap-1">
                      <Badge variant={STATUS_INFO[d.status].variant}>{STATUS_INFO[d.status].label}</Badge>
                      {failed === 0 ? <Badge variant="success">checks ok</Badge> : <Badge variant="destructive">{failed} check{failed > 1 ? "s" : ""} failed</Badge>}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export function ColdEmailPage() {
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job") ?? "";
  const [selected, setSelected] = useState<string | null>(null);
  const emails = useEmails(jobId || null);
  const draft = emails.data?.find((d) => d.id === selected);

  const setJobId = (id: string) => {
    setParams(id ? { job: id } : {}, { replace: true });
    setSelected(null);
  };

  return (
    <>
      <PageHeader
        title="Cold Email Generator"
        description="Short, personal emails built only from your real facts. You review, edit and approve every one before it is sent."
      />
      <div className="flex flex-col gap-6">
        <NewDraftForm jobId={jobId} setJobId={setJobId} onCreated={(d) => setSelected(d.id)} />
        {draft && <DraftEditor key={`${draft.id}-${draft.updated_at}`} draft={draft} onDeleted={() => setSelected(null)} />}
        <DraftList jobId={jobId} selected={selected} onSelect={setSelected} />
      </div>
    </>
  );
}
