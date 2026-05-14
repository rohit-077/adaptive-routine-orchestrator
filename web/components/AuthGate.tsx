"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { getToken } from "../lib/api";

// Auth-form routes — render immediately, but bounce logged-in users to /today.
const PUBLIC_PATHS = new Set(["/login", "/signup"]);
// Marketing routes — render immediately with no loading flash. Logged-in
// visitors still get bounced to /today so the app is the default home.
const MARKETING_PATHS = new Set(["/"]);

/**
 * Client-side auth gate. Reads `aro.token` from localStorage on mount;
 * if it's missing and the route isn't public, redirects to /login.
 */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname() ?? "/";
  const isMarketing = MARKETING_PATHS.has(pathname);
  const isPublic = PUBLIC_PATHS.has(pathname) || isMarketing;
  // Marketing pages should never flash a loading state — they are the public face.
  const [ready, setReady] = useState(isMarketing);

  useEffect(() => {
    const hasToken = !!getToken();
    if (!hasToken && !isPublic) {
      router.replace("/login");
      return;
    }
    if (hasToken && isPublic) {
      router.replace("/today");
      return;
    }
    setReady(true);
  }, [pathname, isPublic, router]);

  if (!ready) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-sm text-cocoa-400">
        Loading…
      </div>
    );
  }
  return <>{children}</>;
}
