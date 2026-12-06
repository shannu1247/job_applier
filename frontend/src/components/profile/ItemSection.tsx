import { Pencil, Plus } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input, Select, Textarea } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { type CollectionKey, type Source, useDeleteItem, useSaveItem } from "@/lib/profile";
import { cn } from "@/lib/utils";

export type FieldDef = {
  name: string;
  label: string;
  /** csv = comma-separated list; lines = one entry per line. */
  kind: "text" | "textarea" | "number" | "date" | "url" | "select" | "csv" | "lines";
  required?: boolean;
  options?: { value: string; label: string }[];
  hint?: string;
  placeholder?: string;
  /** Take the full row in the two-column form. */
  wide?: boolean;
};

export type Item = { id: string; source: Source } & Record<string, unknown>;

export type SectionDef = {
  key: CollectionKey;
  title: string;
  description: string;
  singular: string;
  fields: FieldDef[];
  /** chips = compact tags (skills); list = one row per item. */
  layout?: "chips" | "list";
  /** Plain-text name, used in button labels for screen readers. */
  name: (item: Item) => string;
  render: (item: Item) => { title: ReactNode; subtitle?: ReactNode; body?: ReactNode };
};

export type Values = Record<string, string>;

export function toFormValues(fields: FieldDef[], item?: Item): Values {
  const values: Values = {};
  for (const f of fields) {
    const v = item?.[f.name];
    if (Array.isArray(v)) values[f.name] = v.join(f.kind === "lines" ? "\n" : ", ");
    else if (v === null || v === undefined) values[f.name] = f.kind === "select" ? (f.options?.[0]?.value ?? "") : "";
    else values[f.name] = String(v);
  }
  return values;
}

/** Convert form strings to the API shape; returns errors instead when invalid. */
export function fromFormValues(
  fields: FieldDef[],
  values: Values,
): { body: Record<string, unknown>; errors: string[] } {
  const body: Record<string, unknown> = {};
  const errors: string[] = [];
  for (const f of fields) {
    const raw = (values[f.name] ?? "").trim();
    if (f.required && !raw) {
      errors.push(`${f.label} is required.`);
      continue;
    }
    if (f.kind === "csv" || f.kind === "lines") {
      const sep = f.kind === "csv" ? "," : "\n";
      body[f.name] = raw.split(sep).map((s) => s.trim()).filter(Boolean);
    } else if (f.kind === "number") {
      if (!raw) body[f.name] = null;
      else if (!/^\d+$/.test(raw)) errors.push(`${f.label} must be a whole number.`);
      else body[f.name] = Number(raw);
    } else {
      body[f.name] = raw || null;
    }
  }
  return { body, errors };
}

