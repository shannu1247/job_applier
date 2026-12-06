import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { API_BASE, apiDelete, apiGet, apiPatch, apiPost } from "./api";
import { PROFILE_KEY } from "./profile";

export const MAX_RESUME_BYTES = 5 * 1024 * 1024;

export type Resume = {
  id: string;
  label: string;
  original_filename: string;
  size_bytes: number;
  is_default: boolean;
  parse_status: "pending" | "parsed" | "failed";
  parse_error: string | null;
  created_at: string;
};

export type DraftPersonal = {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  github_url: string | null;
  linkedin_url: string | null;
  portfolio_url: string | null;
  summary: string | null;
};

export type Extraction = {
  parser_version: string;
  personal: DraftPersonal;
  skills: { name: string; category: string; proficiency: string | null }[];
  projects: Record<string, unknown>[];
  experiences: Record<string, unknown>[];
  educations: Record<string, unknown>[];
  achievements: Record<string, unknown>[];
  sections_found: string[];
  warnings: string[];
};

export type ResumeDetail = Resume & { extraction: Extraction | null };

export type ApplyBody = {
  personal: Partial<DraftPersonal>;
  skills: { name: string; category: string; proficiency: string | null }[];
  projects: Record<string, unknown>[];
  experiences: Record<string, unknown>[];
  educations: Record<string, unknown>[];
  achievements: Record<string, unknown>[];
};

export type ApplyResult = {
  personal_updated: string[];
  added: Record<string, number>;
  skipped: Record<string, number>;
};

const KEY = ["resumes"] as const;

export const downloadUrl = (id: string) => `${API_BASE}/resumes/${id}/download`;

export function useResumes() {
  return useQuery({ queryKey: KEY, queryFn: () => apiGet<Resume[]>("/resumes") });
}

export function useResumeDetail(id: string | null) {
  return useQuery({
    queryKey: [...KEY, id],
    queryFn: () => apiGet<ResumeDetail>(`/resumes/${id}`),
    enabled: id !== null,
  });
}

/** Any change to resumes refreshes the list and the open detail. */
function useResumeMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useUploadResume() {
  return useResumeMutation(({ file, label }: { file: File; label: string }) => {
    const form = new FormData();
    form.append("file", file);
    if (label.trim()) form.append("label", label.trim());
    return apiPost<ResumeDetail>("/resumes", form);
  });
}

export const useSetDefault = () =>
  useResumeMutation((id: string) => apiPost<Resume>(`/resumes/${id}/default`));

export const useReparse = () =>
  useResumeMutation((id: string) => apiPost<ResumeDetail>(`/resumes/${id}/parse`));

export const useDeleteResume = () => useResumeMutation((id: string) => apiDelete(`/resumes/${id}`));

export const useRenameResume = () =>
  useResumeMutation(({ id, label }: { id: string; label: string }) =>
    apiPatch<Resume>(`/resumes/${id}`, { label }),
  );

export function useApplyToProfile(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ApplyBody) => apiPost<ApplyResult>(`/resumes/${id}/apply-to-profile`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: PROFILE_KEY }),
  });
}
