import { RefreshCw, Trophy } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/form";
import { ApiError, errorMessage } from "@/lib/api";
import { type MatchResult, type SkillEvidence, useComputeMatch, useJobMatch } from "@/lib/jobs";
import { cn } from "@/lib/utils";

export function scoreVariant(score: number) {
  return score >= 75 ? "success" : score >= 50 ? "default" : "destructive";
}

const resultKey = (r: MatchResult) => r.resume_id ?? "profile";

function SkillChip({ e }: { e: SkillEvidence }) {
  const tone =
    e.credit === 1
      ? "border-success/30 bg-success/10 text-success"
      : e.credit > 0
        ? "border-warning/40 bg-warning/15"
        : "border-destructive/30 bg-destructive/10 text-destructive";
  const status = e.credit === 1 ? "shown" : e.credit > 0 ? "partly shown" : "missing";
  return (
    <li
      className={cn("rounded-full border px-2.5 py-0.5 text-xs", tone)}
      title={e.source ?? "Not found in your profile or this resume"}
      aria-label={`${e.skill}: ${status}${e.source ? ` (${e.source})` : ""}`}
    >
      {e.skill}
      {e.source && e.how !== "skill" && <span className="opacity-70"> · {e.source}</span>}
    </li>
  );
}

function ResultDetail({ r }: { r: MatchResult }) {
  const required = r.skills.filter((s) => s.required);
  const preferred = r.skills.filter((s) => !s.required);
  return (
    <div className="flex flex-col gap-4">
      {r.note && <Alert variant="info">{r.note}</Alert>}
      <table className="w-full text-sm" aria-label={`Score breakdown for ${r.label}`}>
        <tbody>
          {r.components.map((c) => (
            <tr key={c.key} className="border-b last:border-0 align-top">
              <th scope="row" className="w-40 py-2 pr-3 text-left font-medium">{c.label}</th>
              <td className="w-36 py-2 pr-3">
                {c.applicable ? (
                  <div className="flex items-center gap-2">
                    <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted" aria-hidden>
                      <div className="h-full bg-primary" style={{ width: `${Math.round(c.value * 100)}%` }} />
                    </div>
                    <span className="tabular-nums">{Math.round(c.points)} / {Math.round(c.max_points)}</span>
                  </div>
                ) : (
                  <span className="text-muted-foreground">not asked</span>
                )}
              </td>
              <td className="py-2 text-muted-foreground">{c.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {required.length > 0 && (
        <section aria-label="Required skills evidence">
          <h4 className="mb-1.5 text-sm font-medium">Required skills</h4>
          <ul className="flex flex-wrap gap-1.5">{required.map((e) => <SkillChip key={e.skill} e={e} />)}</ul>
        </section>
      )}
      {preferred.length > 0 && (
        <section aria-label="Nice-to-have skills evidence">
          <h4 className="mb-1.5 text-sm font-medium">Nice-to-have skills</h4>
          <ul className="flex flex-wrap gap-1.5">{preferred.map((e) => <SkillChip key={e.skill} e={e} />)}</ul>
        </section>
      )}
      {r.suggestions.length > 0 && (
        <section aria-label="Suggestions">
          <h4 className="mb-1.5 text-sm font-medium">Suggestions</h4>
          <ul className="list-disc space-y-1 pl-5 text-sm">{r.suggestions.map((s) => <li key={s}>{s}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

/**
 * Match score for one saved job: one result per readable resume plus the full
 * profile. Scores are computed by fixed rules (no AI), so recalculating is free;
 * it happens on its own when the job has no score yet or the inputs changed.
 */
export function MatchPanel({ jobId }: { jobId: string }) {
  const report = useJobMatch(jobId);
  const compute = useComputeMatch(jobId);
  const [selected, setSelected] = useState<string | null>(null);
  const autoRan = useRef(false);

  const needsRun = report.data === null || report.data?.stale === true;
  useEffect(() => {
    if (needsRun && !autoRan.current) {
      autoRan.current = true;
      compute.mutate();
    }
  }, [needsRun, compute]);

  const notAnalyzed = compute.error instanceof ApiError && compute.error.status === 409;
  if (report.isPending || (needsRun && compute.isPending)) {
    return <p className="text-sm text-muted-foreground">Scoring this job…</p>;
  }
  if (report.isError) return <Alert>{errorMessage(report.error)}</Alert>;
  if (notAnalyzed) return <Alert variant="info">{errorMessage(compute.error)}</Alert>;
  if (compute.isError) return <Alert>{errorMessage(compute.error)}</Alert>;

  const data = report.data;
  if (!data) return null;
  const current =
    data.results.find((r) => resultKey(r) === selected) ??
    data.results.find((r) => r.resume_id === data.recommended_resume_id) ??
    data.results[0];
  const best = data.recommended_resume_id
    ? data.results.find((r) => r.resume_id === data.recommended_resume_id)
    : undefined;

  return (
    <div className="flex flex-col gap-4" aria-label="Match result" role="region">
      <div className="flex flex-wrap items-center gap-3">
        <Trophy className="size-5 text-primary" />
        {best ? (
          <p className="text-sm">
            Best resume for this job: <strong>{best.label}</strong>{" "}
            <Badge variant={scoreVariant(best.score)}>{best.score} / 100</Badge>
          </p>
        ) : (
          <p className="text-sm">
            No readable resume yet; showing your full profile. Upload a resume to get a recommendation.
          </p>
        )}
        <Button size="sm" variant="ghost" className="ml-auto" disabled={compute.isPending} onClick={() => compute.mutate()}>
          <RefreshCw />
          Recalculate
        </Button>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Compare resumes">
        {data.results.map((r) => (
          <Button
            key={resultKey(r)}
            role="tab"
            aria-selected={r === current}
            size="sm"
            variant={r === current ? "secondary" : "outline"}
            onClick={() => setSelected(resultKey(r))}
          >
            {r.label}
            {r.is_default && <span className="text-xs text-muted-foreground">(default)</span>}
            <Badge variant={scoreVariant(r.score)}>{r.score}</Badge>
          </Button>
        ))}
      </div>

      {current && <ResultDetail r={current} />}
      <p className="text-xs text-muted-foreground">
        Scored by fixed rules ({data.scorer_version}), no AI · {new Date(data.computed_at).toLocaleString()}
      </p>
    </div>
  );
}
