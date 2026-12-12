import { useState } from "react";

import { DataTable, MeterList, RankedBars, StackedColumns, StatTile, VIZ } from "@/components/charts/charts";
import { PageHeader } from "@/components/layout/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Select } from "@/components/ui/form";
import {
  METHOD_LABEL,
  STATUS_LABEL,
  type WeekPoint,
  useByMethod,
  useStatusBreakdown,
  useSummary,
  useTimeseries,
} from "@/lib/analytics";
import { errorMessage } from "@/lib/api";

const pct = (v: number | null) => (v === null ? "–" : `${v}%`);
const weekLabel = (w: WeekPoint) =>
  new Date(`${w.week_start}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export function KpiRow() {
  const s = useSummary();
  if (s.isError) return <Alert>{errorMessage(s.error)}</Alert>;
  const d = s.data;
  if (!d) return null;
  return (
    <section aria-label="Key numbers" className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <StatTile label="Applied" value={d.applied} sub={`${d.applied_last_7_days} in the last 7 days`} />
      <StatTile label="Response rate" value={pct(d.response_rate)} sub={`${d.responded} of ${d.applied} answered`} />
      <StatTile label="Interviews" value={d.interviews} sub={`${pct(d.interview_rate)} of applied`} />
      <StatTile label="Waiting for an answer" value={d.awaiting} sub={`${d.selected} selected · ${d.rejected} rejected`} />
    </section>
  );
}

const SERIES = [
  { key: "cold_email" as const, label: "Cold email", color: VIZ.series1 },
  { key: "website" as const, label: "Website", color: VIZ.series2 },
];

function Weekly() {
  const [weeks, setWeeks] = useState(12);
  const ts = useTimeseries(weeks);
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div>
          <CardTitle>Applications per week</CardTitle>
          <CardDescription>Only applications that went out: emails Gmail accepted and confirmed submissions.</CardDescription>
        </div>
        <Select aria-label="Time range" className="w-36" value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>
          <option value={4}>Last 4 weeks</option>
          <option value={12}>Last 12 weeks</option>
          <option value={26}>Last 26 weeks</option>
          <option value={52}>Last 52 weeks</option>
        </Select>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {ts.isError && <Alert>{errorMessage(ts.error)}</Alert>}
        {ts.data && (
          <>
            <StackedColumns data={ts.data} series={SERIES} xKey="week_start" xLabel={weekLabel}
              title={`Applications per week, last ${weeks} weeks, by method`} />
            <DataTable
              caption="Applications per week"
              head={["Week of", "Cold email", "Website", "Answered so far"]}
              rows={ts.data.map((w) => [weekLabel(w), w.cold_email, w.website, w.responded])}
            />
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Statuses() {
  const q = useStatusBreakdown();
  const rows = (q.data ?? []).map((r) => ({ name: STATUS_LABEL[r.status] ?? r.status, value: r.count }));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Where every application stands</CardTitle>
        <CardDescription>Your outcome if you set one, otherwise the app's progress.</CardDescription>
      </CardHeader>
      <CardContent>
        {q.isError && <Alert>{errorMessage(q.error)}</Alert>}
        {q.data && rows.length === 0 && <p className="text-sm text-muted-foreground">No applications yet.</p>}
        {rows.length > 0 && <RankedBars rows={rows} label="Applications by status" />}
      </CardContent>
    </Card>
  );
}

function Methods() {
  const q = useByMethod();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Response rate by method</CardTitle>
        <CardDescription>Answered (any outcome except Pending and No Response) out of applied.</CardDescription>
      </CardHeader>
      <CardContent>
        {q.isError && <Alert>{errorMessage(q.error)}</Alert>}
        {q.data && (
          <MeterList
            label="Response rate by method"
            rows={q.data.map((m) => ({
              name: METHOD_LABEL[m.method] ?? m.method,
              percent: m.response_rate,
              detail: `${m.responded} of ${m.applied} answered`,
            }))}
          />
        )}
        {q.data && (
          <p className="mt-3 text-xs text-muted-foreground">
            {q.data.map((m) => `${METHOD_LABEL[m.method] ?? m.method}: ${m.responded} of ${m.applied}`).join(" · ")}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

export function AnalyticsPage() {
  return (
    <>
      <PageHeader title="Analytics" description="Response and conversion rates from your own applications." />
      <div className="flex flex-col gap-6">
        <KpiRow />
        <Weekly />
        <div className="grid gap-6 lg:grid-cols-2">
          <Statuses />
          <Methods />
        </div>
      </div>
    </>
  );
}
