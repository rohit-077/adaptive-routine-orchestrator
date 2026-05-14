"use client";

import { usePathname } from "next/navigation";
import { AuthGate } from "./AuthGate";
import { BottomNav } from "./BottomNav";
import { TopBar } from "./TopBar";

const MARKETING_PATHS = new Set(["/"]);

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "/";
  const isMarketing = MARKETING_PATHS.has(pathname);

  if (isMarketing) {
    return <AuthGate>{children}</AuthGate>;
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col">
      <TopBar />
      <main className="flex-1 px-4 pb-6 pt-4">
        <AuthGate>{children}</AuthGate>
      </main>
      <BottomNav />
    </div>
  );
}
