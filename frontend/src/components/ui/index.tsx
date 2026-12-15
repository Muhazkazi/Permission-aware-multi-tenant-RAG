import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { Tabs as Primitive } from "radix-ui";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  CircleAlert,
  Eye,
  EyeOff,
  Globe2,
  Inbox,
  LockKeyhole,
  RotateCw,
  X,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
export { Button };
export { BentoGrid, FloatingCard, GlassPanel, StatTile } from "./surfaces";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input data-slot="input" className={cn("control", className)} {...props} />
  );
}
export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn("control", className)} {...props} />;
}
export function Field({
  label,
  hint,
  error,
  icon: Icon,
  action,
  type,
  ...props
}: ComponentProps<"input"> & {
  label: string;
  hint?: string;
  error?: string;
  icon?: LucideIcon;
  action?: ReactNode;
}) {
  const id = useId();
  const [show, setShow] = useState(false);
  const password = type === "password";
  return (
    <div className="grid min-w-0 gap-2">
      <div className="flex items-baseline justify-between gap-2 font-medium">
        <label htmlFor={id}>{label}</label>
        {action}
      </div>
      <div className="relative">
        {Icon && (
          <Icon
            aria-hidden
            className="absolute left-3 top-3 size-5 text-muted pointer-events-none"
          />
        )}
        <Input
          {...props}
          id={id}
          type={password && show ? "text" : type}
          className={cn(Icon && "pl-10", password && "pr-11")}
          aria-invalid={!!error}
          aria-describedby={error || hint ? id + "-help" : undefined}
        />
        {password && (
          <Button
            type="button"
            size="icon"
            variant="ghost"
            disabled={props.disabled}
            className="absolute inset-y-0 right-1 my-auto"
            aria-label={(show ? "Hide " : "Show ") + label.toLowerCase()}
            onClick={() => setShow(!show)}
          >
            {show ? <EyeOff /> : <Eye />}
          </Button>
        )}
      </div>
      {(error || hint) && (
        <p
          id={id + "-help"}
          className={error ? "text-danger font-medium" : "text-muted"}
        >
          {error || hint}
        </p>
      )}
    </div>
  );
}
const classifications = {
  Public: [Globe2, "text-success"],
  Internal: [Building2, "text-warning"],
  Confidential: [LockKeyhole, "text-danger"],
} as const;
export function ClassificationBadge({
  level,
}: {
  level: keyof typeof classifications;
}) {
  const [Icon, color] = classifications[level];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border border-current/25 bg-current/8 px-2 py-1 text-xs font-semibold whitespace-nowrap",
        color,
      )}
    >
      <Icon aria-hidden className="size-3.5" />
      {level}
    </span>
  );
}
export { ClassificationBadge as Badge };
export function Table({ className, ...props }: ComponentProps<"table">) {
  return (
    <div className="overflow-x-auto">
      <table className={cn("w-full", className)} {...props} />
    </div>
  );
}
export function Pagination({
  page,
  pages,
  onChange,
}: {
  page: number;
  pages: number;
  onChange: (page: number) => void;
}) {
  return (
    <nav className="flex items-center gap-3" aria-label="Pagination">
      <Button
        aria-label="Previous page"
        size="icon"
        variant="outline"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
      >
        <ArrowLeft />
      </Button>
      <span aria-live="polite">
        Page {page} of {pages}
      </span>
      <Button
        aria-label="Next page"
        size="icon"
        variant="outline"
        disabled={page >= pages}
        onClick={() => onChange(page + 1)}
      >
        <ArrowRight />
      </Button>
    </nav>
  );
}
export function Tabs({
  items,
  label,
}: {
  items: Record<string, ReactNode>;
  label: string;
}) {
  return (
    <Primitive.Root defaultValue={Object.keys(items)[0]}>
      <Primitive.List aria-label={label} className="flex gap-4 border-b">
        {Object.keys(items).map((key) => (
          <Primitive.Trigger
            key={key}
            value={key}
            className="py-3 font-medium text-muted data-[state=active]:text-primary data-[state=active]:border-b-2 data-[state=active]:border-primary"
          >
            {key}
          </Primitive.Trigger>
        ))}
      </Primitive.List>
      {Object.entries(items).map(([key, content]) => (
        <Primitive.Content key={key} value={key} className="pt-4">
          {content}
        </Primitive.Content>
      ))}
    </Primitive.Root>
  );
}
type Overlay = {
  title: string;
  trigger: ReactNode;
  children: ReactNode;
  drawer?: "left" | "right";
  icon?: boolean;
};
export function Dialog({ title, trigger, children, drawer, icon }: Overlay) {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <Button
        aria-label={icon ? title : undefined}
        variant={icon ? "ghost" : "outline"}
        className="max-w-full"
        size={icon ? "icon" : "default"}
        onClick={() => ref.current?.showModal()}
      >
        {trigger}
      </Button>
      <DialogPanel title={title} drawer={drawer} dialogRef={ref}>
        {children}
      </DialogPanel>
    </>
  );
}

