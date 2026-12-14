// shadcn/ui New York button, adapted to the workspace tokens.
import type { ComponentProps } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-md font-medium disabled:cursor-not-allowed disabled:bg-line disabled:text-muted disabled:hover:bg-line hover:no-underline",
  {
    variants: {
      variant: {
        default: "action bg-action text-white hover:bg-[var(--violet-700)]",
        danger:
          "action bg-[var(--red-700)] text-white hover:bg-[color-mix(in_srgb,var(--red-700)_90%,black)]",
        outline: "border border-control bg-surface text-ink hover:bg-raised",
        ghost: "text-muted hover:text-ink hover:bg-muted/10",
        link: "text-primary hover:underline underline-offset-4",
      },
      size: {
        default: "min-h-10 px-4 py-2",
        lg: "min-h-11 px-4 py-3",
        icon: "size-10 shrink-0",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "button";
  return (
    <Comp
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}
