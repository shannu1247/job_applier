import { Badge } from "@/components/ui/badge";

import type { Item, SectionDef } from "./ItemSection";

const str = (v: unknown) => (typeof v === "string" && v ? v : null);
const list = (v: unknown) => (Array.isArray(v) ? (v as string[]) : []);

function Tags({ values }: { values: string[] }) {
  if (!values.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {values.map((t) => (
        <Badge key={t} variant="muted">
          {t}
        </Badge>
      ))}
    </div>
  );
}

function range(a: unknown, b: unknown, open = "present") {
  const start = a ?? null;
  const end = b ?? null;
  if (!start && !end) return null;
  return `${start ?? "?"} – ${end ?? open}`;
}

const SKILL_CATEGORIES = [
  { value: "language", label: "Programming language" },
  { value: "framework", label: "Framework / library" },
  { value: "tool", label: "Tool / platform" },
  { value: "concept", label: "Concept / area" },
  { value: "other", label: "Other" },
];
const categoryLabel = (v: unknown) => SKILL_CATEGORIES.find((c) => c.value === v)?.label ?? "Other";

export const SECTIONS: SectionDef[] = [
  {
    key: "skills",
    title: "Skills",
    singular: "skill",
    description: "Only skills you really have. Matching and emails use this list.",
    layout: "chips",
    fields: [
      { name: "name", label: "Skill", kind: "text", required: true, placeholder: "e.g. Python" },
      { name: "category", label: "Category", kind: "select", options: SKILL_CATEGORIES },
      { name: "proficiency", label: "Level", kind: "text", placeholder: "e.g. Advanced", hint: "Optional." },
    ],
    name: (i) => String(i.name),
    render: (i) => ({ title: String(i.name), subtitle: categoryLabel(i.category) }),
  },
  {
    key: "projects",
    title: "Projects",
    singular: "project",
    description: "What you built, with what, and what it achieved.",
    fields: [
      { name: "title", label: "Title", kind: "text", required: true, wide: true },
      { name: "description", label: "Description", kind: "textarea" },
      { name: "tech_stack", label: "Tech stack", kind: "csv", hint: "Separate with commas.", placeholder: "React, FastAPI, Postgres" },
      { name: "url", label: "Link", kind: "url", placeholder: "https://github.com/…" },
      { name: "highlights", label: "Highlights", kind: "lines", hint: "One per line. Real results only." },
    ],
    name: (i) => String(i.title),
    render: (i: Item) => ({
      title: str(i.url) ? (
        <a href={String(i.url)} target="_blank" rel="noreferrer" className="hover:underline">
          {String(i.title)}
        </a>
      ) : (
        String(i.title)
      ),
      subtitle: str(i.description),
      body: (
        <>
          <Tags values={list(i.tech_stack)} />
          {list(i.highlights).length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-muted-foreground">
              {list(i.highlights).map((h) => (
                <li key={h}>{h}</li>
              ))}
            </ul>
          )}
        </>
      ),
    }),
  },
  {
    key: "experiences",
    title: "Experience",
    singular: "experience",
    description: "Internships and jobs.",
    fields: [
      { name: "kind", label: "Type", kind: "select", options: [{ value: "internship", label: "Internship" }, { value: "job", label: "Job" }] },
      { name: "company", label: "Company", kind: "text", required: true },
      { name: "role", label: "Role", kind: "text", required: true },
      { name: "location", label: "Location", kind: "text" },
      { name: "start_date", label: "Start date", kind: "date" },
      { name: "end_date", label: "End date", kind: "date", hint: "Leave empty if ongoing." },
      { name: "description", label: "What you did", kind: "textarea" },
      { name: "tech_stack", label: "Tech stack", kind: "csv", hint: "Separate with commas.", wide: true },
    ],
    name: (i) => `${String(i.role)} at ${String(i.company)}`,
    render: (i) => ({
      title: (
        <>
          {String(i.role)} · {String(i.company)}
          <Badge variant="default">{i.kind === "job" ? "Job" : "Internship"}</Badge>
        </>
      ),
      subtitle: [range(i.start_date, i.end_date), str(i.location)].filter(Boolean).join(" · ") || null,
      body: (
        <>
          {str(i.description) && <p className="text-muted-foreground">{String(i.description)}</p>}
          <Tags values={list(i.tech_stack)} />
        </>
      ),
    }),
  },
  {
    key: "educations",
    title: "Education",
    singular: "education",
    description: "Degrees and schools.",
    fields: [
      { name: "institution", label: "Institution", kind: "text", required: true, wide: true },
      { name: "degree", label: "Degree", kind: "text", placeholder: "e.g. B.Tech" },
      { name: "field", label: "Field of study", kind: "text" },
      { name: "start_year", label: "Start year", kind: "number" },
      { name: "end_year", label: "End year", kind: "number", hint: "Expected year is fine." },
      { name: "grade", label: "Grade / CGPA", kind: "text" },
    ],
    name: (i) => String(i.institution),
    render: (i) => ({
      title: String(i.institution),
      subtitle:
        [[str(i.degree), str(i.field)].filter(Boolean).join(", "), range(i.start_year, i.end_year, "?"), str(i.grade)]
          .filter(Boolean)
          .join(" · ") || null,
    }),
  },
  {
    key: "achievements",
    title: "Achievements",
    singular: "achievement",
    description: "Awards, rankings, certifications, hackathons.",
    fields: [
      { name: "title", label: "Title", kind: "text", required: true },
      { name: "achieved_on", label: "Date", kind: "date" },
      { name: "description", label: "Details", kind: "textarea" },
    ],
    name: (i) => String(i.title),
    render: (i) => ({ title: String(i.title), subtitle: str(i.achieved_on), body: str(i.description) }),
  },
];
