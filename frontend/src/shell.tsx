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
import {
  AppShell,
  Masthead,
  PageHeader,
  ThemeButton,
} from "./components/layout";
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
        className="nav-item"
        onClick={(event) => event.currentTarget.closest("dialog")?.close()}
      >
        <Icon /> {name}
      </NavLink>
    );
  }
  return (
    <nav aria-label="Workspace" className="workspace-nav grid gap-1">
      <div className="eyebrow mx-3 mb-1">Workspace</div>
      {link(["/", "Ask", MessageSquareText])}
      {link(["/documents", "Documents", Files])}
      {admin && (
        <>
          <div className="mx-3 mb-1 mt-4 border-t pt-5 eyebrow">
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
    "rounded-md flex items-center gap-3 px-3 py-3 cursor-pointer font-medium data-[highlighted]:bg-primary/10 data-[highlighted]:text-primary focus-visible:-outline-offset-2";
  return (
    <MenuUI.Root modal={false}>
      <MenuUI.Trigger asChild>
        <Button
          variant="ghost"
          className="group h-11 rounded-full pl-1 pr-1 sm:pr-3 gap-2.5 text-ink data-[state=open]:bg-raised"
          aria-label={email + " · Account menu"}
        >
          <span className="account-avatar">
            <UserRound aria-hidden className="size-[18px]" />
          </span>
          <span className="hidden sm:block truncate max-w-[min(15rem,23vw)]">
            {email}
          </span>
          <ChevronDown className="hidden sm:block text-muted transition-transform duration-200 group-data-[state=open]:rotate-180" />
        </Button>
      </MenuUI.Trigger>
      <MenuUI.Portal>
        <MenuUI.Content
          align="end"
          sideOffset={12}
          className="w-72 max-w-[calc(100vw-24px)] p-2 bg-surface border rounded-card shadow-float"
        >
          <MenuUI.Label className="flex gap-3 items-center px-3 py-3">
            <span className="account-avatar">
              <UserRound aria-hidden className="size-[18px]" />
            </span>
            <span className="min-w-0">
              <span className="block text-xs text-muted mb-0.5">
                Signed in as
              </span>
              <span className="block wrap-anywhere font-medium">{email}</span>
            </span>
          </MenuUI.Label>
          <MenuUI.Separator className="border-t my-1 mx-2" />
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
    <AppShell
      navigation={<Navigation admin={admin} />}
      toolbar={
        <>
          <div className="mobile-navigation md:hidden">
            <Drawer icon title="Navigation" trigger={<Menu />}>
              <Navigation admin={admin} />
            </Drawer>
          </div>
          <span className="hidden md:grid size-9 place-items-center shrink-0 bg-raised text-muted rounded-md">
            <Building2 className="size-[18px]" aria-hidden />
          </span>
          <span className="truncate mr-auto font-semibold tracking-tight">
            {user.company_name}
          </span>
          <SendFeedback signedIn />
          <ThemeButton />
          <span aria-hidden className="hidden sm:block h-6 border-l mx-1" />
          <AccountMenu email={user.email} end={end} />
        </>
      }
    >
      {page ? (
        <Admin key={page} page={page} user={user} />
      ) : documents ? (
        <Documents />
      ) : (
        <Ask />
      )}
    </AppShell>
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
              ending === "busy"
                ? "Signing out of your account."
                : ending || user.isError
                  ? "Check your connection before retrying."
                  : "Checking your session."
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
