import { CalendarClock, PenLine, X } from "lucide-react";
import { useState } from "react";

import { DraftEditor } from "@/components/emails/DraftEditor";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Input, Label } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { STATUS_INFO, useEmails } from "@/lib/emails";
import {
  type Followup,
  useCancelFollowup,
  useCandidates,
  useDraftFollowup,
  useFollowups,
  useSchedule,
} from "@/lib/followups";

const day = (iso: string) => new Date(iso).toLocaleDateString();

function Candidates() {
  const [minDays, setMinDays] = useState(7);
  const [intervalDays, setIntervalDays] = useState(7);
  const cands = useCandidates(minDays);
  const schedule = useSchedule();

  return (
    <Card>
      <CardHeader>
        <CardTitle>No answer yet</CardTitle>
        <CardDescription>
          Cold emails that Gmail sent, still "Pending", with fewer than 2 follow-ups. Planning one sends nothing: it is
          listed below when due, and you review and approve it like any email.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="fu-min">Sent at least (days ago)</Label>
            <Input id="fu-min" type="number" min={0} max={90} className="w-24" value={minDays}
              onChange={(e) => setMinDays(Math.max(0, Math.min(90, Number(e.target.value) || 0)))} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="fu-interval">Follow up after (days)</Label>
            <Input id="fu-interval" type="number" min={1} max={60} className="w-24" value={intervalDays}
              onChange={(e) => setIntervalDays(Math.max(1, Math.min(60, Number(e.target.value) || 1)))} />
          </div>
        </div>
        {cands.isError && <Alert>{errorMessage(cands.error)}</Alert>}
        {schedule.error && <Alert>{errorMessage(schedule.error)}</Alert>}
        {cands.data?.length === 0 && <p className="text-sm text-muted-foreground">Nothing waiting for a follow-up.</p>}
        {!!cands.data?.length && (
          <ul aria-label="Candidates" className="flex flex-col divide-y">
            {cands.data.map((c) => (
              <li key={c.application_id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <span className="font-mono text-xs">{c.app_public_id}</span>
                <span>
                  {c.title} at {c.company}
                </span>
                <span className="text-muted-foreground">
                  · {c.to_email} · last email {c.days_since} day{c.days_since === 1 ? "" : "s"} ago
                  {c.followups_sent > 0 && ` · ${c.followups_sent} follow-up sent`}
                </span>
                <Button size="sm" variant="outline" className="ml-auto" disabled={schedule.isPending}
                  onClick={() => schedule.mutate({ application_id: c.application_id, interval_days: intervalDays })}>
                  <CalendarClock /> Plan follow-up
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

const FU_STATUS: Record<Followup["status"], { label: string; tone: "default" | "success" | "muted" }> = {
  scheduled: { label: "Planned", tone: "muted" },
  drafted: { label: "Draft written", tone: "default" },
  sent: { label: "Sent", tone: "success" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

function Planned({ onOpen }: { onOpen: (emailId: string) => void }) {
  const list = useFollowups();
  const draft = useDraftFollowup();
  const cancel = useCancelFollowup();
  if (!list.data?.length) return null;
  const err = draft.error ?? cancel.error;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Follow-ups</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {err && <Alert>{errorMessage(err)}</Alert>}
        <ul aria-label="Follow-ups" className="flex flex-col divide-y">
          {list.data.map((f) => {
            const open = f.status === "scheduled" || f.status === "drafted";
            return (
              <li key={f.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <span>
                  {f.title} at {f.company}
                </span>
                <Badge variant={FU_STATUS[f.status].tone}>{FU_STATUS[f.status].label}</Badge>
                {f.email_status && f.status === "drafted" && f.email_status !== "draft" && (
                  <Badge variant="destructive">{STATUS_INFO[f.email_status]?.label ?? f.email_status}</Badge>
                )}
                {open && (
                  <span className={f.due ? "font-medium text-destructive" : "text-muted-foreground"}>
                    {f.due ? "Due now" : `Due ${day(f.due_at)}`}
                  </span>
                )}
                <span className="ml-auto flex gap-2">
                  {open && (
                    <Button size="sm" disabled={draft.isPending}
                      onClick={() => draft.mutate(f.id, { onSuccess: (d) => d && onOpen(d.id) })}>
                      <PenLine /> {f.followup_email_id ? "Open draft" : "Write follow-up"}
                    </Button>
                  )}
                  {f.status === "sent" && f.followup_email_id && (
                    <Button size="sm" variant="ghost" onClick={() => onOpen(f.followup_email_id!)}>
                      View
                    </Button>
                  )}
                  {open && (
                    <Button size="sm" variant="ghost" aria-label={`Cancel follow-up for ${f.company}`}
                      disabled={cancel.isPending} onClick={() => cancel.mutate(f.id)}>
                      <X />
                    </Button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}

export function FollowupsPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const emails = useEmails(null);
  const draft = emails.data?.find((d) => d.id === selected);
  return (
    <>
      <PageHeader
        title="Follow-up Emails"
        description="A short, polite reminder in the same Gmail conversation. Nothing is sent until you approve it."
      />
      <div className="flex flex-col gap-6">
        <Candidates />
        <Planned onOpen={setSelected} />
        {draft && <DraftEditor key={`${draft.id}-${draft.updated_at}`} draft={draft} onDeleted={() => setSelected(null)} />}
      </div>
    </>
  );
}
