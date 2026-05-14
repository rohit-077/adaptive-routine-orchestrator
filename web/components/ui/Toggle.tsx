"use client";

import * as React from "react";

/**
 * Toggle — a selectable button. Used for "pick one of many" choices that
 * need to be tappable (onboarding domain pickers, difficulty trios, etc.).
 * Larger surface than `Chip`; reads as a button rather than a tag.
 */
export function Toggle({
  selected, className = "", children, ...rest
}: { selected?: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={`rounded-2xl border px-4 py-2.5 text-sm font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
        selected
          ? "border-brand-700 bg-brand-700 text-cream-50 shadow-sm shadow-brand-900/15"
          : "border-taupe-300 bg-cream-50 text-cocoa-900 hover:border-taupe-500 hover:bg-cream-100"
      } ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

/**
 * Chip — a smaller selectable tag. Used for "pick many" patterns (multi-select
 * filters, reason chips in reflect) where the items are short labels.
 */
export function Chip({
  selected, className = "", children, ...rest
}: { selected?: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={`inline-flex items-center rounded-full px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
        selected
          ? "bg-brand-700 text-cream-50"
          : "bg-cream-200 text-cocoa-700 hover:bg-cream-300"
      } ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
