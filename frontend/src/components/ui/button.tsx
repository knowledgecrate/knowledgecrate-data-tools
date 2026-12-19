import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-semibold transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan focus-visible:ring-offset-2 focus-visible:ring-offset-ink-950 disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-kc-gradient text-ink-950 shadow-lg shadow-fuchsia-500/20 hover:brightness-110 hover:-translate-y-0.5",
        secondary: "bg-white/10 text-zinc-100 hover:bg-white/15 border border-white/10",
        outline: "border border-white/15 bg-transparent hover:bg-white/5 text-zinc-100",
        ghost: "hover:bg-white/10 text-zinc-200",
        destructive: "bg-rose-600 text-white hover:bg-rose-500",
        link: "text-neon-cyan underline-offset-4 hover:underline px-0",
      },
      size: { default: "h-10 px-4 py-2", sm: "h-8 px-3 text-xs", lg: "h-12 px-6 text-base", icon: "h-10 w-10" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, ...props }, ref) => (
  <button ref={ref} className={cn(buttonVariants({ variant, size }), className)} {...props} />
));
Button.displayName = "Button";
export { buttonVariants };
