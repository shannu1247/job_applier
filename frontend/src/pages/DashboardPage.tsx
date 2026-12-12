import { Link } from "react-router";

import { PageHeader } from "@/components/layout/PageHeader";
import { SystemStatus } from "@/components/SystemStatus";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useSummary } from "@/lib/analytics";
import { NAV_ITEMS } from "@/lib/navigation";
import { KpiRow } from "@/pages/AnalyticsPage";

const QUICK_ACTIONS = ["/analyzer", "/cold-email", "/apply", "/excel"];

function NeedsYou() {
  const s = useSummary().data;
  if (!s) return null;
  const items = [
    s.needs_check > 0 && {
      to: "/emails",
      text: s.needs_check === 1
        ? "1 send or submission needs you to check what happened"
        : `${s.needs_check} sends or submissions need you to check what happened`,
    },
    s.followups_due > 0 && { to: "/follow-ups", text: `${s.followups_due} follow-up${s.followups_due === 1 ? " is" : "s are"} due` },
  ].filter(Boolean) as { to: string; text: string }[];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Needs you</CardTitle>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing waiting for you.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {items.map((i) => (
              <li key={i.to}>
                <Link to={i.to} className="underline">
                  {i.text}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export function DashboardPage() {
  const actions = NAV_ITEMS.filter((n) => QUICK_ACTIONS.includes(n.path));

  return (
    <>
      <PageHeader
        title="Welcome back"
        description="Your personal job-hunting assistant. Nothing is sent or submitted without your approval."
      />
      <div className="flex flex-col gap-4">
        <KpiRow />
        <div className="grid gap-4 md:grid-cols-2">
          <NeedsYou />
          <Card>
            <CardHeader>
              <CardTitle>Quick actions</CardTitle>
              <CardDescription>Start where you need to.</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {actions.map(({ path, label, icon: Icon }) => (
                <Button key={path} variant="outline" asChild>
                  <Link to={path}>
                    <Icon />
                    {label}
                  </Link>
                </Button>
              ))}
            </CardContent>
          </Card>
          <SystemStatus />
        </div>
        <p className="text-sm text-muted-foreground">
          More charts on the <Link to="/analytics" className="underline">Analytics</Link> page.
        </p>
      </div>
    </>
  );
}
