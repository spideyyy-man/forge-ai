import React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "outline" | "ghost" | "danger";
  size?: "sm" | "md" | "lg" | "icon";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", children, ...props }, ref) => {
    const baseStyles =
      "inline-flex items-center justify-center font-medium rounded-md transition-colors duration-150 disabled:opacity-50 disabled:pointer-events-none cursor-pointer";

    const variants = {
      // Ordinary actions are green; yellow tape is kept for approvals.
      primary:
        "bg-primary text-on-primary font-semibold hover:bg-primary-hover active:translate-y-px",
      secondary:
        "bg-surface-elevated hover:bg-border text-slate-200 border border-border-strong",
      outline:
        "border border-border-strong hover:bg-surface-elevated text-slate-300 hover:text-foreground",
      ghost: "hover:bg-surface-elevated text-slate-300 hover:text-foreground",
      danger:
        "bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/25",
    };

    const sizes = {
      sm: "text-xs px-2.5 py-1.5 h-8 gap-1.5",
      md: "text-sm px-4 py-2 h-9 gap-2",
      lg: "text-base px-5 py-2.5 h-11 gap-2.5",
      icon: "h-9 w-9 p-0",
    };

    return (
      <button ref={ref} className={cn(baseStyles, variants[variant], sizes[size], className)} {...props}>
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";
