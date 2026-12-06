import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";

import {
  FieldInputs,
  fromFormValues,
  type Item,
  type SectionDef,
  toFormValues,
  type Values,
} from "@/components/profile/ItemSection";
import { SECTIONS } from "@/components/profile/sections";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Input, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import type { CollectionKey, Profile } from "@/lib/profile";
import {
  type ApplyBody,
  type ApplyResult,
  type DraftPersonal,
  type Extraction,
  useApplyToProfile,
} from "@/lib/resumes";
import { cn } from "@/lib/utils";

const PERSONAL_LABELS: Record<keyof DraftPersonal, string> = {
  full_name: "Full name",
  email: "Contact email",
  phone: "Phone",
  github_url: "GitHub",
  linkedin_url: "LinkedIn",
  portfolio_url: "Portfolio",
  summary: "Short summary",
};

type ListKey = Exclude<CollectionKey, "skills">;
const LIST_KEYS: ListKey[] = ["projects", "experiences", "educations", "achievements"];

const norm = (v: unknown) => String(v ?? "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");

/** Same "already in profile" rule as the server, so the defaults match what it will skip. */
const DUP_KEY: Record<ListKey, (i: Record<string, unknown>) => string> = {
  projects: (i) => norm(i.title),
  experiences: (i) => `${norm(i.company)}|${norm(i.role)}`,
  educations: (i) => `${norm(i.institution)}|${norm(i.degree)}`,
  achievements: (i) => norm(i.title),
};

type DraftItem = { checked: boolean; dup: boolean; open: boolean; values: Values };

function sectionFor(key: CollectionKey): SectionDef {
  return SECTIONS.find((s) => s.key === key)!;
}

function plural(n: number, word: string) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

export function summarize(r: ApplyResult): string {
  const names: Record<string, string> = {
    skills: "skill",
    projects: "project",
    experiences: "experience",
    educations: "education",
    achievements: "achievement",
  };
  const added = Object.entries(r.added)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => plural(n, names[k]));
  if (r.personal_updated.length) added.unshift(plural(r.personal_updated.length, "detail"));
  const skipped = Object.values(r.skipped).reduce((a, b) => a + b, 0);
  let text = added.length ? `Added ${added.join(", ")}.` : "Nothing new was added.";
  if (skipped) text += ` Skipped ${plural(skipped, "item")} already in your profile.`;
  return text;
}

