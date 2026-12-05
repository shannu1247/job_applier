import { Construction } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Card, CardContent } from "@/components/ui/card";
import type { NavItem } from "@/lib/navigation";

/** Shown for pages whose roadmap phase has not been built yet. */
export function UpcomingPage({ item }: { item: NavItem }) {
  return (
    <>
      <PageHeader title={item.label} description={item.description} />
      <Card>
        <CardContent className="flex items-center gap-3 p-6 text-sm text-muted-foreground">
          <Construction className="size-5" />
          This page is built in Phase {item.phase} of the roadmap.
        </CardContent>
      </Card>
    </>
  );
}
