import { CheckCircle2, Paperclip, RefreshCw, Save, XCircle } from "lucide-react";
import { useState } from "react";

import { SendPanel } from "@/components/emails/SendPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import {
  countWords,
  type EmailDraft,
  type EmailStyle,
  MAX_SUBJECT_WORDS,
  MAX_WORDS,
  MIN_WORDS,
  STYLE_INFO,
  useDeleteDraft,
  useRegenerateDraft,
  useUpdateDraft,
} from "@/lib/emails";
import { cn } from "@/lib/utils";

/**
 * Edit a draft. The word rule is shown live; the server re-runs every check on save.
 * Sending happens only through the approval step in <SendPanel>.
 */
export function DraftEditor({ draft, onDeleted }: { draft: EmailDraft; onDeleted: () => void }) {
  const update = useUpdateDraft();
  const regenerate = useRegenerateDraft();
  const remove = useDeleteDraft();
  const [to, setTo] = useState(draft.to_email);
  const [subject, setSubject] = useState(draft.subject);
  const [message, setMessage] = useState(draft.message);
  const [signature, setSignature] = useState(draft.signature);
  const [style, setStyle] = useState<EmailStyle>(draft.style ?? "natural");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const words = countWords(message);
  const subjectWords = countWords(subject);
  const wordsOk = words >= MIN_WORDS && words <= MAX_WORDS;
  const changed =
    to !== draft.to_email || subject !== draft.subject || message !== draft.message || signature !== draft.signature;
  const editable = draft.status === "draft" || draft.status === "failed";
  const failedChecks = draft.checks.filter((c) => !c.ok).length;
  const blocked = changed
    ? "Save your changes first."
    : failedChecks > 0
      ? "Fix the failed checks first."
      : null;
  const busy = update.isPending || regenerate.isPending || remove.isPending;
  const error = update.error ?? regenerate.error ?? remove.error;

  function save() {
    const changes: Record<string, string> = {};
    if (to !== draft.to_email) changes.to_email = to.trim();
    if (subject !== draft.subject) changes.subject = subject;
    if (message !== draft.message) changes.message = message;
    if (signature !== draft.signature) changes.signature = signature;
    update.mutate({ id: draft.id, changes });
  }

  return (
    <Card role="region" aria-label="Draft editor">
      <CardHeader>
        <CardTitle>
          {draft.job_title} at {draft.company_name}
        </CardTitle>
        <CardDescription>
          Nothing is sent until you approve it below. It goes out from your own Gmail.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <ul className="flex flex-col gap-1 text-sm" aria-label="Checks">
          {draft.checks.map((c) => (
            <li key={c.key} className={cn("flex items-start gap-2", c.ok ? "text-success" : "text-destructive")}>
              {c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" /> : <XCircle className="mt-0.5 size-4 shrink-0" />}
              <span>{c.message}</span>
            </li>
          ))}
        </ul>
        {changed && <Alert variant="info">You have unsaved changes; the checks above are for the saved version.</Alert>}

        <FormField id="email-to" label="To">
          <Input id="email-to" type="email" value={to} disabled={!editable} maxLength={320} onChange={(e) => setTo(e.target.value)} />
        </FormField>
        <FormField
          id="email-subject"
          label="Subject"
          hint={`${subjectWords} / ${MAX_SUBJECT_WORDS} words`}
        >
          <Input id="email-subject" value={subject} disabled={!editable} maxLength={300}
            aria-invalid={subjectWords > MAX_SUBJECT_WORDS} onChange={(e) => setSubject(e.target.value)} />
        </FormField>
        <FormField id="email-message" label="Message (greeting, body and sign-off)">
          <Textarea id="email-message" rows={12} value={message} disabled={!editable} maxLength={5000}
            aria-invalid={!wordsOk} onChange={(e) => setMessage(e.target.value)} />
        </FormField>
        <p className={cn("-mt-3 text-xs", wordsOk ? "text-muted-foreground" : "text-destructive")} aria-live="polite">
          {words} words · must be {MIN_WORDS}–{MAX_WORDS} (the signature below is not counted)
        </p>
        <FormField id="email-signature" label="Signature">
          <Textarea id="email-signature" rows={4} value={signature} disabled={!editable} maxLength={1000}
            onChange={(e) => setSignature(e.target.value)} />
        </FormField>

        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <Paperclip className="size-4" />
          {draft.resume ? (
            <span>
              Attachment: {draft.resume.filename}
              {draft.resume.label && ` (${draft.resume.label})`}
            </span>
          ) : (
            <span>No resume attached; facts came from your profile.</span>
          )}
        </div>

        <details className="rounded-md border px-3 py-2 text-sm">
          <summary className="cursor-pointer font-medium">What the AI was allowed to say about you</summary>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-muted-foreground">
            {draft.facts.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </details>

        {error && <Alert>{errorMessage(error)}</Alert>}
        <SendPanel draft={draft} blocked={blocked} />
        {editable && (
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={save} disabled={!changed || busy || !subject.trim() || !message.trim()}>
              <Save />
              {update.isPending ? "Saving…" : "Save changes"}
            </Button>
            {draft.kind === "cold" && (
              <>
                <Select aria-label="Style for a new version" value={style} className="w-36"
                  onChange={(e) => setStyle(e.target.value as EmailStyle)}>
                  {Object.entries(STYLE_INFO).map(([v, s]) => (
                    <option key={v} value={v}>{s.label}</option>
                  ))}
                </Select>
                <Button variant="outline" disabled={busy} onClick={() => regenerate.mutate({ id: draft.id, style })}>
                  <RefreshCw />
                  {regenerate.isPending ? "Writing…" : "Write again"}
                </Button>
              </>
            )}
            {confirmDelete ? (
              <>
                <Button variant="destructive" disabled={busy} onClick={() => remove.mutate(draft.id, { onSuccess: onDeleted })}>
                  Yes, delete draft
                </Button>
                <Button variant="ghost" onClick={() => setConfirmDelete(false)}>Keep</Button>
              </>
            ) : (
              <Button variant="ghost" onClick={() => setConfirmDelete(true)}>Delete</Button>
            )}
            <span className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
              {draft.edited && <Badge variant="muted">Edited by you</Badge>}
              {draft.model === "template" ? "From the follow-up template" : draft.model && `Written by ${draft.model} in ${draft.rounds} round${draft.rounds === 1 ? "" : "s"}`}
            </span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
