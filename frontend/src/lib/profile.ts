import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPost, apiPut } from "./api";

export type Source = "manual" | "resume";

export type Skill = {
  id: string;
  name: string;
  canonical_name: string;
  category: "language" | "framework" | "tool" | "concept" | "other";
  proficiency: string | null;
  source: Source;
};

export type Project = {
  id: string;
  title: string;
  description: string | null;
  tech_stack: string[];
  url: string | null;
  highlights: string[];
  source: Source;
};

export type Experience = {
  id: string;
  kind: "internship" | "job";
  company: string;
  role: string;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  description: string | null;
  tech_stack: string[];
  source: Source;
};

export type Education = {
  id: string;
  institution: string;
  degree: string | null;
  field: string | null;
  start_year: number | null;
  end_year: number | null;
  grade: string | null;
  source: Source;
};

export type Achievement = {
  id: string;
  title: string;
  description: string | null;
  achieved_on: string | null;
  source: Source;
};

/** Scalar fields edited by the "Personal details" form (PUT /profile). */
export const PERSONAL_FIELDS = [
  "full_name",
  "email",
  "phone",
  "location",
  "college",
  "degree",
  "specialization",
  "graduation_year",
  "github_url",
  "linkedin_url",
  "portfolio_url",
  "summary",
] as const;

export type PersonalField = (typeof PERSONAL_FIELDS)[number];
export type PersonalDetails = { [K in PersonalField]: K extends "graduation_year" ? number | null : string | null };

export type Profile = PersonalDetails & {
  id: string;
  skills: Skill[];
  projects: Project[];
  experiences: Experience[];
  educations: Education[];
  achievements: Achievement[];
};

/** The five list sections, keyed by their API path. */
export type CollectionKey = "skills" | "projects" | "experiences" | "educations" | "achievements";

export const PROFILE_KEY = ["profile"] as const;

export function useProfile() {
  return useQuery({ queryKey: PROFILE_KEY, queryFn: () => apiGet<Profile>("/profile") });
}

export function useSavePersonal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PersonalDetails) => apiPut<Profile>("/profile", body),
    onSuccess: (profile) => qc.setQueryData(PROFILE_KEY, profile),
  });
}

type SaveItem = { id?: string; body: Record<string, unknown> };

/** Add (no id) or update (with id) one item in a list section. */
export function useSaveItem(collection: CollectionKey) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: SaveItem) =>
      id
        ? apiPut(`/profile/${collection}/${id}`, body)
        : apiPost(`/profile/${collection}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: PROFILE_KEY }),
  });
}

export function useDeleteItem(collection: CollectionKey) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiDelete(`/profile/${collection}/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: PROFILE_KEY }),
  });
}
