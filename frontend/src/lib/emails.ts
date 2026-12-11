import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPatch, apiPost } from "./api";

export type EmailStyle = "natural" | "direct" | "technical";

export const STYLE_INFO: Record<EmailStyle, { label: string; hint: string }> = {
  natural: { label: "Natural", hint: "Warm and conversational." },
  direct: { label: "Direct", hint: "Short and to the point (about 75 words)." },
  technical: { label: "Technical", hint: "Leads with what you built and the stack." },
};

/** Same rule as the backend (app/domain/email_rules.py). */
export const MIN_WORDS = 60;
export const MAX_WORDS = 120;
export const MAX_SUBJECT_WORDS = 9;

export function countWords(text: string): number {
  return text.split(/\s+/).filter((w) => /[A-Za-z0-9]/.test(w)).length;
}

export type Check = { key: string; ok: boolean; message: string };

export type EmailStatus = "draft" | "approved" | "sending" | "sent" | "failed" | "needs_check";

export const STATUS_INFO: Record<EmailStatus, { label: string; variant: "default" | "success" | "destructive" | "muted" }> = {
  draft: { label: "Draft", variant: "muted" },
  approved: { label: "Approved", variant: "default" },
  sending: { label: "Sending…", variant: "default" },
  sent: { label: "Sent", variant: "success" },
  failed: { label: "Not sent", variant: "destructive" },
  needs_check: { label: "Check needed", variant: "destructive" },
};

export type EmailDraft = {
  id: string;
  job_id: string;
  company_name: string;
  job_title: string;
  kind: "cold" | "followup";
  style: EmailStyle | null;
  status: EmailStatus;
  to_email: string;
  subject: string;
  message: string;
  signature: string;
  word_count: number;
  checks: Check[];
  facts: string[];
  resume: { id: string | null; label: string | null; filename: string } | null;
  rounds: number;
  model: string | null;
  edited: boolean;
  error?: string | null;
  application_id?: string | null;
  sent_from?: string | null;
  approved_at?: string | null;
  sent_at?: string | null;
  confirmed_by_user?: boolean;
  created_at: string;
  updated_at: string;
};

export type NewDraft = { job_id: string; to_email: string; style: EmailStyle; resume_id?: string };
export type DraftChanges = Partial<Pick<EmailDraft, "to_email" | "subject" | "message" | "signature">>;

const KEY = ["emails"] as const;

export function useEmails(jobId: string | null) {
  return useQuery({
    queryKey: [...KEY, jobId ?? "all"],
    queryFn: () => apiGet<EmailDraft[]>(`/emails${jobId ? `?job_id=${jobId}` : ""}`),
  });
}

function useEmailMutation<V>(fn: (v: V) => Promise<EmailDraft | void>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) });
}

export const useCreateDraft = () =>
  useEmailMutation((body: NewDraft) => apiPost<EmailDraft>("/emails/drafts", body));

export const useUpdateDraft = () =>
  useEmailMutation(({ id, changes }: { id: string; changes: DraftChanges }) =>
    apiPatch<EmailDraft>(`/emails/drafts/${id}`, changes),
  );

export const useRegenerateDraft = () =>
  useEmailMutation(({ id, style }: { id: string; style: EmailStyle }) =>
    apiPost<EmailDraft>(`/emails/drafts/${id}/regenerate`, { style }),
  );

export const useDeleteDraft = () => useEmailMutation((id: string) => apiDelete(`/emails/drafts/${id}`));

/** A new key per click: a repeated request (double click, retry) is never sent twice. */
function newIdempotencyKey(): string {
  return crypto.randomUUID().replaceAll("-", "");
}

export const useSendEmail = () =>
  useEmailMutation((id: string) =>
    apiPost<EmailDraft>(`/emails/drafts/${id}/approve-and-send`, undefined, {
      "Idempotency-Key": newIdempotencyKey(),
    }),
  );

export const useResolveEmail = () =>
  useEmailMutation(({ id, wasSent }: { id: string; wasSent: boolean }) =>
    apiPost<EmailDraft>(`/emails/${id}/resolve`, { was_sent: wasSent }),
  );
