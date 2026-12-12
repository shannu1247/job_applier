import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { API_BASE, apiGet, apiPatch, apiPost } from "./api";

export type RunStatus =
  | "started"
  | "filling"
  | "awaiting_approval"
  | "submitting"
  | "submitted"
  | "unconfirmed"
  | "blocked_captcha"
  | "blocked_login"
  | "failed"
  | "manual"
  | "cancelled";

export type FieldSource = "profile" | "resume" | "needs_you" | "sensitive" | "you";

export type FormField = {
  id: string;
  type: string;
  label: string;
  required: boolean;
  options: string[];
  value: string;
  profile_key: string | null;
  source: FieldSource;
  note: string;
  filled: boolean;
  /** Open question the AI may suggest an answer for. */
  ai_writable: boolean;
};

export type AnswerSuggestion = {
  field_id: string;
  answer: string | null;
  note: string;
  checks: { key: string; ok: boolean; message: string }[];
};

export type Run = {
  id: string;
  application_id: string | null;
  app_public_id: string | null;
  job_id: string | null;
  company: string | null;
  title: string | null;
  url: string;
  adapter: string | null;
  status: RunStatus;
  message: string | null;
  error: string | null;
  evidence: string | null;
  page_title: string | null;
  fields: FormField[];
  has_screenshot: boolean;
  screenshot_count: number;
  submitted: boolean;
  submit_pressed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type HelperStatus = {
  configured: boolean;
  reachable: boolean;
  headless: boolean | null;
  detail: string | null;
};

export const RUN_STATUS: Record<RunStatus, { label: string; tone: "default" | "success" | "destructive" | "muted" }> = {
  started: { label: "Opening", tone: "muted" },
  filling: { label: "Filling", tone: "muted" },
  awaiting_approval: { label: "Waiting for your review", tone: "default" },
  submitting: { label: "Submitting", tone: "muted" },
  submitted: { label: "Submitted", tone: "success" },
  unconfirmed: { label: "Check needed", tone: "destructive" },
  blocked_captcha: { label: "CAPTCHA: finish in browser", tone: "destructive" },
  blocked_login: { label: "Login: finish in browser", tone: "destructive" },
  failed: { label: "Not submitted", tone: "destructive" },
  manual: { label: "Apply yourself", tone: "muted" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

export const SOURCE_INFO: Record<FieldSource, string> = {
  profile: "From your profile",
  resume: "Resume file",
  needs_you: "Needs you",
  sensitive: "Personal: you answer",
  you: "Typed by you",
};

/** After these you can tell the app what really happened in the browser. */
export const NEEDS_YOUR_CHECK: RunStatus[] = ["unconfirmed", "blocked_captcha", "blocked_login", "failed", "manual"];

export const screenshotUrl = (run: Run) =>
  `${API_BASE}/automation/runs/${run.id}/screenshot?n=${run.screenshot_count}`;

const KEY = ["automation"] as const;

export const useHelperStatus = () =>
  useQuery({ queryKey: [...KEY, "helper"], queryFn: () => apiGet<HelperStatus>("/automation/helper") });

export const useRuns = () =>
  useQuery({ queryKey: [...KEY, "runs"], queryFn: () => apiGet<Run[]>("/automation/runs") });

export const useRun = (id: string | null) =>
  useQuery({
    queryKey: [...KEY, "run", id],
    queryFn: () => apiGet<Run>(`/automation/runs/${id}`),
    enabled: !!id,
  });

function useRunMutation<V>(fn: (v: V) => Promise<Run>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (run) => {
      qc.setQueryData([...KEY, "run", run.id], run);
      qc.invalidateQueries({ queryKey: [...KEY, "runs"] });
      qc.invalidateQueries({ queryKey: ["applications"] });
    },
  });
}

export const useStartRun = () =>
  useRunMutation((body: { job_id: string; url?: string; resume_id?: string }) =>
    apiPost<Run>("/automation/runs", body),
  );

export const useUpdateFields = () =>
  useRunMutation(({ id, values }: { id: string; values: Record<string, string> }) =>
    apiPatch<Run>(`/automation/runs/${id}/fields`, { values }),
  );

export const useApproveSubmit = () =>
  useRunMutation((id: string) => apiPost<Run>(`/automation/runs/${id}/approve-submit`));

export const useConfirmSubmitted = () =>
  useRunMutation((id: string) => apiPost<Run>(`/automation/runs/${id}/confirm-submitted`));

export const useNotSubmitted = () =>
  useRunMutation((id: string) => apiPost<Run>(`/automation/runs/${id}/not-submitted`));

export const useCancelRun = () => useRunMutation((id: string) => apiPost<Run>(`/automation/runs/${id}/cancel`));

/** An AI-written suggestion for one open question. Not typed into the page. */
export const useWriteAnswer = () =>
  useMutation({
    mutationFn: ({ id, fieldId }: { id: string; fieldId: string }) =>
      apiPost<AnswerSuggestion>(`/automation/runs/${id}/answer`, { field_id: fieldId }),
  });
