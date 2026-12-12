import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiPost } from "./api";
import type { EmailDraft, EmailStatus } from "./emails";

export type Candidate = {
  application_id: string;
  app_public_id: string;
  company: string;
  title: string;
  to_email: string;
  original_email_id: string;
  last_sent_at: string;
  days_since: number;
  followups_sent: number;
};

export type FollowupStatus = "scheduled" | "drafted" | "sent" | "cancelled";

export type Followup = {
  id: string;
  application_id: string;
  app_public_id: string | null;
  company: string | null;
  title: string | null;
  to_email: string | null;
  original_email_id: string;
  interval_days: number;
  due_at: string;
  due: boolean;
  status: FollowupStatus;
  followup_email_id: string | null;
  email_status: EmailStatus | null;
  created_at: string;
};

// Under "emails", so sending a follow-up (an email mutation) refreshes these lists too.
const KEY = ["emails", "followups"] as const;

export const useCandidates = (minDays: number) =>
  useQuery({
    queryKey: [...KEY, "candidates", minDays],
    queryFn: () => apiGet<Candidate[]>(`/followups/candidates?min_days=${minDays}`),
  });

export const useFollowups = () => useQuery({ queryKey: [...KEY, "list"], queryFn: () => apiGet<Followup[]>("/followups") });

function useFollowupMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: ["emails"] }) });
}

export const useSchedule = () =>
  useFollowupMutation((body: { application_id: string; interval_days: number }) =>
    apiPost<Followup>("/followups", body),
  );

export const useDraftFollowup = () => useFollowupMutation((id: string) => apiPost<EmailDraft>(`/followups/${id}/draft`));

export const useCancelFollowup = () => useFollowupMutation((id: string) => apiPost<Followup>(`/followups/${id}/cancel`));
