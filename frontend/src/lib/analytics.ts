import { useQuery } from "@tanstack/react-query";

import { apiGet } from "./api";

export type Summary = {
  tracked: number;
  applied: number;
  applied_last_7_days: number;
  cold_emails_sent: number;
  websites_submitted: number;
  responded: number;
  response_rate: number | null;
  interviews: number;
  interview_rate: number | null;
  selected: number;
  rejected: number;
  awaiting: number;
  followups_due: number;
  needs_check: number;
};

export type WeekPoint = { week_start: string; cold_email: number; website: number; responded: number };
export type StatusCount = { status: string; count: number };
export type MethodStats = { method: string; applied: number; responded: number; response_rate: number | null };

// Under "applications", so outcome edits elsewhere refresh the numbers.
const KEY = ["applications", "analytics"] as const;

export const useSummary = () => useQuery({ queryKey: [...KEY, "summary"], queryFn: () => apiGet<Summary>("/analytics/summary") });

export const useTimeseries = (weeks: number) =>
  useQuery({
    queryKey: [...KEY, "timeseries", weeks],
    queryFn: () => apiGet<WeekPoint[]>(`/analytics/timeseries?weeks=${weeks}`),
  });

export const useStatusBreakdown = () =>
  useQuery({ queryKey: [...KEY, "status"], queryFn: () => apiGet<StatusCount[]>("/analytics/status-breakdown") });

export const useByMethod = () =>
  useQuery({ queryKey: [...KEY, "method"], queryFn: () => apiGet<MethodStats[]>("/analytics/by-method") });

export const STATUS_LABEL: Record<string, string> = {
  interested: "Interested",
  ready_to_apply: "Ready to apply",
  email_sent: "Email sent",
  application_submitted: "Submitted",
  recruiter_replied: "Recruiter replied",
  assessment_received: "Assessment",
  interview_scheduled: "Interview",
  rejected: "Rejected",
  selected: "Selected",
  no_response: "No response",
};

export const METHOD_LABEL: Record<string, string> = { cold_email: "Cold email", website: "Website" };
