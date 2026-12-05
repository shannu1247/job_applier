import { Briefcase } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, FormField, Input } from "@/components/ui/form";
import { ApiError, errorMessage } from "@/lib/api";
import { useLogin, useMe } from "@/lib/auth";

function safeRedirect(from: unknown): string {
  // Only same-app paths, never "//evil.com" or a full URL.
  return typeof from === "string" && from.startsWith("/") && !from.startsWith("//") ? from : "/";
}

export function LoginPage() {
  const me = useMe();
  const login = useLogin();
  const navigate = useNavigate();
  const location = useLocation();
  const target = safeRedirect((location.state as { from?: unknown } | null)?.from);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (me.data) return <Navigate to={target} replace />;

  function submit(e: FormEvent) {
    e.preventDefault();
    login.mutate(
      { email: email.trim(), password },
      { onSuccess: () => navigate(target, { replace: true }) },
    );
  }

  let error: string | null = null;
  if (login.error) {
    const status = login.error instanceof ApiError ? login.error.status : 0;
    error =
      status === 401
        ? "Wrong email or password."
        : status === 422
          ? "Enter a valid email address."
          : errorMessage(login.error);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/40 p-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="items-center text-center">
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Briefcase className="size-5" />
          </div>
          <CardTitle className="text-xl">Log in to Job Applier</CardTitle>
          <CardDescription>Your personal job-hunting assistant.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
            <FormField id="email" label="Email">
              <Input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </FormField>
            <FormField id="password" label="Password">
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </FormField>
            {error && <Alert>{error}</Alert>}
            <Button type="submit" disabled={login.isPending || !email || !password}>
              {login.isPending ? "Logging in…" : "Log in"}
            </Button>
            <p className="text-center text-xs text-muted-foreground">
              No account yet? Create one with the <code>create-user</code> command in the README.
            </p>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
