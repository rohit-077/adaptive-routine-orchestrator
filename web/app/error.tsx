"use client";

import { Card, CardTitle } from "../components/ui/Card";
import { Button } from "../components/ui/Button";

export default function GlobalError({
  error, reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <Card>
      <CardTitle>Something broke</CardTitle>
      <p className="mt-2 text-sm text-cocoa-700">{error.message || "Unexpected error."}</p>
      {error.digest && (
        <p className="mt-1 font-mono text-[10px] text-cocoa-400">trace: {error.digest}</p>
      )}
      <div className="mt-3 flex gap-2">
        <Button onClick={reset}>Try again</Button>
      </div>
    </Card>
  );
}
