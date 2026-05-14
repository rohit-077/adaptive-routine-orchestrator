import * as React from "react";

type Variant = "primary" | "ghost" | "outline" | "danger";
type Size = "sm" | "md";

const base =
  "inline-flex items-center justify-center gap-1.5 rounded-full font-medium transition-colors " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/60 focus-visible:ring-offset-2 focus-visible:ring-offset-cream-50 " +
  "disabled:opacity-50 disabled:pointer-events-none";

const variants: Record<Variant, string> = {
  primary:
    "bg-brand-700 text-cream-50 shadow-sm shadow-brand-900/15 hover:bg-brand-800",
  ghost: "bg-transparent text-cocoa-900 hover:bg-cream-200",
  outline:
    "border border-taupe-300 bg-cream-50 text-cocoa-900 hover:bg-cream-100",
  danger: "bg-brand-700 text-cream-50 hover:bg-brand-800",
};

const sizes: Record<Size, string> = {
  sm: "h-8 px-3.5 text-sm",
  md: "h-10 px-5 text-sm",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

export function Button({ variant = "primary", size = "md", className = "", ...rest }: ButtonProps) {
  return <button className={`${base} ${variants[variant]} ${sizes[size]} ${className}`} {...rest} />;
}
