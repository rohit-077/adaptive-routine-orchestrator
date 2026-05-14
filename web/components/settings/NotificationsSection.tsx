"use client";

import { useEffect, useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Pill } from "../ui/Pill";
import { Button } from "../ui/Button";
import { ErrorBanner } from "../ui/Empty";
import {
  checkSupport,
  disablePush,
  enablePush,
  getCurrentSubscription,
} from "../../lib/push";

type State = "loading" | "unsupported" | "off" | "on";

export function NotificationsSection() {
  const [state, setState] = useState<State>("loading");
  const [reason, setReason] = useState<string>("");
  const [permission, setPermission] = useState<NotificationPermission | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { void refresh(); }, []);

  async function refresh() {
    const s = checkSupport();
    if (!s.ok) {
      setState("unsupported");
      setReason(s.reason);
      return;
    }
    setPermission(typeof Notification !== "undefined" ? Notification.permission : null);
    const sub = await getCurrentSubscription().catch(() => null);
    setState(sub ? "on" : "off");
  }

  async function turnOn() {
    setBusy(true);
    setError(null);
    try {
      await enablePush();
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function turnOff() {
    setBusy(true);
    setError(null);
    try {
      await disablePush();
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Push notifications</CardTitle>
      <p className="text-xs text-cocoa-500">
        Block-boundary nudges + behavioural prompts. Sent by the backend scheduler.
      </p>

      {error && <div className="mt-2"><ErrorBanner title="Push action failed" detail={error} /></div>}

      {state === "loading" && <p className="mt-3 text-xs text-cocoa-500">Checking…</p>}

      {state === "unsupported" && (
        <p className="mt-3 text-xs text-brand-700">Not available: {reason}</p>
      )}

      {(state === "on" || state === "off") && (
        <div className="mt-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Pill tone={state === "on" ? "good" : "neutral"}>
              {state === "on" ? "subscribed" : "off"}
            </Pill>
            {permission === "denied" && (
              <span className="text-xs text-brand-700">Permission denied — re-enable in browser settings.</span>
            )}
          </div>
          {state === "on" ? (
            <Button size="sm" variant="ghost" onClick={turnOff} disabled={busy}>
              {busy ? "…" : "Turn off"}
            </Button>
          ) : (
            <Button size="sm" onClick={turnOn} disabled={busy || permission === "denied"}>
              {busy ? "…" : "Enable"}
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}
