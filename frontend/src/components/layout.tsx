import { createContext, useContext, useEffect, type ReactNode } from "react";
import { Moon, Sun, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { SendFeedback } from "../feedback";
import { Button, GlassPanel } from "./ui";
import "./shell.css";

export const Appearance = createContext({ dark: false, toggle: () => {} });
export function ThemeButton() {
  const { dark, toggle } = useContext(Appearance);
  return (
    <Button
      size="icon"
      variant="ghost"
      className="theme-button rounded-full border bg-surface/80 hover:text-primary"
      aria-label={dark ? "Use light theme" : "Use dark theme"}
      title={dark ? "Use light theme" : "Use dark theme"}
      onClick={toggle}
    >
      {dark ? (
        <Sun aria-hidden className="size-[18px]" />
      ) : (
        <Moon aria-hidden className="size-[18px]" />
      )}
    </Button>
  );
}
export function AppShell({
  navigation,
  toolbar,
  children,
}: {
  navigation: ReactNode;
  toolbar: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="bg-chrome border-r hidden md:block px-3">
        <div className="sticky top-0 max-h-dvh overflow-y-auto px-1 pb-4">
          <div className="flex items-center px-3 h-18 mb-6 border-b">
            <Logo />
          </div>
          {navigation}
        </div>
      </aside>
      <div className="min-w-0">
        <GlassPanel asChild>
          <header className="shell-bar flex items-center gap-1 sm:gap-3 border-b h-16 md:h-18 px-3 md:px-8 min-[1120px]:px-10">
            {toolbar}
          </header>
        </GlassPanel>
        <main className="region">{children}</main>
      </div>
    </div>
  );
}
export function Logo() {
  return (
    <Link
      to="/"
      className="inline-flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.045em] text-ink hover:no-underline"
    >
      <span className="folio-mark grid size-9 place-items-center rounded-xl">
        <svg
          className="size-6"
          aria-hidden
          viewBox="0 0 32 32"
          fill="currentColor"
        >
          <path d="M2 7a4 4 0 0 1 4-4h19l-5 6H9v18H6a4 4 0 0 1-4-4z" />
          <path d="M12 12h18l-5 6H12zm0 9h10l-5 6h-5z" />
        </svg>
      </span>
      Folio
    </Link>
  );
}
export function Masthead() {
  return (
    <header className="shell-bar h-16 md:h-18 glass flex items-center justify-between px-5 sm:px-10 border-b">
      <Logo />
      <div className="flex gap-2 items-center">
        <SendFeedback />
        <ThemeButton />
      </div>
    </header>
  );
}
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title + " · Folio";
    document.querySelector("h1")?.focus({ preventScroll: true });
  }, [title]);
}
export function PageHeader({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  useTitle(title);
  return (
    <div className="flex justify-between items-start gap-4 flex-wrap mb-8">
      <div>
        <h1 tabIndex={-1} className="outline-none">
          {title}
        </h1>
        <p className="text-muted mt-2">{description}</p>
      </div>
      {action}
    </div>
  );
}
// Static contour lines sit behind the sign-in card and never receive focus.
function SignInMesh() {
  return (
    <svg
      className="sign-in-mesh"
      aria-hidden
      viewBox="0 0 1440 820"
      preserveAspectRatio="none"
      fill="none"
      stroke="currentColor"
    >
      {Array.from({ length: 24 }, (_, i) => (
        <path
          key={i}
          d={`M -10 ${515 + 12 * i} C 270 ${650 + 14 * i} 365 ${205 + 16 * i} 730 ${430 + 3 * i} S 1160 ${-10 + 21 * i} 1450 ${160 + 8 * i}`}
        />
      ))}
    </svg>
  );
}
export function Panel({
  title,
  description,
  icon: Icon,
  children,
  footer,
  success = false,
  signIn = false,
}: {
  title: string;
  description: string;
  icon: LucideIcon;
  children?: ReactNode;
  footer?: ReactNode;
  success?: boolean;
  signIn?: boolean;
}) {
  useTitle(title);
  return (
    <div className="min-h-dvh flex flex-col">
      <Masthead />
      <main
        className={
          signIn
            ? "sign-in flex flex-1 items-center justify-center px-4 py-6"
            : "flex flex-1 items-center justify-center px-4 py-8 sm:pb-16"
        }
      >
        {signIn && <SignInMesh />}
        <GlassPanel asChild>
          <section className="shadow-float rounded-panel border w-full max-w-[448px]">
            <div
              className={
                signIn
                  ? "stack gap-4 px-5 py-6 sm:px-9 sm:py-8"
                  : "p-6 sm:p-8 stack gap-6"
              }
            >
              <div className={signIn ? "text-center mb-1" : undefined}>
                <div
                  className={
                    signIn
                      ? "folio-mark grid place-items-center size-12 mx-auto mb-3 rounded-2xl"
                      : `mb-4 grid place-items-center size-12 rounded-card ${success ? "bg-success/10 text-success" : "bg-primary/10 text-primary"}`
                  }
                >
                  <Icon className="size-6" aria-hidden />
                </div>
                <h1 tabIndex={-1} className="outline-none">
                  {title}
                </h1>
                <p className="text-muted mt-2 text-pretty">{description}</p>
              </div>
              {children}
            </div>
            {footer && (
              <div
                className={
                  signIn
                    ? "border-t bg-bg/30 rounded-b-panel px-4 py-4 text-muted text-center"
                    : "border-t bg-bg/60 rounded-b-card px-6 py-5 sm:px-8 text-muted"
                }
              >
                {footer}
              </div>
            )}
          </section>
        </GlassPanel>
      </main>
    </div>
  );
}
