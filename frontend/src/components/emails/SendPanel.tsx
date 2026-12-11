import { CheckCircle2, Send } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { type EmailDraft, useResolveEmail, useSendEmail } from "@/lib/emails";
import { useGmailStatus } from "@/lib/gmail";

function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : "";
}

/**
 * The approval step. Nothing is sent until you press "Yes, send now". The result is
 * whatever the server proved: sent (Gmail gave a message id), not sent, or unclear.
 */
export function SendPanel({ draft, blocked }: { draft: EmailDraft; blocked: string | null }) {
  const gmail = useGmailStatus();
  const send = useSendEmail();
  const resolve = useResolveEmail();
  const [confirming, setConfirming] = useState(false);

  if (draft.status === "sent") {
    return (
      <Alert variant="success">
        <CheckCircle2 className="mr-1 inline size-4" />
        Sent{draft.sent_from && ` from ${draft.sent_from}`}
        {draft.sent_at && ` on ${when(draft.sent_at)}`}.
        {draft.confirmed_by_user && " (You confirmed it is in your Sent folder.)"}
      </Alert>
    );
  }

  if (draft.status === "needs_check" || draft.status === "sending") {
    return (
      <section aria-label="Check needed" className="flex flex-col gap-3 rounded-md border border-destructive/30 p-3">
        <p className="text-sm">
          {draft.error ?? "This email is being sent."} Open Gmail, look in <strong>Sent</strong> for “{draft.subject}”
          to {draft.to_email}, and tell us what you see. It will not be sent again by itself.
        </p>
        {draft.status === "needs_check" && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" disabled={resolve.isPending}
              onClick={() => resolve.mutate({ id: draft.id, wasSent: true })}>
              It is in my Sent folder
            </Button>
            <Button variant="outline" disabled={resolve.isPending}
              onClick={() => resolve.mutate({ id: draft.id, wasSent: false })}>
              It is not there
            </Button>
          </div>
        )}
        {resolve.error && <Alert>{errorMessage(resolve.error)}</Alert>}
      </section>
    );
  }

  const status = gmail.data;
  const error = send.error;
  return (
    <section aria-label="Send" className="flex flex-col gap-3 rounded-md border p-3">
      {draft.status === "failed" && draft.error && (
        <Alert>Not sent: {draft.error} Nothing went out; fix it and send again.</Alert>
      )}
      {gmail.isPending && <p className="text-sm text-muted-foreground">Checking your Gmail connection…</p>}
      {status && !status.connected && (
        <p className="text-sm">
          To send, <Link to="/settings" className="font-medium text-primary underline">connect Gmail in Settings</Link>.
        </p>
      )}
      {status?.connected && !confirming && (
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => { send.reset(); setConfirming(true); }} disabled={blocked !== null}>
            <Send />
            Approve and send
          </Button>
          {blocked && <span className="text-sm text-muted-foreground">{blocked}</span>}
        </div>
      )}
      {status?.connected && confirming && (
        <div className="flex flex-col gap-2">
          <p className="text-sm">
            Send this email to <strong>{draft.to_email}</strong> from <strong>{status.account_email}</strong>
            {draft.resume ? <> with <strong>{draft.resume.filename}</strong> attached</> : " with no attachment"}?
          </p>
          <div className="flex flex-wrap gap-2">
            <Button disabled={send.isPending}
              onClick={() => send.mutate(draft.id, { onSettled: () => setConfirming(false) })}>
              <Send />
              {send.isPending ? "Sending…" : "Yes, send now"}
            </Button>
            <Button variant="ghost" disabled={send.isPending} onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <Alert>{errorMessage(error)}</Alert>}
    </section>
  );
}
