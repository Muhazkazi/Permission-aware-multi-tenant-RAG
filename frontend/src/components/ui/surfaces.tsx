import { Link } from "react-router-dom";
import type { ComponentProps, ReactNode } from "react";
import { ArrowUpRight, type LucideIcon } from "lucide-react";
import { Slot } from "radix-ui";
import { cn } from "@/lib/utils";

type SurfaceProps = ComponentProps<"div"> & { asChild?: boolean };

export function FloatingCard({ asChild, className, ...props }: SurfaceProps) {
  const Component = asChild ? Slot.Root : "div";
  return <Component className={cn("floating-card", className)} {...props} />;
}

export function GlassPanel({ asChild, className, ...props }: SurfaceProps) {
  const Component = asChild ? Slot.Root : "div";
  return <Component className={cn("glass", className)} {...props} />;
}

export function BentoGrid({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("bento", className)} {...props} />;
}

export function StatTile({
  icon: Icon,
  label,
  value,
  attention = false,
  to,
}: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  attention?: boolean;
  to?: string;
}) {
  const content = (
    <>
      <span className="flex items-center justify-between">
        <span
          className={cn(
            "grid size-9 place-items-center rounded-md",
            attention
              ? "bg-warning/10 text-warning"
              : "bg-primary/10 text-primary",
          )}
        >
          <Icon aria-hidden className="size-5" />
        </span>
        {to && <ArrowUpRight aria-hidden className="text-muted" />}
      </span>
      <span className="text-muted text-xs sm:text-sm">{label}</span>
      <span className="text-title font-semibold tracking-tight tabular-nums wrap-anywhere">
        {value}
      </span>
    </>
  );
  return (
    <FloatingCard
      asChild={!!to}
      className="flex flex-col gap-2 p-4 sm:p-5 text-ink hover:no-underline"
    >
      {to ? <Link to={to}>{content}</Link> : content}
    </FloatingCard>
  );
}
