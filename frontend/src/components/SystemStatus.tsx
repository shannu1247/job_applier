import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiGet, type Readiness } from "@/lib/api";

const LABELS: Record<string, string> = { database: "Database", redis: "Task queue" };

/** Live check of the backend: API, Postgres and Redis. */
export function SystemStatus() {
  const { data, error, isPending } = useQuery({
    queryKey: ["health", "ready"],
    queryFn: async () => {
      try {
        return await apiGet<Readiness>("/health/ready");
      } catch (e) {
        // 503 still carries the per-check result; show it instead of a blank error.
        if (e instanceof ApiError && e.status === 503 && e.body) return e.body as Readiness;
        throw e;
      }
    },
    refetchInterval: 15_000,
    retry: false,
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>System status</CardTitle>
        <CardDescription>Backend services this app needs.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {isPending && <Badge variant="muted">Checking…</Badge>}
        {error && <Badge variant="destructive">API unreachable</Badge>}
        {data && (
          <>
            <Badge variant="success">API: ok</Badge>
            {Object.entries(data.checks).map(([name, status]) => (
              <Badge key={name} variant={status === "ok" ? "success" : "destructive"}>
                {LABELS[name] ?? name}: {status}
              </Badge>
            ))}
          </>
        )}
      </CardContent>
    </Card>
  );
}
