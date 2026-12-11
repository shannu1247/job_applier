import { Mail } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Alert } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { type EmailDraft, type EmailStatus, STATUS_INFO, useEmails, useResolveEmail } from "@/lib/emails";
import { cn } from "@/lib/utils";

type Filter = "all" | "sent" | "attention" | "draft";

const FILTERS: { value: Filter; label: string; match: (s: EmailStatus) => boolean }[] = [
  { value: "all", label: "All", match: () => true },
  { value: "sent", label: "Sent", match: (s) => s === "sent" },
  { value: "attention", label: "Needs attention", match: (s) => s === "failed" || s === "needs_check" || s === "sending" },
  { value: "draft", label: "Drafts", match: (s) => s === "draft" || s === "approved" },
];

function Resolve({ email }: { email: EmailDraft }) {
  const resolve = useResolveEmail();
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm">
        {email.error} Is “{email.subject}” in your Gmail Sent folder?
      </p>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" disabled={resolve.isPending}
          onClick={() => resolve.mutate({ id: email.id, wasSent: true })}>Yes, it was sent</Button>
        <Button size="sm" variant="outline" disabled={resolve.isPending}
          onClick={() => resolve.mutate({ id: email.id, wasSent: false })}>No, it is not there</Button>
      </div>
      {resolve.error && <Alert>{errorMessage(resolve.error)}</Alert>}
    </div>
  );
}

function Row({ email }: { email: EmailDraft }) {
  const [open, setOpen] = useState(email.status === "needs_check");
  const info = STATUS_INFO[email.status];
  const at = email.sent_at ?? email.updated_at;
  return (
    <li className="rounded-lg border">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full flex-wrap items-center gap-2 p-3 text-left text-sm hover:bg-muted">
        <Mail className="size-4 text-muted-foreground" />
        <span className="font-medium">{email.subject}</span>
        <span className="text-muted-foreground">
          {email.job_title} at {email.company_name} · to {email.to_email}
        </span>
        <span className="ml-auto flex items-center gap-2">
          <span className="text-xs text-muted-foreground">{new Date(at).toLocaleDateString()}</span>
          <Badge variant={info.variant}>{info.label}</Badge>
        </span>
      </button>
      {open && (
        <div className="flex flex-col gap-3 border-t p-3">
          {email.status === "needs_check" && <Resolve email={email} />}
          {email.status === "failed" && email.error && <Alert>Not sent: {email.error}</Alert>}
          {email.status === "sent" && (
            <p className="text-xs text-muted-foreground">
              Sent{email.sent_from && ` from ${email.sent_from}`} on {new Date(at).toLocaleString()}
              {email.confirmed_by_user && " · confirmed by you"}
              {email.resume && ` · attachment: ${email.resume.filename}`}
            </p>
          )}
          <pre className="whitespace-pre-wrap font-sans text-sm">{email.message}{"\n\n"}{email.signature}</pre>
          {(email.status === "draft" || email.status === "failed") && (
            <Link to={`/cold-email?job=${email.job_id}`} className="text-sm font-medium text-primary underline">
              Open in the Cold Email Generator
            </Link>
          )}
        </div>
      )}
    </li>
  );
}

export function EmailHistoryPage() {
  const emails = useEmails(null);
  const [filter, setFilter] = useState<Filter>("all");
  const match = FILTERS.find((f) => f.value === filter)!.match;
  const rows = emails.data?.filter((e) => match(e.status)) ?? [];
  const attention = emails.data?.filter((e) => FILTERS[2].match(e.status)).length ?? 0;

  return (
    <>
      <PageHeader title="Email History" description="Every email this app wrote, and what happened to it." />
      <Card>
        <CardContent className="flex flex-col gap-4 pt-6">
          <div role="tablist" aria-label="Filter emails" className="flex flex-wrap gap-2">
            {FILTERS.map((f) => (
              <button key={f.value} role="tab" type="button" aria-selected={filter === f.value}
                onClick={() => setFilter(f.value)}
                className={cn("rounded-md border px-3 py-1.5 text-sm", filter === f.value && "border-primary bg-primary/10")}>
                {f.label}
                {f.value === "attention" && attention > 0 && ` (${attention})`}
              </button>
            ))}
          </div>
          {emails.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
          {emails.isError && <Alert>{errorMessage(emails.error)}</Alert>}
          {emails.data && rows.length === 0 && <p className="text-sm text-muted-foreground">No emails here.</p>}
          {rows.length > 0 && (
            <ul className="flex flex-col gap-2" aria-label="Emails">
              {rows.map((e) => <Row key={e.id} email={e} />)}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  );
}
