import { Link } from "react-router";

import { PageHeader } from "@/components/layout/PageHeader";
import { SystemStatus } from "@/components/SystemStatus";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NAV_ITEMS } from "@/lib/navigation";

const QUICK_ACTIONS = ["/analyzer", "/cold-email", "/apply", "/excel"];

export function DashboardPage() {
  const actions = NAV_ITEMS.filter((n) => QUICK_ACTIONS.includes(n.path));

  return (
    <>
      <PageHeader
        title="Welcome back"
        description="Your personal job-hunting assistant. Nothing is sent or submitted without your approval."
      />
      <div className="grid gap-4 md:grid-cols-2">
        <SystemStatus />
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
      </div>
      <p className="mt-6 text-sm text-muted-foreground">
        Application statistics, recent applications and charts arrive in Phase 12.
      </p>
    </>
  );
}
