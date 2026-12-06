import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPost } from "./api";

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
