import { ChevronDown, ChevronUp, ExternalLink, Mail, Search, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";

import { AnalysisReview } from "@/components/jobs/AnalysisReview";
import { MatchPanel, scoreVariant } from "@/components/jobs/MatchPanel";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { type Job, JOB_TYPE_LABELS, useAnalyzeJob, useDeleteJob, useJobs } from "@/lib/jobs";

const MIN_TEXT = 50;
const MAX_TEXT = 50_000;

function SavedJobRow({ job, open, onToggle }: { job: Job; open: boolean; onToggle: () => void }) {
  const remove = useDeleteJob();
  const [confirm, setConfirm] = useState(false);
  return (
    <li className="rounded-lg border p-3" aria-label={`Job ${job.title} at ${job.company_name}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{job.title}</span>
            <span className="text-muted-foreground">at {job.company_name}</span>
            {job.job_type !== "unknown" && <Badge variant="muted">{JOB_TYPE_LABELS[job.job_type]}</Badge>}
            {job.match_score !== null && (
              <Badge variant={scoreVariant(job.match_score)} aria-label={`Match score ${job.match_score}`}>
                {job.match_score} / 100
              </Badge>
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            {job.location ? `${job.location} · ` : ""}saved {new Date(job.created_at).toLocaleDateString()}
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant={open ? "secondary" : "default"} aria-expanded={open} onClick={onToggle}>
            {open ? <ChevronUp /> : <ChevronDown />}
            Match
          </Button>
          <Button size="sm" variant="outline" asChild>
            <Link to={`/cold-email?job=${job.id}`}>
              <Mail />
              Write email
            </Link>
          </Button>
          {job.application_url && (
            <Button size="sm" variant="outline" asChild>
              <a href={job.application_url} target="_blank" rel="noreferrer noopener">
                <ExternalLink />
                Open
              </a>
            </Button>
          )}
          {confirm ? (
            <>
              <Button size="sm" variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate(job.id)}>
                Yes, delete
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>
                Keep
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirm(true)}>
              Delete
            </Button>
          )}
        </div>
      </div>
      {remove.error && <Alert className="mt-2">{errorMessage(remove.error)}</Alert>}
      {open && (
        <div className="mt-3 border-t pt-3">
          <MatchPanel jobId={job.id} />
        </div>
      )}
    </li>
  );
}

function SavedJobs({ openId, setOpenId }: { openId: string | null; setOpenId: (id: string | null) => void }) {
  const [q, setQ] = useState("");
  const jobs = useJobs(q);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Saved jobs</CardTitle>
        <CardDescription>
          Press “Match” to see how well each of your resumes fits a job, and why. Scoring uses fixed rules, not AI.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="relative max-w-sm">
          <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
          <Input aria-label="Search saved jobs" placeholder="Search company or title" value={q}
            maxLength={100} onChange={(e) => setQ(e.target.value)} className="pl-8" />
        </div>
        {jobs.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
        {jobs.isError && <Alert>{errorMessage(jobs.error)}</Alert>}
        {jobs.data?.items.length === 0 && (
          <p className="text-sm text-muted-foreground">{q.trim() ? "No saved job matches." : "No saved jobs yet."}</p>
        )}
        {jobs.data && jobs.data.items.length > 0 && (
          <ul className="flex flex-col gap-2">
            {jobs.data.items.map((j) => (
              <SavedJobRow
                key={j.id}
                job={j}
                open={openId === j.id}
                onToggle={() => setOpenId(openId === j.id ? null : j.id)}
              />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export function AnalyzerPage() {
  const analyze = useAnalyzeJob();
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  const trimmed = text.trim();
  const tooShort = trimmed.length > 0 && trimmed.length < MIN_TEXT;
  const canAnalyze = (trimmed.length >= MIN_TEXT || url.trim().length > 0) && !tooShort && !analyze.isPending;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!canAnalyze) return;
    setSaved(null);
    analyze.mutate({ ...(trimmed && { text: trimmed }), ...(url.trim() && { url: url.trim() }) });
  }

  return (
    <>
      <PageHeader
        title="Job Analyzer"
        description="Paste a job post. The AI reads out the role, skills and contact details; you check them and save the job."
      />
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Job post</CardTitle>
            <CardDescription>
              Paste the full text, or give a link to the posting. For LinkedIn, paste the text: links there cannot be read.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={submit} className="flex flex-col gap-4" aria-label="Analyze job">
              <FormField
                id="jd-text"
                label="Job description"
                hint={tooShort ? `Paste at least ${MIN_TEXT} characters.` : `${trimmed.length.toLocaleString()} / ${MAX_TEXT.toLocaleString()} characters`}
              >
                <Textarea id="jd-text" rows={10} value={text} maxLength={MAX_TEXT} aria-invalid={tooShort}
                  placeholder="Paste the job post here…" onChange={(e) => setText(e.target.value)} />
              </FormField>
              <FormField id="jd-url" label="Link to the posting (optional)"
                hint="With pasted text, the link is only saved as the apply link.">
                <Input id="jd-url" type="url" value={url} maxLength={2000} placeholder="https://…"
                  onChange={(e) => setUrl(e.target.value)} />
              </FormField>
              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={!canAnalyze}>
                  <Sparkles />
                  {analyze.isPending ? "Reading the post…" : "Analyze"}
                </Button>
                {analyze.isPending && <span className="text-sm text-muted-foreground">This usually takes 2–15 seconds.</span>}
              </div>
            </form>
            {analyze.error && <Alert className="mt-3">{errorMessage(analyze.error)}</Alert>}
            {saved && <Alert variant="success" className="mt-3">Saved: {saved}.</Alert>}
          </CardContent>
        </Card>

        {analyze.data && (
          <AnalysisReview
            key={analyze.submittedAt}
            result={analyze.data}
            onSaved={(job) => {
              setSaved(`${job.title} at ${job.company_name}`);
              setOpenId(job.id); // show its match right away
              setText("");
              setUrl("");
              analyze.reset();
            }}
            onDiscard={() => analyze.reset()}
          />
        )}

        <SavedJobs openId={openId} setOpenId={setOpenId} />
      </div>
    </>
  );
}
