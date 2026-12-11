import { Mail, Unplug } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { startGmailConnect, useDisconnectGmail, useGmailStatus } from "@/lib/gmail";

function GmailCard({ go }: { go?: (url: string) => void }) {
  const status = useGmailStatus();
  const disconnect = useDisconnectGmail();
  const [params, setParams] = useSearchParams();
  const [connecting, setConnecting] = useState(false);
  const [connectError, setConnectError] = useState<unknown>(null);
  const [confirm, setConfirm] = useState(false);
  const result = params.get("gmail");
  const reason = params.get("reason");
  const s = status.data;

  async function connect() {
    setConnecting(true);
    setConnectError(null);
    try {
      await startGmailConnect(go);
    } catch (e) {
      setConnectError(e);
      setConnecting(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Mail className="size-5" /> Gmail
          {s && (s.connected ? <Badge variant="success">Connected</Badge> : <Badge variant="muted">Not connected</Badge>)}
        </CardTitle>
        <CardDescription>
          Emails you approve are sent from your own Gmail account. The app may only <em>send</em>: it cannot read
          your mailbox. Your Gmail password never reaches this app; Google handles the sign-in.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {result === "connected" && s?.connected && (
          <Alert variant="success">Gmail is connected.</Alert>
        )}
        {result === "error" && <Alert>Gmail was not connected: {reason ?? "something went wrong."}</Alert>}
        {status.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
        {status.isError && <Alert>{errorMessage(status.error)}</Alert>}

        {s && !s.configured && (
          <Alert variant="info">
            Gmail is not set up yet. Add <code>GOOGLE_CLIENT_ID</code> and <code>GOOGLE_CLIENT_SECRET</code> to{" "}
            <code>.env</code> (see <code>docs/SETUP_GOOGLE.md</code>) and restart the app.
          </Alert>
        )}

        {s?.connected && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Account</dt>
            <dd className="font-medium">{s.account_email ?? "unknown"}</dd>
            <dt className="text-muted-foreground">Can send</dt>
            <dd>{s.can_send ? "Yes" : "No: connect again and allow sending"}</dd>
            {s.connected_at && (
              <>
                <dt className="text-muted-foreground">Since</dt>
                <dd>{new Date(s.connected_at).toLocaleString()}</dd>
              </>
            )}
          </dl>
        )}

        {s?.configured && (
          <div className="flex flex-wrap gap-2">
            <Button onClick={connect} disabled={connecting}>
              <Mail />
              {connecting ? "Opening Google…" : s.connected ? "Connect again" : "Connect Gmail"}
            </Button>
            {s.connected && !confirm && (
              <Button variant="outline" onClick={() => { disconnect.reset(); setConfirm(true); }}>
                <Unplug /> Disconnect
              </Button>
            )}
            {s.connected && confirm && (
              <>
                <Button variant="destructive" disabled={disconnect.isPending}
                  onClick={() => disconnect.mutate(undefined, {
                    onSuccess: () => { setConfirm(false); setParams({}, { replace: true }); },
                  })}>
                  Yes, disconnect
                </Button>
                <Button variant="ghost" onClick={() => setConfirm(false)}>Keep</Button>
              </>
            )}
          </div>
        )}
        {disconnect.data && !disconnect.data.revoked_at_google && (
          <Alert variant="info">
            Disconnected here, but Google could not be reached to remove the app's access. You can remove it at
            myaccount.google.com → Security → Third-party access.
          </Alert>
        )}
        {(connectError || disconnect.error) && <Alert>{errorMessage(connectError ?? disconnect.error)}</Alert>}
        {s?.configured && !s.connected && (
          <p className="text-xs text-muted-foreground">
            Google will ask you to allow “Send email on your behalf”. Keep that box ticked. If Google shows “Google
            hasn’t verified this app”, choose Advanced → Go to the app: it is your own app.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

export function SettingsPage({ go }: { go?: (url: string) => void } = {}) {
  return (
    <>
      <PageHeader title="Settings" description="Your Gmail connection." />
      <div className="flex max-w-3xl flex-col gap-6">
        <GmailCard go={go} />
      </div>
    </>
  );
}
