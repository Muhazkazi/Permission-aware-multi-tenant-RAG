import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  MonitorOff,
  ChevronDown,
  CircleCheck,
  LayoutDashboard,
  LogOut,
  Menu,
  UserRound,
} from "lucide-react";
import { DropdownMenu as MenuUI } from "radix-ui";
import { identity, logout, type Schema } from "./lib/session";
import {
  Button,
  Drawer,
  EmptyState,
  ErrorState,
  Skeleton,
} from "./components/ui";
import { Logo, Masthead, PageHeader, ThemeButton } from "./components/layout";

function Navigation() {
  return (
    <nav aria-label="Workspace">
      <a
        className="flex items-center gap-3 px-3 py-3 rounded-md bg-primary/5"
        href="/"
        aria-current="page"
      >
        <LayoutDashboard />
        Workspace
      </a>
    </nav>
  );
}

function AccountMenu({
  email,
  end,
}: {
  email: string;
  end: (all: boolean) => void;
}) {
  const item =
    "rounded-md flex items-center gap-2 p-3 cursor-pointer data-[highlighted]:bg-bg";
  return (
    <MenuUI.Root modal={false}>
      <MenuUI.Trigger asChild>
        <Button
          variant="ghost"
          className="px-2"
          aria-label={email + " · Account menu"}
        >
          <UserRound />
          <span className="hidden sm:block truncate max-w-60">{email}</span>
          <ChevronDown />
        </Button>
      </MenuUI.Trigger>
      <MenuUI.Portal>
        <MenuUI.Content
          align="end"
          sideOffset={12}
          className="w-64 p-1 bg-surface border rounded-card shadow-float"
        >
          <MenuUI.Label className="text-xs p-3 text-muted break-all">
            {email}
          </MenuUI.Label>
          <MenuUI.Separator className="border-t" />
          <MenuUI.Item className={item} onSelect={() => end(false)}>
            <LogOut />
            Sign out
          </MenuUI.Item>
          <MenuUI.Item className={item} onSelect={() => end(true)}>
            <MonitorOff />
            Sign out everywhere
          </MenuUI.Item>
        </MenuUI.Content>
      </MenuUI.Portal>
    </MenuUI.Root>
  );
}
function Workspace({
  user,
  end,
}: {
  user: Schema["IdentityResponse"];
  end: (all: boolean) => void;
}) {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="bg-surface border-r hidden md:block p-4">
        <div className="px-2 mb-8">
          <Logo />
        </div>
        <Navigation />
      </aside>
      <div>
        <header className="flex items-center gap-2 border-b bg-surface h-16 px-3 md:px-8">
          <div className="md:hidden">
            <Drawer icon title="Navigation" trigger={<Menu />}>
              <Navigation />
            </Drawer>
          </div>
          <Building2 className="hidden md:block text-muted" />
          <span className="truncate mr-auto font-medium">
            {user.company_name}
          </span>
          <ThemeButton />
          <AccountMenu email={user.email} end={end} />
        </header>
        <main className="region">
          <PageHeader
            title="Workspace"
            description="Your company account and current session."
          />
          <div className="reading bg-surface border rounded-card p-6 sm:p-8">
            <EmptyState title="You’re signed in" icon={CircleCheck}>
              <p className="wrap-anywhere min-w-0 text-muted">
                You’re using{" "}
                <strong className="font-medium text-ink">{user.email}</strong>.
                To switch accounts, sign out first.
              </p>
              <Button variant="outline" onClick={() => end(false)}>
                <LogOut />
                Sign out
              </Button>
            </EmptyState>
          </div>
        </main>
      </div>
    </div>
  );
}
export function Shell() {
  const [ending, setEnding] = useState<"busy" | "failed" | "failed-all">();
  const navigate = useNavigate();
  const user = useQuery({
    queryKey: ["identity"],
    queryFn: identity,
    enabled: !ending,
  });
  async function end(all: boolean) {
    setEnding("busy");
    try {
      await logout(all);
      navigate("/sign-in", { replace: true });
    } catch {
      setEnding(all ? "failed-all" : "failed");
    }
  }
  if (ending || user.isPending || user.isError)
    return (
      <>
        <Masthead />
        <main className="region reading">
          <PageHeader
            title="Workspace"
            description={
              ending ? "Signing out of your account." : "Checking your session."
            }
          />
          {ending && ending !== "busy" ? (
            <ErrorState
              message="We couldn’t confirm sign-out. Your session may still be active."
              retry={() => end(ending === "failed-all")}
            />
          ) : user.isError ? (
            <ErrorState
              message="We couldn’t check your session."
              retry={() => user.refetch()}
            />
          ) : (
            <Skeleton />
          )}
        </main>
      </>
    );
  return user.data ? (
    <Workspace user={user.data} end={end} />
  ) : (
    <Navigate replace to="/sign-in" />
  );
}