/** The inputs for one item, in a two-column grid. Shared with the resume review screen. */
export function FieldInputs({
  fields,
  values,
  prefix,
  onChange,
}: {
  fields: FieldDef[];
  values: Values;
  prefix: string;
  onChange: (name: string, value: string) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {fields.map((f) => {
        const id = `${prefix}-${f.name}`;
        const common = {
          id,
          value: values[f.name] ?? "",
          placeholder: f.placeholder,
          "aria-required": f.required || undefined,
        };
        const set = (v: string) => onChange(f.name, v);
        let control: ReactNode;
        if (f.kind === "textarea" || f.kind === "lines") {
          control = <Textarea {...common} onChange={(e) => set(e.target.value)} />;
        } else if (f.kind === "select") {
          control = (
            <Select {...common} onChange={(e) => set(e.target.value)}>
              {f.options?.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </Select>
          );
        } else {
          const type = f.kind === "date" ? "date" : f.kind === "url" ? "url" : "text";
          control = (
            <Input
              {...common}
              type={type}
              inputMode={f.kind === "number" ? "numeric" : undefined}
              onChange={(e) => set(e.target.value)}
            />
          );
        }
        const wide = f.wide || f.kind === "textarea" || f.kind === "lines";
        return (
          <FormField
            key={f.name}
            id={id}
            label={f.required ? `${f.label} *` : f.label}
            hint={f.hint}
            className={cn(wide && "sm:col-span-2")}
          >
            {control}
          </FormField>
        );
      })}
    </div>
  );
}

function ItemEditor({
  section,
  item,
  onDone,
}: {
  section: SectionDef;
  item?: Item;
  onDone: () => void;
}) {
  const [values, setValues] = useState<Values>(() => toFormValues(section.fields, item));
  const [localErrors, setLocalErrors] = useState<string[]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const save = useSaveItem(section.key);
  const remove = useDeleteItem(section.key);
  const prefix = `${section.key}-${item?.id ?? "new"}`;

  function submit(e: FormEvent) {
    e.preventDefault();
    const { body, errors } = fromFormValues(section.fields, values);
    setLocalErrors(errors);
    if (errors.length) return;
    save.mutate({ id: item?.id, body }, { onSuccess: onDone });
  }

  const busy = save.isPending || remove.isPending;
  const error = localErrors.length
    ? localErrors.join(" ")
    : save.error
      ? errorMessage(save.error)
      : remove.error
        ? errorMessage(remove.error)
        : null;

  return (
    <form
      onSubmit={submit}
      noValidate
      aria-label={item ? `Edit ${section.singular}` : `New ${section.singular}`}
      className="rounded-lg border bg-muted/30 p-4"
    >
      <FieldInputs
        fields={section.fields}
        values={values}
        prefix={prefix}
        onChange={(name, v) => setValues((s) => ({ ...s, [name]: v }))}
      />
      {error && <Alert className="mt-3">{error}</Alert>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={busy}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone} disabled={busy}>
          Cancel
        </Button>
        {item && (
          <div className="ml-auto flex items-center gap-2">
            {confirmDelete ? (
              <>
                <span className="text-sm text-muted-foreground">Delete for good?</span>
                <Button
                  type="button"
                  size="sm"
                  variant="destructive"
                  disabled={busy}
                  onClick={() => remove.mutate(item.id, { onSuccess: onDone })}
                >
                  Yes, delete
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
                  Keep
                </Button>
              </>
            ) : (
              <Button type="button" size="sm" variant="outline" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            )}
          </div>
        )}
      </div>
    </form>
  );
}

function SourceBadge({ source }: { source: Source }) {
  return source === "resume" ? <Badge variant="muted">From resume</Badge> : null;
}

export function ItemSection({ section, items }: { section: SectionDef; items: Item[] }) {
  // null = nothing open, "new" = add form, otherwise the id being edited.
  const [editing, setEditing] = useState<string | null>(null);
  const close = () => setEditing(null);

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <CardTitle>
            {section.title} <span className="font-normal text-muted-foreground">({items.length})</span>
          </CardTitle>
          <CardDescription>{section.description}</CardDescription>
        </div>
        <Button size="sm" variant="outline" onClick={() => setEditing("new")} disabled={editing === "new"}>
          <Plus />
          Add {section.singular}
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {editing === "new" && <ItemEditor section={section} onDone={close} />}
        {items.length === 0 && editing !== "new" && (
          <p className="text-sm text-muted-foreground">Nothing added yet.</p>
        )}

        {section.layout === "chips" ? (
          <>
            {editing && editing !== "new" && (
              <ItemEditor
                key={editing}
                section={section}
                item={items.find((i) => i.id === editing)}
                onDone={close}
              />
            )}
            {items.length > 0 && (
              <ul className="flex flex-wrap gap-2">
                {items.map((item) => {
                  const r = section.render(item);
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => setEditing(item.id)}
                        aria-label={`Edit ${section.singular} ${section.name(item)}`}
                        className={cn(
                          "inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-sm hover:bg-accent",
                          editing === item.id && "ring-2 ring-ring",
                        )}
                      >
                        {r.title}
                        {r.subtitle && <span className="text-xs text-muted-foreground">{r.subtitle}</span>}
                        {item.source === "resume" && <span className="text-xs text-muted-foreground">· resume</span>}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        ) : (
          <ul className="flex flex-col gap-3">
            {items.map((item) => {
              if (editing === item.id) {
                return (
                  <li key={item.id}>
                    <ItemEditor section={section} item={item} onDone={close} />
                  </li>
                );
              }
              const r = section.render(item);
              return (
                <li key={item.id} className="flex items-start justify-between gap-3 rounded-lg border p-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2 font-medium">
                      {r.title}
                      <SourceBadge source={item.source} />
                    </div>
                    {r.subtitle && <div className="text-sm text-muted-foreground">{r.subtitle}</div>}
                    {r.body && <div className="text-sm">{r.body}</div>}
                  </div>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Edit ${section.singular} ${section.name(item)}`}
                    onClick={() => setEditing(item.id)}
                  >
                    <Pencil />
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
