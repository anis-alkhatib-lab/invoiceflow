import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/types";

const variants = cva("button", {
  variants: {
    variant: { primary: "button-primary", outline: "button-outline", ghost: "button-ghost", danger: "button-danger" },
    size: { default: "", icon: "button-icon", small: "button-small" },
  },
  defaultVariants: { variant: "outline", size: "default" },
});

type Props = ComponentProps<"button"> & VariantProps<typeof variants> & { asChild?: boolean };

export function Button({ asChild, variant, size, className, ...props }: Props) {
  const Component = asChild ? Slot : "button";
  return <Component className={cn(variants({ variant, size }), className)} {...props} />;
}
