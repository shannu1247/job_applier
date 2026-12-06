import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, apiDelete, apiGet, apiPost } from "./api";

export type JobType = "internship" | "full_time" | "part_time" | "contract" | "unknown";
export type WorkMode = "onsite" | "remote" | "hybrid" | "unknown";

export const JOB_TYPE_LABELS: Record<JobType, string> = {
  internship: "Internship",
  full_time: "Full-time",
  part_time: "Part-time",
  contract: "Contract",
  unknown: "Not stated",
};

export const WORK_MODE_LABELS: Record<WorkMode, string> = {
  onsite: "On-site",
  remote: "Remote",
  hybrid: "Hybrid",
  unknown: "Not stated",
};

export type JobAnalysis = {
  company_name: string | null;
  title: string | null;
  job_type: JobType;
  work_mode: WorkMode;
  location: string | null;
  required_skills: string[];
  preferred_skills: string[];
  min_years: number | null;
  education_req: string | null;
  responsibilities: string[];
  recruiter_name: string | null;
  recruiter_email: string | null;
  application_url: string | null;
  salary: string | null;
  summary: string | null;
  warnings: string[];
  model: string | null;
  prompt_version: string | null;
};

export type Duplicate = { job_id: string; company_name: string; title: string; created_at: string };

export type AnalyzeResult = {
  analysis: JobAnalysis;
  /** The text that was analyzed (fetched from the link when nothing was pasted). */
  description: string;
  duplicate: Duplicate | null;
};

export type Job = {
  id: string;
  company_name: string;
  title: string;
  job_type: JobType;
  location: string | null;
  source_platform: string | null;
  application_url: string | null;
  recruiter_name: string | null;
  recruiter_email: string | null;
  created_at: string;
  latest_description: string | null;
  analysis: JobAnalysis | null;
  /** Best stored match score (resumes first), or null when not matched yet. */
  match_score: number | null;
};

export type SkillEvidence = {
  skill: string;
  required: boolean;
  credit: number;
  how: "skill" | "project" | "experience" | "text" | "implied" | "related" | "missing";
  source: string | null;
};

export type ScoreComponent = {
  key: string;
  label: string;
  weight: number;
  applicable: boolean;
  value: number;
  max_points: number;
  points: number;
  reason: string;
};

export type MatchResult = {
  resume_id: string | null;
  label: string;
  is_default: boolean;
  score: number;
  components: ScoreComponent[];
  skills: SkillEvidence[];
  matched_skills: string[];
  missing_skills: string[];
  suggestions: string[];
  note: string | null;
};

export type MatchReport = {
  job_id: string;
  scorer_version: string;
  computed_at: string;
  stale: boolean;
  recommended_resume_id: string | null;
  results: MatchResult[];
};

export type NewJob = {
  company_name: string;
  title: string;
  job_type: JobType;
  location: string | null;
  application_url: string | null;
  recruiter_name: string | null;
  recruiter_email: string | null;
  description: string;
  analysis: JobAnalysis;
};

type Page<T> = { items: T[]; total: number; limit: number; offset: number };

const KEY = ["jobs"] as const;

export function useJobs(q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: [...KEY, query],
    queryFn: () => apiGet<Page<Job>>(`/jobs${query ? `?q=${encodeURIComponent(query)}` : ""}`),
  });
}

export function useAnalyzeJob() {
  return useMutation({
    mutationFn: (body: { text?: string; url?: string }) => apiPost<AnalyzeResult>("/jobs/analyze", body),
  });
}

export function useCreateJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NewJob) => apiPost<Job>("/jobs", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useDeleteJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiDelete(`/jobs/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

const matchKey = (jobId: string) => ["jobs", jobId, "match"] as const;

/** Stored match for a job; null when it has not been matched yet. */
export function useJobMatch(jobId: string) {
  return useQuery({
    queryKey: matchKey(jobId),
    queryFn: async () => {
      try {
        return await apiGet<MatchReport>(`/jobs/${jobId}/match`);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}

/** Score the job against every readable resume and the full profile. Free: no AI. */
export function useComputeMatch(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<MatchReport>(`/jobs/${jobId}/match`),
    onSuccess: (report) => {
      qc.setQueryData(matchKey(jobId), report);
      qc.invalidateQueries({ queryKey: KEY, exact: false, predicate: (q) => q.queryKey.length === 2 });
    },
  });
}
