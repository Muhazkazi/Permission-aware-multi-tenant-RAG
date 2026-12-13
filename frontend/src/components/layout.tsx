import { createContext, useContext, useEffect, type ReactNode } from "react";
import { Moon, Sun, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { SendFeedback } from "../feedback";
import { Button } from "./ui";

export const Appearance = createContext({ dark: false, toggle: () => {} });
export function ThemeButton() {
  const { dark, toggle } = useContext(Appearance);
  return (
    <Button
      size="icon"
      variant="ghost"
      aria-label={dark ? "Use light theme" : "Use dark theme"}
      title={dark ? "Use light theme" : "Use dark theme"}
      onClick={toggle}
    >
      {dark ? <Sun className="size-5" /> : <Moon className="size-5" />}
    </Button>
  );
}
export function Logo() {
  return (
    <Link
      to="/"
      className="inline-flex items-center gap-2 text-xl font-semibold tracking-tight text-ink hover:no-underline"
    >
      <svg
        className="size-8 text-primary"
        aria-hidden
        viewBox="0 0 32 32"
        fill="currentColor"
      >
        <path d="M2 7a4 4 0 0 1 4-4h19l-5 6H9v18H6a4 4 0 0 1-4-4z" />
        <path d="M12 12h18l-5 6H12zm0 9h10l-5 6h-5z" />
      </svg>
      Folio
    </Link>
  );
}
export function Masthead() {
  return (
    <header className="h-16 flex items-center justify-between px-5 sm:px-10 border-b bg-surface">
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
        <p className="text-muted mt-1">{description}</p>
      </div>
      {action}
    </div>
  );
}
export function Panel({
  title,
  description,
  icon: Icon,
  children,
  footer,
  success = false,
}: {
  title: string;
  description: string;
  icon: LucideIcon;
  children?: ReactNode;
  footer?: ReactNode;
  success?: boolean;
}) {
  useTitle(title);
  return (
    <div className="min-h-dvh flex flex-col">
      <Masthead />
      <main className="paper flex flex-1 items-center justify-center px-4 py-8 sm:pb-16">
        <section className="bg-surface rounded-card border w-full max-w-[448px]">
          <div className="p-6 sm:p-8 stack gap-6">
            <div>
              <div
                className={`mb-4 grid place-items-center size-12 rounded-card ${success ? "bg-success/10 text-success" : "bg-primary/10 text-primary"}`}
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
            <div className="border-t bg-bg/60 rounded-b-card px-6 py-5 sm:px-8 text-muted">
              {footer}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
