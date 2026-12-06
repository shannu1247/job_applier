import { Plus, Save, X } from "lucide-react";
import { type FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select } from "@/components/ui/form";
import { ApiError, errorMessage } from "@/lib/api";
import {
  type AnalyzeResult,
  JOB_TYPE_LABELS,
  type JobAnalysis,
  type JobType,
  useCreateJob,
  WORK_MODE_LABELS,
  type WorkMode,
} from "@/lib/jobs";

/** Same rule as the backend alias table, simplified: case and spacing only. */
const sameSkill = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

function SkillList({
  label,
  skills,
  onChange,
}: {
  label: string;
  skills: string[];
  onChange: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  const id = `add-${label.toLowerCase().replaceAll(" ", "-")}`;

  function add(e: FormEvent) {
    e.preventDefault();
    const name = draft.trim();
    if (name && !skills.some((s) => sameSkill(s, name))) onChange([...skills, name]);
    setDraft("");
  }

  return (
    <section aria-label={label} className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">
        {label} <span className="font-normal text-muted-foreground">({skills.length})</span>
      </h3>
      {skills.length === 0 ? (
        <p className="text-sm text-muted-foreground">None found.</p>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {skills.map((s) => (
            <li key={s}>
              <Badge variant="muted" className="gap-1 py-1 pr-1 text-foreground">
                {s}
                <button
                  type="button"
                  aria-label={`Remove ${s}`}
                  className="rounded-full p-0.5 hover:bg-background"
                  onClick={() => onChange(skills.filter((x) => x !== s))}
                >
                  <X className="size-3" />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="flex max-w-sm gap-2">
        <Input
          id={id}
          aria-label={`Add to ${label.toLowerCase()}`}
          placeholder="Add a skill"
          value={draft}
          maxLength={100}
          onChange={(e) => setDraft(e.target.value)}
          className="h-8"
        />
        <Button type="submit" size="sm" variant="outline" disabled={!draft.trim()}>
          <Plus />
          Add
        </Button>
      </form>
    </section>
  );
}

type Fields = {
  company_name: string;
  title: string;
  job_type: JobType;
  work_mode: WorkMode;
  location: string;
  application_url: string;
  recruiter_name: string;
  recruiter_email: string;
  min_years: string;
  education_req: string;
};

function initialFields(a: JobAnalysis): Fields {
  return {
    company_name: a.company_name ?? "",
    title: a.title ?? "",
    job_type: a.job_type,
    work_mode: a.work_mode,
    location: a.location ?? "",
    application_url: a.application_url ?? "",
    recruiter_name: a.recruiter_name ?? "",
    recruiter_email: a.recruiter_email ?? "",
    min_years: a.min_years === null ? "" : String(a.min_years),
    education_req: a.education_req ?? "",
  };
}

const orNull = (s: string) => (s.trim() ? s.trim() : null);

/**
 * Shows what the analyzer found. Everything can be corrected before saving;
 * nothing is stored until "Save job" is pressed.
 */
export function AnalysisReview({
  result,
  onSaved,
  onDiscard,
}: {
  result: AnalyzeResult;
  onSaved: (title: string) => void;
  onDiscard: () => void;
}) {
  const { analysis, duplicate } = result;
  const [f, setF] = useState<Fields>(() => initialFields(analysis));
  const [required, setRequired] = useState(analysis.required_skills);
  const [preferred, setPreferred] = useState(analysis.preferred_skills);
  const create = useCreateJob();

  const set = <K extends keyof Fields>(key: K) => (value: Fields[K]) => setF((prev) => ({ ...prev, [key]: value }));
  const years = f.min_years.trim() === "" ? null : Number(f.min_years);
  const yearsInvalid = years !== null && (Number.isNaN(years) || years < 0 || years > 50);
  const canSave = f.company_name.trim() && f.title.trim() && !yearsInvalid && !create.isPending;

  function save() {
    if (!canSave) return;
    const edited: JobAnalysis = {
      ...analysis,
      company_name: f.company_name.trim(),
      title: f.title.trim(),
      job_type: f.job_type,
      work_mode: f.work_mode,
      location: orNull(f.location),
      application_url: orNull(f.application_url),
      recruiter_name: orNull(f.recruiter_name),
      recruiter_email: orNull(f.recruiter_email),
      min_years: years,
      education_req: orNull(f.education_req),
      required_skills: required,
      // A skill moved to "required" by hand is not also kept as "preferred".
      preferred_skills: preferred.filter((p) => !required.some((r) => sameSkill(r, p))),
    };
    create.mutate(
      {
        company_name: edited.company_name!,
        title: edited.title!,
        job_type: edited.job_type,
        location: edited.location,
        application_url: edited.application_url,
        recruiter_name: edited.recruiter_name,
        recruiter_email: edited.recruiter_email,
        description: result.description,
        analysis: edited,
      },
      { onSuccess: (job) => onSaved(`${job.title} at ${job.company_name}`) },
    );
  }

  const conflict = create.error instanceof ApiError && create.error.status === 409;

  return (
    <Card role="region" aria-label="Analysis result">
      <CardHeader>
        <CardTitle>What the job asks for</CardTitle>
        <CardDescription>
          Check and correct anything below. Nothing is saved until you press “Save job”.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        {duplicate && (
          <Alert variant="info">
            You already saved this job on {new Date(duplicate.created_at).toLocaleDateString()}:{" "}
            <strong>
              {duplicate.title} at {duplicate.company_name}
            </strong>
            . Saving it again will be refused.
          </Alert>
        )}
        {analysis.warnings.length > 0 && (
          <ul className="flex flex-col gap-1 rounded-md border border-warning/30 bg-warning/10 px-3 py-2 text-sm" aria-label="Warnings">
            {analysis.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        )}
        {analysis.summary && <p className="text-sm">{analysis.summary}</p>}

        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="job-company" label="Company *">
            <Input id="job-company" value={f.company_name} maxLength={200} aria-invalid={!f.company_name.trim()}
              onChange={(e) => set("company_name")(e.target.value)} />
          </FormField>
          <FormField id="job-title" label="Job title *">
            <Input id="job-title" value={f.title} maxLength={200} aria-invalid={!f.title.trim()}
              onChange={(e) => set("title")(e.target.value)} />
          </FormField>
          <FormField id="job-type" label="Job type">
            <Select id="job-type" value={f.job_type} onChange={(e) => set("job_type")(e.target.value as JobType)}>
              {Object.entries(JOB_TYPE_LABELS).map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </Select>
          </FormField>
          <FormField id="job-mode" label="Work mode">
            <Select id="job-mode" value={f.work_mode} onChange={(e) => set("work_mode")(e.target.value as WorkMode)}>
              {Object.entries(WORK_MODE_LABELS).map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </Select>
          </FormField>
          <FormField id="job-location" label="Location">
            <Input id="job-location" value={f.location} maxLength={200} onChange={(e) => set("location")(e.target.value)} />
          </FormField>
          <FormField id="job-years" label="Minimum years of experience" hint={yearsInvalid ? "Use a number from 0 to 50." : undefined}>
            <Input id="job-years" inputMode="decimal" value={f.min_years} aria-invalid={yearsInvalid}
              onChange={(e) => set("min_years")(e.target.value)} />
          </FormField>
          <FormField id="job-education" label="Education" className="sm:col-span-2">
            <Input id="job-education" value={f.education_req} maxLength={300} onChange={(e) => set("education_req")(e.target.value)} />
          </FormField>
          <FormField id="job-url" label="Apply link" className="sm:col-span-2">
            <Input id="job-url" type="url" value={f.application_url} maxLength={2000} onChange={(e) => set("application_url")(e.target.value)} />
          </FormField>
          <FormField id="job-recruiter" label="Recruiter name">
            <Input id="job-recruiter" value={f.recruiter_name} maxLength={200} onChange={(e) => set("recruiter_name")(e.target.value)} />
          </FormField>
          <FormField id="job-email" label="Recruiter email" hint="Only taken from the post itself, never guessed.">
            <Input id="job-email" type="email" value={f.recruiter_email} maxLength={320} onChange={(e) => set("recruiter_email")(e.target.value)} />
          </FormField>
        </div>

        <SkillList label="Required skills" skills={required} onChange={setRequired} />
        <SkillList label="Nice-to-have skills" skills={preferred} onChange={setPreferred} />

        {(analysis.responsibilities.length > 0 || analysis.salary) && (
          <div className="grid gap-4 text-sm sm:grid-cols-[2fr_1fr]">
            {analysis.responsibilities.length > 0 && (
              <section>
                <h3 className="mb-1 font-medium">What you would do</h3>
                <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">
                  {analysis.responsibilities.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </section>
            )}
            {analysis.salary && (
              <section>
                <h3 className="mb-1 font-medium">Pay</h3>
                <p className="text-muted-foreground">{analysis.salary}</p>
              </section>
            )}
          </div>
        )}

        {create.error && (
          <Alert>
            {conflict ? "This job is already saved. " : ""}
            {errorMessage(create.error)}
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={save} disabled={!canSave}>
            <Save />
            {create.isPending ? "Saving…" : "Save job"}
          </Button>
          <Button variant="ghost" onClick={onDiscard}>
            Discard
          </Button>
          {analysis.model && (
            <span className="ml-auto text-xs text-muted-foreground">
              Read by {analysis.model} · {analysis.prompt_version}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
