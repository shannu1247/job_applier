import { Download, FileText, RefreshCw, Star, Upload } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";

import { PageHeader } from "@/components/layout/PageHeader";
import { ReviewPanel } from "@/components/resumes/ReviewPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { useProfile } from "@/lib/profile";
import {
  downloadUrl,
  MAX_RESUME_BYTES,
  type Resume,
  useDeleteResume,
  useRenameResume,
  useReparse,
  useResumeDetail,
  useResumes,
  useSetDefault,
  useUploadResume,
} from "@/lib/resumes";

function formatSize(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function UploadCard({ onUploaded }: { onUploaded: (id: string) => void }) {
  const upload = useUploadResume();
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | null) {
    upload.reset();
    setLocalError(null);
    if (f && !f.name.toLowerCase().endsWith(".pdf")) {
      setLocalError("Only PDF files are accepted.");
      f = null;
    } else if (f && f.size > MAX_RESUME_BYTES) {
      setLocalError("The file is larger than 5 MB.");
      f = null;
    }
    setFile(f);
    if (!f && inputRef.current) inputRef.current.value = "";
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(
      { file, label },
      {
        onSuccess: (r) => {
          setFile(null);
          setLabel("");
          if (inputRef.current) inputRef.current.value = "";
          if (r.parse_status === "parsed") onUploaded(r.id);
        },
      },
    );
  }

  const error = localError ?? (upload.error ? errorMessage(upload.error) : null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload a resume</CardTitle>
        <CardDescription>PDF only, up to 5 MB and 10 pages. Keep one version per kind of role.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end" aria-label="Upload resume">
          <FormField id="resume-file" label="PDF file">
            <Input
              id="resume-file"
              ref={inputRef}
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => pick(e.target.files?.[0] ?? null)}
              className="h-auto py-1.5"
            />
          </FormField>
          <FormField id="resume-label" label="Name (optional)">
            <Input
              id="resume-label"
              value={label}
              maxLength={200}
              placeholder="e.g. Backend roles"
              onChange={(e) => setLabel(e.target.value)}
            />
          </FormField>
          <Button type="submit" disabled={!file || upload.isPending}>
            <Upload />
            {upload.isPending ? "Uploading…" : "Upload"}
          </Button>
        </form>
        {error && <Alert className="mt-3">{error}</Alert>}
        {upload.data?.parse_status === "failed" && (
          <Alert className="mt-3">
            Uploaded, but it could not be read: {upload.data.parse_error} You can still attach it to emails.
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}

function ResumeRow({
  resume,
  reviewing,
  onReview,
}: {
  resume: Resume;
  reviewing: boolean;
  onReview: () => void;
}) {
  const setDefault = useSetDefault();
  const reparse = useReparse();
  const remove = useDeleteResume();
  const rename = useRenameResume();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [editing, setEditing] = useState(false);
  const [label, setLabel] = useState(resume.label);
  const err = setDefault.error ?? reparse.error ?? remove.error ?? rename.error;

  return (
    <li className="rounded-lg border p-4" aria-label={`Resume ${resume.label}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <FileText className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
          <div className="min-w-0 space-y-1">
            {editing ? (
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (label.trim()) rename.mutate({ id: resume.id, label: label.trim() }, { onSuccess: () => setEditing(false) });
                }}
              >
                <Input aria-label="Resume name" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} className="h-8" />
                <Button size="sm" type="submit" disabled={!label.trim() || rename.isPending}>Save</Button>
                <Button size="sm" type="button" variant="ghost" onClick={() => { setEditing(false); setLabel(resume.label); }}>Cancel</Button>
              </form>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className="font-medium hover:underline" title="Rename" onClick={() => setEditing(true)}>
                  {resume.label}
                </button>
                {resume.is_default && <Badge>Default</Badge>}
                {resume.parse_status === "parsed" && <Badge variant="success">Read OK</Badge>}
                {resume.parse_status === "failed" && <Badge variant="destructive">Could not read</Badge>}
              </div>
            )}
            <p className="text-xs text-muted-foreground">
              {resume.original_filename} · {formatSize(resume.size_bytes)} · uploaded{" "}
              {new Date(resume.created_at).toLocaleDateString()}
            </p>
            {resume.parse_error && <p className="text-xs text-destructive">{resume.parse_error}</p>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {resume.parse_status === "parsed" && (
            <Button size="sm" variant={reviewing ? "secondary" : "default"} onClick={onReview}>
              {reviewing ? "Reviewing…" : "Review & add to profile"}
            </Button>
          )}
          <Button size="sm" variant="outline" asChild>
            <a href={downloadUrl(resume.id)} download>
              <Download />
              Download
            </a>
          </Button>
          {!resume.is_default && (
            <Button size="sm" variant="outline" disabled={setDefault.isPending} onClick={() => setDefault.mutate(resume.id)}>
              <Star />
              Make default
            </Button>
          )}
          <Button size="sm" variant="ghost" disabled={reparse.isPending} onClick={() => reparse.mutate(resume.id)}>
            <RefreshCw />
            Read again
          </Button>
          {confirmDelete ? (
            <>
              <Button size="sm" variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate(resume.id)}>
                Yes, delete
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
                Keep
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(true)}>
              Delete
            </Button>
          )}
        </div>
      </div>
      {confirmDelete && (
        <p className="mt-2 text-sm text-muted-foreground">
          Deleting removes the file. Items already added to your profile stay.
        </p>
      )}
      {err && <Alert className="mt-3">{errorMessage(err)}</Alert>}
    </li>
  );
}

export function ResumesPage() {
  const resumes = useResumes();
  const profile = useProfile();
  const [reviewId, setReviewId] = useState<string | null>(null);
  const detail = useResumeDetail(reviewId);
  const reviewing = reviewId && resumes.data?.some((r) => r.id === reviewId) ? reviewId : null;

  return (
    <>
      <PageHeader
        title="Resume Management"
        description="Upload your resumes. The app reads each one and suggests profile items; you choose what to keep."
      />
      <div className="flex flex-col gap-6">
        <UploadCard onUploaded={setReviewId} />

        <Card>
          <CardHeader>
            <CardTitle>Your resumes</CardTitle>
            <CardDescription>The default resume is attached to emails unless you pick another.</CardDescription>
          </CardHeader>
          <CardContent>
            {resumes.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
            {resumes.isError && <Alert>{errorMessage(resumes.error)}</Alert>}
            {resumes.data?.length === 0 && <p className="text-sm text-muted-foreground">No resumes yet. Upload one above.</p>}
            {resumes.data && resumes.data.length > 0 && (
              <ul className="flex flex-col gap-3">
                {resumes.data.map((r) => (
                  <ResumeRow
                    key={r.id}
                    resume={r}
                    reviewing={reviewing === r.id}
                    onReview={() => setReviewId(r.id)}
                  />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {reviewing && detail.isPending && <p className="text-sm text-muted-foreground">Loading what was found…</p>}
        {reviewing && detail.isError && <Alert>{errorMessage(detail.error)}</Alert>}
        {reviewing && detail.data?.extraction && profile.data && (
          <ReviewPanel
            key={detail.data.id}
            resumeId={detail.data.id}
            extraction={detail.data.extraction}
            profile={profile.data}
            onClose={() => setReviewId(null)}
          />
        )}
      </div>
    </>
  );
}