export function DialogPanel({
  title,
  children,
  drawer,
  dialogRef,
  onDismiss,
  busy,
}: Omit<Overlay, "trigger" | "icon"> & {
  dialogRef?: React.RefObject<HTMLDialogElement | null>;
  onDismiss?: () => void;
  busy?: boolean;
}) {
  const own = useRef<HTMLDialogElement>(null);
  const ref = dialogRef ?? own;
  const id = useId();
  useLayoutEffect(() => {
    if (dialogRef) return;
    const element = own.current!;
    element.showModal();
    return () => element.close();
  }, [dialogRef]);
  return (
    <dialog
      ref={ref}
      onCancel={
        onDismiss
          ? (event) => {
              event.preventDefault();
              if (!busy) onDismiss();
            }
          : undefined
      }
      aria-labelledby={id}
      className={cn(
        "glass text-ink border p-6 shadow-card md:shadow-float",
        drawer === "right"
          ? "h-dvh max-h-dvh w-full max-w-full sm:w-[448px] ml-auto mr-0"
          : drawer
            ? "h-dvh max-h-dvh w-80 ml-0"
            : "w-[min(440px,calc(100%-32px))] m-auto rounded-panel",
      )}
    >
      <div className="flex items-center justify-between gap-3 mb-4">
        <h2 id={id}>{title}</h2>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Close"
          disabled={busy}
          onClick={onDismiss ?? (() => ref.current?.close())}
        >
          <X />
        </Button>
      </div>
      {children}
    </dialog>
  );
}
export function Drawer({
  side,
  ...props
}: Omit<Overlay, "drawer"> & { side?: "right" | "left" }) {
  return <Dialog {...props} drawer={side ?? "left"} />;
}
export function Toast({
  children,
  onClose,
  inline = false,
}: {
  inline?: boolean;
  children: ReactNode;
  onClose: () => void;
}) {
  return (
    <div
      role="status"
      className={cn(
        "flex items-center gap-3 pl-4 pr-1 py-1 bg-surface border rounded-card",
        inline
          ? "border-success/40 shadow-card"
          : "fixed z-20 right-4 bottom-4 shadow-float max-w-[calc(100%-32px)]",
      )}
    >
      <CheckCircle2 className="text-success" />
      <span className="flex-1">{children}</span>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Dismiss"
        onClick={onClose}
      >
        <X />
      </Button>
    </div>
  );
}
export function EmptyState({
  title,
  children,
  icon: Icon = Inbox,
}: {
  title: string;
  children: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <section className="empty-state">
      <span className="grid size-12 place-items-center bg-primary/10 text-primary rounded-card">
        <Icon aria-hidden className="size-6" />
      </span>
      <h2>{title}</h2>
      {children}
    </section>
  );
}
export function ErrorState({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <div role="alert" className="flex items-center flex-wrap gap-x-4 gap-y-3">
      <span className="flex items-start gap-2 text-danger font-medium">
        <CircleAlert aria-hidden className="mt-0.5" />
        {message}
      </span>
      <Button
        variant="outline"
        type="button"
        className="min-h-11"
        onClick={retry}
      >
        <RotateCw aria-hidden />
        Try again
      </Button>
    </div>
  );
}
export function Skeleton({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="grid gap-3 w-full">
      <span className="sr-only">{label}</span>
      <div className="skeleton h-5 w-1/2" />
      <div className="skeleton h-3" />
      <div className="skeleton h-3 w-4/5" />
    </div>
  );
}
