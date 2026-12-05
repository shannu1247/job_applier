import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { ApiError } from "./api";
import { ME_KEY } from "./auth";

/**
 * One place that reacts to an expired session: any 401 from a data call marks
 * the user as logged out, which sends them to the login page.
 */
export function createQueryClient() {
  const qc: QueryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
    queryCache: new QueryCache({ onError: (e) => onAuthError(e) }),
    mutationCache: new MutationCache({
      onError: (e, _vars, _ctx, mutation) => {
        // A wrong password on the login form is not an expired session.
        if (mutation.options.mutationKey?.[0] !== "login") onAuthError(e);
      },
    }),
  });

  function onAuthError(e: unknown) {
    if (e instanceof ApiError && e.status === 401 && qc.getQueryData(ME_KEY)) {
      qc.setQueryData(ME_KEY, null);
    }
  }
  return qc;
}
