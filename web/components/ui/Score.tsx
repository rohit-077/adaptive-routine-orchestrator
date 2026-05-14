"use client";

import * as React from "react";

/**
 * Score — a row of evenly-sized numeric buttons (0..max). Used for 0-10
 * "how was that?" scoring in reflect. Mobile-friendly: 11 cells fit a
 * 360-wide viewport with the tabular-nums font feature.
 */
export function Score({
  value, onChange, max = 10, min = 0, ariaLabel,
}: {
  value: number | null;
  onChange: (n: number) => void;
  max?: number;
  min?: number;
  ariaLabel?: string;
}) {
  const cells = max - min + 1;
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className="grid gap-1"
      style={{ gridTemplateColumns: `repeat(${cells}, minmax(0, 1fr))` }}
    >
      {Array.from({ length: cells }, (_, i) => {
        const n = min + i;
        const active = value === n;
        return (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(n)}
            className={`tabular h-9 rounded-lg text-sm font-medium transition-colors ${
              active
                ? "bg-brand-700 text-cream-50 shadow-sm shadow-brand-900/15"
                : "bg-cream-200 text-cocoa-700 hover:bg-cream-300"
            }`}
          >
            {n}
          </button>
        );
      })}
    </div>
  );
}

/**
 * FaceScale — five expressive buttons for "how do you feel?" prompts.
 * Pairs nicely with `Score` (Score for objective adherence, FaceScale for mood).
 */
export function FaceScale({
  value, onChange, ariaLabel,
}: {
  value: 1 | 2 | 3 | 4 | 5 | null;
  onChange: (n: 1 | 2 | 3 | 4 | 5) => void;
  ariaLabel?: string;
}) {
  const faces: Array<{ n: 1 | 2 | 3 | 4 | 5; char: string; label: string }> = [
    { n: 1, char: "😞", label: "Very low" },
    { n: 2, char: "😕", label: "Low" },
    { n: 3, char: "😐", label: "Okay" },
    { n: 4, char: "🙂", label: "Good" },
    { n: 5, char: "😊", label: "Great" },
  ];
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className="grid grid-cols-5 gap-2"
    >
      {faces.map(({ n, char, label }) => {
        const active = value === n;
        return (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={label}
            title={label}
            onClick={() => onChange(n)}
            className={`flex h-14 items-center justify-center rounded-2xl border text-2xl transition-all ${
              active
                ? "border-brand-700 bg-brand-100 scale-105 shadow-sm shadow-brand-900/15"
                : "border-taupe-300 bg-cream-50 hover:bg-cream-100"
            }`}
          >
            <span aria-hidden>{char}</span>
          </button>
        );
      })}
    </div>
  );
}
