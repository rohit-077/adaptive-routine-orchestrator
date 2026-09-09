"use client";

import { useEffect, useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Button } from "../ui/Button";
import { Chip } from "../ui/Toggle";
import { ErrorBanner } from "../ui/Empty";
import { useRouter } from "next/navigation";
import { logout, patchMe, setPause } from "../../lib/endpoints";
import { AroApiError, clearSession } from "../../lib/api";
import type { Difficulty, MeProfile, NotificationFrequency } from "../../lib/types";

const DIFFICULTIES: Difficulty[] = ["easy", "medium", "hard"];
const FREQS: NotificationFrequency[] = ["low", "medium", "high"];

export function ProfileSection({ me, onChanged }: { me: MeProfile; onChanged: () => void }) {
  const router = useRouter();
  const [name, setName] = useState(me.name ?? "");
  const [wakeTime, setWakeTime] = useState(me.wake_time ?? "");
  const [sleepStart, setSleepStart] = useState(me.sleep_window?.start ?? "");
  const [sleepEnd, setSleepEnd] = useState(me.sleep_window?.end ?? "");
  const [freq, setFreq] = useState<NotificationFrequency>(me.notification_frequency);
  const [difficulty, setDifficulty] = useState(me.difficulty);
  const [pausedUntil, setPausedUntil] = useState(me.paused_until ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setName(me.name ?? "");
    setWakeTime(me.wake_time ?? "");
    setSleepStart(me.sleep_window?.start ?? "");
    setSleepEnd(me.sleep_window?.end ?? "");
    setFreq(me.notification_frequency);
    setDifficulty(me.difficulty);
    setPausedUntil(me.paused_until ?? "");
  }, [me]);

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const patch: Parameters<typeof patchMe>[0] = {
        notification_frequency: freq,
        difficulty,
      };
      if (name !== (me.name ?? "")) patch.name = name.trim();
      if (wakeTime) patch.wake_time = wakeTime;
      if (sleepStart && sleepEnd) patch.sleep_window = { start: sleepStart, end: sleepEnd };
      await patchMe(patch);
      onChanged();
      setSaved(true);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function applyPause(value: string | null) {
    setBusy(true);
    setError(null);
    try {
      await setPause(value);
      onChanged();
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Profile</CardTitle>
      {error && <div className="mt-2"><ErrorBanner title="Couldn't save" detail={error} /></div>}

      <div className="mt-3 grid grid-cols-2 gap-3">
        <Labelled label="Name">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Your name"
            maxLength={100}
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
        </Labelled>
        <Labelled label="Email">
          <input
            type="text"
            value={me.email ?? ""}
            readOnly
            className="w-full rounded-xl border border-cream-300 bg-cream-100 px-3 py-1.5 text-sm text-cocoa-700"
          />
        </Labelled>
        <Labelled label="Wake time">
          <input
            type="time"
            value={wakeTime}
            onChange={(e) => setWakeTime(e.target.value)}
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
        </Labelled>
        <Labelled label="Notifications">
          <select
            value={freq}
            onChange={(e) => setFreq(e.target.value as NotificationFrequency)}
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          >
            {FREQS.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        </Labelled>
        <Labelled label="Sleep start">
          <input
            type="time"
            value={sleepStart}
            onChange={(e) => setSleepStart(e.target.value)}
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
        </Labelled>
        <Labelled label="Sleep end">
          <input
            type="time"
            value={sleepEnd}
            onChange={(e) => setSleepEnd(e.target.value)}
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
        </Labelled>
      </div>

      <div className="mt-4">
        <p className="mb-1.5 text-xs font-medium text-cocoa-700">Difficulty per domain</p>
        <ul className="space-y-1.5">
          {me.domains.map((d) => (
            <li key={d} className="flex items-center justify-between gap-2">
              <span className="text-sm capitalize text-cocoa-900">{d}</span>
              <div className="flex gap-1">
                {DIFFICULTIES.map((diff) => (
                  <Chip
                    key={diff}
                    selected={difficulty[d] === diff}
                    onClick={() => setDifficulty({ ...difficulty, [d]: diff })}
                  >
                    {diff}
                  </Chip>
                ))}
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-4 flex justify-end gap-2">
        {saved && <span className="self-center text-xs text-sage-700">Saved</span>}
        <Button onClick={save} disabled={busy}>{busy ? "Saving…" : "Save profile"}</Button>
      </div>

      <div className="mt-5 border-t border-cream-300 pt-3">
        <p className="text-sm font-medium text-cocoa-900">Pause</p>
        <p className="text-xs text-cocoa-500">Scoring suspended. Streaks freeze. Pushes off.</p>
        <div className="mt-2 flex items-center gap-2">
          <input
            type="date"
            value={pausedUntil}
            onChange={(e) => setPausedUntil(e.target.value)}
            className="flex-1 rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => applyPause(pausedUntil || null)}
            disabled={busy || !pausedUntil}
          >
            Pause until
          </Button>
          {me.paused_until && (
            <Button variant="ghost" size="sm" onClick={() => applyPause(null)} disabled={busy}>
              Resume
            </Button>
          )}
        </div>
        {me.paused_until && (
          <p className="mt-1 text-xs text-brand-700">
            Currently paused through {me.paused_until}.
          </p>
        )}
      </div>

      <div className="mt-5 border-t border-cream-300 pt-3">
        <Button
          variant="outline"
          size="sm"
          onClick={async () => {
            // Best-effort server-side revocation — sign-out proceeds either way.
            try { await logout(); } catch { /* token may already be expired/invalid */ }
            clearSession();
            router.replace("/login");
          }}
        >
          Sign out
        </Button>
      </div>
    </Card>
  );
}

function Labelled({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-cocoa-500">{label}</span>
      {children}
    </label>
  );
}

