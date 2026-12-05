import { Briefcase, LogOut } from "lucide-react";
import { NavLink } from "react-router";

import { Button } from "@/components/ui/button";
import { useLogout, useMe } from "@/lib/auth";
import { NAV_ITEMS } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-1 p-3">
      <div className="mb-4 flex items-center gap-2 px-2 py-1.5">
        <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
          <Briefcase className="size-4" />
        </div>
        <span className="font-semibold">Job Applier</span>
      </div>
      {NAV_ITEMS.map(({ path, label, icon: Icon }) => (
        <NavLink
          key={path}
          to={path}
          end={path === "/"}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
              isActive
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )
          }
        >
          <Icon className="size-4 shrink-0" />
          {label}
        </NavLink>
      ))}
      <UserBox />
    </nav>
  );
}

function UserBox() {
  const me = useMe();
  const logout = useLogout();
  if (!me.data) return null;
  return (
    <div className="mt-auto border-t pt-3">
      <p className="truncate px-3 pb-2 text-xs text-muted-foreground" title={me.data.email}>
        {me.data.email}
      </p>
      <Button
        variant="ghost"
        className="w-full justify-start gap-3 px-3 text-muted-foreground"
        onClick={() => logout.mutate()}
        disabled={logout.isPending}
      >
        <LogOut />
        Log out
      </Button>
    </div>
  );
}