export function ReviewPanel({
  resumeId,
  extraction,
  profile,
  onClose,
}: {
  resumeId: string;
  extraction: Extraction;
  profile: Profile;
  onClose: () => void;
}) {
  const apply = useApplyToProfile(resumeId);
  const [errors, setErrors] = useState<string[]>([]);

  // Personal details: tick by default only where your profile is still empty.
  const personalKeys = (Object.keys(PERSONAL_LABELS) as (keyof DraftPersonal)[]).filter(
    (k) => extraction.personal[k],
  );
  const [personal, setPersonal] = useState(() =>
    Object.fromEntries(
      personalKeys.map((k) => [k, { checked: !profile[k], value: extraction.personal[k] ?? "" }]),
    ),
  );

  const haveSkills = useMemo(
    () => new Set(profile.skills.flatMap((s) => [s.canonical_name, norm(s.name)])),
    [profile.skills],
  );
  const [skills, setSkills] = useState(() =>
    extraction.skills.map((s) => ({ ...s, dup: haveSkills.has(norm(s.name)) })).map((s) => ({
      ...s,
      checked: !s.dup,
    })),
  );

  const [lists, setLists] = useState<Record<ListKey, DraftItem[]>>(() => {
    const out = {} as Record<ListKey, DraftItem[]>;
    for (const key of LIST_KEYS) {
      const have = new Set(profile[key].map((i) => DUP_KEY[key](i as Record<string, unknown>)));
      out[key] = extraction[key].map((draft) => {
        const dup = have.has(DUP_KEY[key](draft));
        return {
          checked: !dup,
          dup,
          open: false,
          values: toFormValues(sectionFor(key).fields, draft as Item),
        };
      });
    }
    return out;
  });

  function updateItem(key: ListKey, i: number, patch: Partial<DraftItem>) {
    setLists((s) => ({ ...s, [key]: s[key].map((it, j) => (j === i ? { ...it, ...patch } : it)) }));
  }

  const allSkillsOn = skills.every((s) => s.checked || s.dup);
  const selected =
    Object.values(personal).filter((p) => p.checked).length +
    skills.filter((s) => s.checked).length +
    LIST_KEYS.reduce((n, k) => n + lists[k].filter((i) => i.checked).length, 0);

  function submit() {
    const problems: string[] = [];
    const body: ApplyBody = {
      personal: {},
      skills: skills
        .filter((s) => s.checked)
        .map(({ name, category, proficiency }) => ({ name, category, proficiency })),
      projects: [],
      experiences: [],
      educations: [],
      achievements: [],
    };
    for (const [k, p] of Object.entries(personal)) {
      if (p.checked && p.value.trim()) body.personal[k as keyof DraftPersonal] = p.value.trim();
    }
    for (const key of LIST_KEYS) {
      const section = sectionFor(key);
      lists[key].forEach((item, i) => {
        if (!item.checked) return;
        const { body: values, errors: errs } = fromFormValues(section.fields, item.values);
        if (errs.length) {
          problems.push(`${section.title} #${i + 1}: ${errs.join(" ")}`);
          updateItem(key, i, { open: true });
        } else {
          body[key].push(values);
        }
      });
    }
    setErrors(problems);
    if (problems.length === 0) apply.mutate(body);
  }

  return (
    <Card className="border-primary/40">
      <CardHeader>
        <CardTitle>Review what was found</CardTitle>
        <CardDescription>
          Tick what to add to your profile and fix anything that was read wrong. Nothing is saved until
          you press the button at the bottom. Existing profile items are never changed.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        {extraction.warnings.map((w) => (
          <Alert key={w} variant="info">
            {w}
          </Alert>
        ))}

        {personalKeys.length > 0 && (
          <section aria-label="Found personal details" className="space-y-2">
            <h4 className="text-sm font-semibold">Personal details</h4>
            {personalKeys.map((k) => {
              const p = personal[k];
              const current = profile[k];
              const same = current !== null && norm(current) === norm(p.value);
              const id = `review-personal-${k}`;
              return (
                <div key={k} className="grid gap-2 rounded-lg border p-3 sm:grid-cols-[auto_9rem_1fr]">
                  <input
                    type="checkbox"
                    aria-label={`Use ${PERSONAL_LABELS[k]}`}
                    className="mt-2 size-4"
                    checked={p.checked}
                    disabled={same}
                    onChange={(e) => setPersonal((s) => ({ ...s, [k]: { ...p, checked: e.target.checked } }))}
                  />
                  <label htmlFor={id} className="pt-1.5 text-sm font-medium">
                    {PERSONAL_LABELS[k]}
                  </label>
                  <div className="space-y-1">
                    {k === "summary" ? (
                      <Textarea id={id} value={p.value} rows={2}
                        onChange={(e) => setPersonal((s) => ({ ...s, [k]: { ...p, value: e.target.value } }))} />
                    ) : (
                      <Input id={id} value={p.value}
                        onChange={(e) => setPersonal((s) => ({ ...s, [k]: { ...p, value: e.target.value } }))} />
                    )}
                    <p className="text-xs text-muted-foreground">
                      {same
                        ? "Same as your profile."
                        : current
                          ? `Your profile has: ${String(current)} (ticking replaces it)`
                          : "Empty in your profile."}
                    </p>
                  </div>
                </div>
              );
            })}
          </section>
        )}

        {skills.length > 0 && (
          <section aria-label="Found skills" className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-semibold">Skills ({skills.filter((s) => s.checked).length} ticked)</h4>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setSkills((all) => all.map((x) => ({ ...x, checked: !x.dup && !allSkillsOn })))}
              >
                {allSkillsOn ? "Untick all" : "Tick all"}
              </Button>
            </div>
            <ul className="flex flex-wrap gap-2">
              {skills.map((s, i) => (
                <li key={s.name}>
                  <label
                    className={cn(
                      "inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
                      s.checked && "border-primary bg-primary/10",
                      s.dup && "cursor-default opacity-60",
                    )}
                  >
                    <input
                      type="checkbox"
                      className="size-3.5"
                      checked={s.checked}
                      disabled={s.dup}
                      onChange={(e) =>
                        setSkills((all) => all.map((x, j) => (j === i ? { ...x, checked: e.target.checked } : x)))
                      }
                    />
                    {s.name}
                    {s.dup && <span className="text-xs">(already in profile)</span>}
                  </label>
                </li>
              ))}
            </ul>
          </section>
        )}

        {LIST_KEYS.map((key) => {
          const section = sectionFor(key);
          const items = lists[key];
          if (items.length === 0) return null;
          return (
            <section key={key} aria-label={`Found ${section.title.toLowerCase()}`} className="space-y-2">
              <h4 className="text-sm font-semibold">{section.title}</h4>
              {items.map((item, i) => {
                const preview = fromFormValues(section.fields, item.values).body;
                const shown = section.render({ id: `draft-${i}`, source: "resume", ...preview });
                const name = section.name({ id: "", source: "resume", ...preview }) || `#${i + 1}`;
                return (
                  <div key={i} className={cn("rounded-lg border p-3", item.dup && "opacity-70")}>
                    <div className="flex items-start gap-3">
                      <input
                        type="checkbox"
                        className="mt-1 size-4"
                        aria-label={`Add ${section.singular} ${name}`}
                        checked={item.checked}
                        onChange={(e) => updateItem(key, i, { checked: e.target.checked })}
                      />
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2 font-medium">
                          {shown.title}
                          {item.dup && <Badge variant="muted">Already in profile</Badge>}
                        </div>
                        {shown.subtitle && <div className="text-sm text-muted-foreground">{shown.subtitle}</div>}
                        {shown.body && <div className="text-sm">{shown.body}</div>}
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-expanded={item.open}
                        aria-label={`${item.open ? "Close" : "Edit"} ${section.singular} ${name}`}
                        onClick={() => updateItem(key, i, { open: !item.open })}
                      >
                        {item.open ? <ChevronUp /> : <ChevronDown />}
                        {item.open ? "Done" : "Edit"}
                      </Button>
                    </div>
                    {item.open && (
                      <div className="mt-3 border-t pt-3">
                        <FieldInputs
                          fields={section.fields}
                          values={item.values}
                          prefix={`review-${key}-${i}`}
                          onChange={(n, v) => updateItem(key, i, { values: { ...item.values, [n]: v } })}
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </section>
          );
        })}

        {errors.length > 0 && <Alert>Fix these first: {errors.join(" ")}</Alert>}
        {apply.error && <Alert>{errorMessage(apply.error)}</Alert>}
        {apply.data && (
          <Alert variant="success">
            {summarize(apply.data)}{" "}
            <Link to="/profile" className="font-medium underline">
              Open My Profile
            </Link>
          </Alert>
        )}
        <div className="flex flex-wrap gap-2">
          <Button onClick={submit} disabled={selected === 0 || apply.isPending}>
            {apply.isPending ? "Adding…" : `Add ${plural(selected, "selected item")} to profile`}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
