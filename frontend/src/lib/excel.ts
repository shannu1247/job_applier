import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { API_BASE, apiGet, apiPost } from "./api";

export type SyncRun = {
  id: string;
  direction: "export" | "import";
  status: "running" | "success" | "failed" | "preview";
  rows_written: number;
  rows_changed: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
};

export type ExcelStatus = {
  filename: string;
  rows: number;
  last_export: SyncRun | null;
  editable_columns: string[];
};

export type ImportChange = {
  id: string;
  kind: "change" | "conflict" | "ignored" | "invalid";
  row_number: number | null;
  app_public_id: string | null;
  company: string | null;
  title: string | null;
  field: string;
  old_value: string | null;
  new_value: string | null;
  reason: string | null;
  applied: boolean;
  resolution: "file" | "app" | null;
};

export type ImportResult = { run: SyncRun; changes: ImportChange[] };

export const DOWNLOAD_URL = `${API_BASE}/excel/download`;

const KEY = ["excel"] as const;

export const useExcelStatus = () =>
  useQuery({ queryKey: [...KEY, "status"], queryFn: () => apiGet<ExcelStatus>("/excel/status") });

export const useSyncRuns = () =>
  useQuery({ queryKey: [...KEY, "runs"], queryFn: () => apiGet<SyncRun[]>("/excel/sync-runs") });

function useExcelMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) });
}

export const useRebuild = () => useExcelMutation(() => apiPost<SyncRun>("/excel/sync"));

export const useUploadTracker = () =>
  useExcelMutation((file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiPost<ImportResult>("/excel/upload", form);
  });

export const useApplyImport = () =>
  useExcelMutation(({ runId, resolutions }: { runId: string; resolutions: Record<string, "file" | "app"> }) =>
    apiPost<ImportResult>(`/excel/imports/${runId}/apply`, { resolutions }),
  );

export const useCancelImport = () =>
  useExcelMutation((runId: string) => apiPost<ImportResult>(`/excel/imports/${runId}/cancel`));
