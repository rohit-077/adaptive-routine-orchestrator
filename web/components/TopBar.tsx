"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Logo } from "./ui/Logo";

// Routes that get the app TopBar. Onboarding is a fullscreen flow, landing
// has its own header, and the auth pages render the logo inside the form.
const HIDDEN_PREFIXES = ["/", "/login", "/signup", "/onboarding"];

function shouldHide(pathname: string): boolean {
  if (pathname === "/") return true;
  return HIDDEN_PREFIXES.some(
    (p) => p !== "/" && (pathname === p || pathname.startsWith(p + "/"))
  );
}

export function TopBar() {
  const pathname = usePathname() ?? "/";
  if (shouldHide(pathname)) return null;

  return (
    <header className="sticky top-0 z-20 border-b border-cream-300/70 bg-cream-50/80 backdrop-blur">
      <div className="mx-auto flex h-12 max-w-md items-center justify-between px-4">
        <Link
          href="/today"
          aria-label="ARO home"
          className="text-brand-700 hover:opacity-80"
        >
          <Logo size={22} />
        </Link>
      </div>
    </header>
  );
}
