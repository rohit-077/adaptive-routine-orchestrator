import * as React from "react";

type Tone = "neutral" | "good" | "warn" | "bad" | "info";

// Retoned to the Sunlit Cream palette. "warn" and "bad" both use brand
// (terracotta) at different intensities so warnings feel of-the-brand rather
// than alarming.
const tones: Record<Tone, string> = {
  neutral: "bg-cream-200 text-cocoa-700",
  good: "bg-sage-100 text-sage-700",
  warn: "bg-brand-100 text-brand-700",
  bad: "bg-brand-700 text-cream-50",
  info: "bg-taupe-100 text-taupe-700",
};

export function Pill({
  tone = "neutral", className = "", ...rest
}: { tone?: Tone } & React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]} ${className}`}
      {...rest}
    />
  );
}
