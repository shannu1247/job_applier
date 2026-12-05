import { Navigate, Outlet, useLocation } from "react-router";

import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { useMe } from "@/lib/auth";

/** Renders the app only for a logged-in user; otherwise goes to /login. */
export function RequireAuth() {
  const me = useMe();
  const location = useLocation();

  if (me.isPending) {
    return <p className="p-8 text-sm text-muted-foreground">Loading…</p>;
  }
  if (me.isError) {
    return (
      <div className="mx-auto max-w-md space-y-3 p-8">
        <Alert>{errorMessage(me.error)}</Alert>
        <Button variant="outline" onClick={() => me.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  if (!me.data) {
    const from = location.pathname + location.search;
    return <Navigate to="/login" replace state={{ from }} />;
  }
  return <Outlet />;
}
