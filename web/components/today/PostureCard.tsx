"use client";

import { useState } from "react";
import { Pill } from "../ui/Pill";
import type { DynamicState } from "../../lib/types";

// dynamic_state from /plans/today — Reflection Agent's posture per domain.
// Tap a domain to reveal rationale (ux_plan.md §2 + api_contract.md §4).
export function PostureCard({ state }: { state: DynamicState }) {
  const [open, setOpen] = useState<string | null>(null);
  const entries = Object.entries(state.posture).filter(([, v]) => v && v !== "neutral");
  if (entries.length === 0) return null;

  return (
    <div className="rounded-3xl border border-cream-300 bg-cream-50 p-4 shadow-sm shadow-brand-900/[0.04]">
      <p className="text-xs font-medium uppercase tracking-wider text-brand-700">How we&apos;re treating today</p>
      <ul className="mt-2.5 space-y-1">
        {entries.map(([domain, posture]) => {
          const isOpen = open === domain;
          const rationale = state.rationale[domain as keyof typeof state.rationale];
          const tone = posture === "pressure" ? "warn" : posture === "compassion" ? "info" : "neutral";
          return (
            <li key={domain}>
              <button
                onClick={() => setOpen(isOpen ? null : domain)}
                className="flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-left transition-colors hover:bg-cream-100"
              >
                <span className="text-sm capitalize text-cocoa-900">{domain}</span>
                <Pill tone={tone}>{posture}</Pill>
              </button>
              {isOpen && rationale && (
                <p className="px-2.5 pb-1.5 pt-0.5 text-xs leading-relaxed text-cocoa-700">{rationale}</p>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
