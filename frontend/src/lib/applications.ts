import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiPatch } from "./api";
import type { Job } from "./jobs";

export type Outcome =
  | "pending"
  | "recruiter_replied"
  | "assessment_received"
  | "interview_scheduled"
  | "rejected"
  | "selected"
  | "no_response";

export type OutcomeFields = {
  outcome: Outcome;
  recruiter_response: string | null;
  interview_date: string | null;
  assessment_details: string | null;
  notes: string | null;
  followup_info: string | null;
  updated_by_user_at: string | null;
};

export type Application = {
  id: string;
  public_id: string;
  method: "cold_email" | "website";
  pipeline_status: string;
  attempt_status: "none" | "in_progress" | "failed" | "needs_check" | "unconfirmed";
  attempt_error: string | null;
  display_status: string;
  email_sent: boolean;
  email_sent_at: string | null;
  submitted: boolean;
  submitted_at: string | null;
  submission_confirmation: "site_signal" | "user_confirmed" | null;
  date_applied: string | null;
  resume_filename: string | null;
  match_score: number | null;
  created_at: string;
  updated_at: string;
  job: Pick<Job, "id" | "company_name" | "title" | "location" | "application_url" | "recruiter_email">;
  outcome: OutcomeFields;
};

export type AppEvent = { id: string; type: string; actor: "agent" | "user" | "system"; payload: Record<string, unknown>; created_at: string };

export type AppFilters = { q: string; status: string; method: string };

type Page<T> = { items: T[]; total: number; limit: number; offset: number };

const KEY = ["applications"] as const;

export function useApplications(f: AppFilters) {
  const params = new URLSearchParams({ limit: "200" });
  if (f.q.trim()) params.set("q", f.q.trim());
  if (f.status) params.set("status", f.status);
  if (f.method) params.set("method", f.method);
  return useQuery({
    queryKey: [...KEY, "list", f],
    queryFn: () => apiGet<Page<Application>>(`/applications?${params.toString()}`),
  });
}

export const useEvents = (id: string | null) =>
  useQuery({
    queryKey: [...KEY, "events", id],
    queryFn: () => apiGet<AppEvent[]>(`/applications/${id}/events`),
    enabled: !!id,
  });

export function useUpdateOutcome() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, changes }: { id: string; changes: Partial<Omit<OutcomeFields, "updated_by_user_at">> }) =>
      apiPatch<Application>(`/applications/${id}/outcome`, changes),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export const OUTCOMES: { value: Outcome; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "recruiter_replied", label: "Recruiter replied" },
  { value: "assessment_received", label: "Assessment received" },
  { value: "interview_scheduled", label: "Interview scheduled" },
  { value: "rejected", label: "Rejected" },
  { value: "selected", label: "Selected" },
  { value: "no_response", label: "No response" },
];
