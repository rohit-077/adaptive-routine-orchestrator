"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Sun, Sparkles, MessageCircle, CalendarDays, Settings } from "lucide-react";
import type { LucideIcon } from "lucide-react";

// ux_plan.md §10 — five bottom tabs. The word "agent" appears nowhere user-facing.
const TABS: Array<{ href: string; label: string; Icon: LucideIcon }> = [
  { href: "/today", label: "Today", Icon: Sun },
  { href: "/insights", label: "Insights", Icon: Sparkles },
  { href: "/chat", label: "Chat", Icon: MessageCircle },
  { href: "/weekly", label: "Weekly", Icon: CalendarDays },
  { href: "/settings", label: "Settings", Icon: Settings },
];

export function BottomNav() {
  const pathname = usePathname() ?? "";
  // Hide on the landing page, onboarding (fullscreen flow), and the
  // unauthenticated auth pages.
  if (
    pathname === "/" ||
    pathname.startsWith("/onboarding") ||
    pathname === "/login" ||
    pathname === "/signup"
  ) return null;

  return (
    <nav
      aria-label="Primary"
      className="sticky bottom-0 z-30 border-t border-cream-300/70 bg-cream-50/90 backdrop-blur"
    >
      <ul className="mx-auto flex max-w-md items-stretch justify-between px-2">
        {TABS.map(({ href, label, Icon }) => {
          const active = pathname === href || pathname.startsWith(href + "/");
          return (
            <li key={href} className="flex-1">
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`flex flex-col items-center gap-1 px-2 py-2.5 text-[11px] transition-colors ${
                  active ? "text-brand-700" : "text-cocoa-500 hover:text-cocoa-900"
                }`}
              >
                <span
                  className={`flex h-7 w-12 items-center justify-center rounded-full transition-colors ${
                    active ? "bg-brand-100" : ""
                  }`}
                  aria-hidden
                >
                  <Icon size={18} strokeWidth={active ? 2.25 : 1.8} />
                </span>
                <span className={active ? "font-medium" : ""}>{label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
