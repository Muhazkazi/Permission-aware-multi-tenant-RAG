import { lazy, useState } from "react";
import { Navigate, NavLink, useMatch, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  LayoutDashboard,
  Users,
  ShieldCheck,
  FileClock,
  History,
  KeyRound,
  Files,
  MonitorOff,
  ChevronDown,
  MessagesSquare,
  MessageSquareText,
  LogOut,
  Menu,
  UserRound,
} from "lucide-react";
import { DropdownMenu as MenuUI } from "radix-ui";
import { identity, logout, type Schema } from "./lib/session";
import { Button, Drawer, ErrorState, Skeleton } from "./components/ui";
import { Logo, Masthead, PageHeader, ThemeButton } from "./components/layout";
import { SendFeedback } from "./feedback";
import { Ask } from "./ask";
import { Documents } from "./documents";

const Admin = lazy(() => import("./admin"));
const adminLinks = [
  ["overview", "Overview", LayoutDashboard],
  ["people", "People", Users],
  ["roles", "Roles", KeyRound],
  ["document-activity", "Document activity", FileClock],
  ["admin-activity", "Admin activity", History],
  ["security", "Security", ShieldCheck],
  ["feedback", "Feedback", MessagesSquare],
] as const;

function Navigation({ admin }: { admin: boolean }) {
  function link([to, name, Icon]: readonly [string, string, typeof Files]) {
    return (
      <NavLink
        key={to}
        to={to}
        end
        className="flex items-center gap-3 px-3 py-3 rounded-md text-muted hover:no-underline hover:bg-bg aria-[current=page]:bg-primary/5 aria-[current=page]:text-primary"
        onClick={(event) => event.currentTarget.closest("dialog")?.close()}
      >
        <Icon /> {name}
      </NavLink>
    );
  }
  return (
    <nav aria-label="Workspace">
      {link(["/", "Ask", MessageSquareText])}
      {link(["/documents", "Documents", Files])}
      {admin && (
        <>
          <div className="mx-3 mb-2 mt-6 border-t pt-5 text-xs text-muted font-medium">
            Administration
          </div>
          {adminLinks.map(([path, name, Icon]) =>
            link(["/administration/" + path, name, Icon]),
          )}
        </>
      )}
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
  const documents = useMatch("/documents");
  const page = useMatch("/administration/:page")?.params.page;
  const admin = user.roles.includes("admin");
  if (page && !admin) return <Navigate replace to="/no-access" />;
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="bg-surface border-r hidden md:block p-4">
        <div className="px-2 mb-8">
          <Logo />
        </div>
        <Navigation admin={admin} />
      </aside>
      <div>
        <header className="flex items-center gap-2 border-b bg-surface h-16 px-3 md:px-8">
          <div className="md:hidden">
            <Drawer icon title="Navigation" trigger={<Menu />}>
              <Navigation admin={admin} />
            </Drawer>
          </div>
          <Building2 className="hidden md:block text-muted" />
          <span className="truncate mr-auto font-medium">
            {user.company_name}
          </span>
          <SendFeedback signedIn />
          <ThemeButton />
          <AccountMenu email={user.email} end={end} />
        </header>
        <main className="region">
          {page ? (
            <Admin key={page} page={page} user={user} />
          ) : documents ? (
            <Documents />
          ) : (
            <Ask />
          )}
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
    <Workspace
      key={user.data.tenant_id + "/" + user.data.user_id}
      user={user.data}
      end={end}
    />
  ) : (
    <Navigate replace to="/sign-in" />
  );
}
