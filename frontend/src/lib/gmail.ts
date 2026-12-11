import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiPost } from "./api";

export type GmailStatus = {
  configured: boolean;
  connected: boolean;
  account_email: string | null;
  can_send: boolean;
  connected_at: string | null;
  redirect_uri: string;
};

const KEY = ["gmail-status"] as const;

export function useGmailStatus() {
  return useQuery({ queryKey: KEY, queryFn: () => apiGet<GmailStatus>("/integrations/google/status") });
}

/** Leave the app for Google's consent screen; Google sends the browser back to Settings. */
export async function startGmailConnect(go: (url: string) => void = (u) => window.location.assign(u)) {
  const { url } = await apiGet<{ url: string }>("/integrations/google/connect");
  go(url);
}

export function useDisconnectGmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<{ revoked_at_google: boolean }>("/integrations/google/disconnect"),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}
