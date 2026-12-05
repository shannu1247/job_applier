import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, apiGet, apiPost, setCsrfToken } from "./api";

export type User = { id: string; email: string };
type LoginResponse = { user: User; csrf_token: string };

export const ME_KEY = ["auth", "me"] as const;

/** Remove every cached query except the login state (its observers stay attached). */
function dropUserData(qc: QueryClient) {
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
}

/** The logged-in user, or null when not logged in. */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        return await apiGet<User>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    retry: false,
    staleTime: 5 * 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationKey: ["login"],
    mutationFn: (body: { email: string; password: string }) =>
      apiPost<LoginResponse>("/auth/login", body),
    onSuccess: (res) => {
      setCsrfToken(res.csrf_token);
      dropUserData(qc); // never show data cached for a previous user
      qc.setQueryData(ME_KEY, res.user);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<void>("/auth/logout"),
    onSettled: () => {
      setCsrfToken(null);
      dropUserData(qc);
      qc.setQueryData(ME_KEY, null);
    },
  });
}
