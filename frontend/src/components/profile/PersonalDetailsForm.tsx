import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import {
  PERSONAL_FIELDS,
  type PersonalDetails,
  type PersonalField,
  type Profile,
  useSavePersonal,
} from "@/lib/profile";
import { cn } from "@/lib/utils";

type FieldSpec = { label: string; type?: string; hint?: string; placeholder?: string; wide?: boolean };

const SPEC: Record<PersonalField, FieldSpec> = {
  full_name: { label: "Full name" },
  email: { label: "Contact email", type: "email", hint: "Shown in your email signature." },
  phone: { label: "Phone", type: "tel", placeholder: "+91 …" },
  location: { label: "Location", placeholder: "City, Country" },
  college: { label: "College" },
  degree: { label: "Degree", placeholder: "e.g. B.Tech" },
  specialization: { label: "Specialization", placeholder: "e.g. Electronics and Communication" },
  graduation_year: { label: "Graduation year", placeholder: "e.g. 2027" },
  github_url: { label: "GitHub", type: "url", placeholder: "https://github.com/…" },
  linkedin_url: { label: "LinkedIn", type: "url", placeholder: "https://linkedin.com/in/…" },
  portfolio_url: { label: "Portfolio", type: "url", placeholder: "https://…", wide: true },
  summary: {
    label: "Short summary",
    wide: true,
    hint: "2–3 lines about you, in your own words. Emails may quote facts from it.",
  },
};

type Values = Record<PersonalField, string>;

function toValues(p: Profile): Values {
  return Object.fromEntries(
    PERSONAL_FIELDS.map((f) => [f, p[f] === null ? "" : String(p[f])]),
  ) as Values;
}

export function PersonalDetailsForm({ profile }: { profile: Profile }) {
  const [values, setValues] = useState<Values>(() => toValues(profile));
  const [saved, setSaved] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const save = useSavePersonal();

  const dirty = PERSONAL_FIELDS.some((f) => values[f] !== toValues(profile)[f]);

  function submit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    const year = values.graduation_year.trim();
    if (year && !/^\d{4}$/.test(year)) {
      setLocalError("Graduation year must be a 4-digit year.");
      return;
    }
    setLocalError(null);
    const body = Object.fromEntries(
      PERSONAL_FIELDS.map((f) => {
        const v = values[f].trim();
        if (!v) return [f, null];
        return [f, f === "graduation_year" ? Number(v) : v];
      }),
    ) as PersonalDetails;
    save.mutate(body, {
      onSuccess: (p) => {
        setValues(toValues(p));
        setSaved(true);
      },
    });
  }

  const error = localError ?? (save.error ? errorMessage(save.error) : null);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Personal details</CardTitle>
        <CardDescription>Used to fill application forms and sign your emails.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} noValidate aria-label="Personal details">
          <div className="grid gap-4 sm:grid-cols-2">
            {PERSONAL_FIELDS.map((f) => {
              const spec = SPEC[f];
              const id = `profile-${f}`;
              const onChange = (v: string) => {
                setSaved(false);
                setValues((s) => ({ ...s, [f]: v }));
              };
              return (
                <FormField
                  key={f}
                  id={id}
                  label={spec.label}
                  hint={spec.hint}
                  className={cn(spec.wide && "sm:col-span-2")}
                >
                  {f === "summary" ? (
                    <Textarea id={id} value={values[f]} onChange={(e) => onChange(e.target.value)} rows={3} />
                  ) : (
                    <Input
                      id={id}
                      type={spec.type ?? "text"}
                      inputMode={f === "graduation_year" ? "numeric" : undefined}
                      placeholder={spec.placeholder}
                      value={values[f]}
                      onChange={(e) => onChange(e.target.value)}
                    />
                  )}
                </FormField>
              );
            })}
          </div>
          {error && <Alert className="mt-4">{error}</Alert>}
          {saved && !dirty && (
            <Alert variant="success" className="mt-4">
              Saved.
            </Alert>
          )}
          <div className="mt-4 flex items-center gap-3">
            <Button type="submit" disabled={save.isPending || !dirty}>
              {save.isPending ? "Saving…" : "Save details"}
            </Button>
            {dirty && <span className="text-sm text-muted-foreground">You have unsaved changes.</span>}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
