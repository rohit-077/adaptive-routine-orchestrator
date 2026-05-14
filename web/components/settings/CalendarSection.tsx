"use client";

import { useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Button } from "../ui/Button";
import { Chip } from "../ui/Toggle";
import { ErrorBanner } from "../ui/Empty";
import { useFetch } from "../../lib/hooks";
import { listCalendarEvents, createCalendarEvent } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { fmtRange } from "../../lib/format";

const DAYS: Array<{ id: string; label: string }> = [
  { id: "MO", label: "Mo" },
  { id: "TU", label: "Tu" },
  { id: "WE", label: "We" },
  { id: "TH", label: "Th" },
  { id: "FR", label: "Fr" },
  { id: "SA", label: "Sa" },
  { id: "SU", label: "Su" },
];

export function CalendarSection() {
  const { data, error, loading, refresh } = useFetch(listCalendarEvents, []);
  const [label, setLabel] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [days, setDays] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [opError, setOpError] = useState<string | null>(null);

  function toggleDay(id: string) {
    setDays(days.includes(id) ? days.filter((d) => d !== id) : [...days, id]);
  }

  async function add() {
    if (!label.trim() || !start || !end) return;
    setBusy(true);
    setOpError(null);
    const today = new Date().toISOString().slice(0, 10);
    const starts_at = `${today}T${start}:00`;
    const ends_at = `${today}T${end}:00`;
    const rrule = days.length > 0 ? `FREQ=WEEKLY;BYDAY=${days.join(",")}` : undefined;
    try {
      await createCalendarEvent({ label: label.trim(), starts_at, ends_at, rrule });
      setLabel(""); setStart(""); setEnd(""); setDays([]);
      refresh();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Calendar</CardTitle>
      <p className="text-xs text-cocoa-500">Fixed events the planner respects. Manual entry only for MVP.</p>
      {error && <ErrorBanner title="Couldn't load events" detail={String(error)} />}
      {opError && <ErrorBanner title="Operation failed" detail={opError} />}

      <div className="mt-3 space-y-2">
        <input
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder="Label (e.g. Standup)"
          className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
        <div className="grid grid-cols-2 gap-2">
          <input
            type="time"
            value={start}
            onChange={(e) => setStart(e.target.value)}
            className="tabular rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
          <input
            type="time"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
            className="tabular rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
        </div>
        <div className="flex flex-wrap gap-1">
          {DAYS.map((d) => (
            <Chip key={d.id} selected={days.includes(d.id)} onClick={() => toggleDay(d.id)}>
              {d.label}
            </Chip>
          ))}
        </div>
        <div className="flex justify-end">
          <Button size="sm" onClick={add} disabled={busy || !label.trim() || !start || !end}>Add</Button>
        </div>
      </div>

      <ul className="mt-3 space-y-1.5">
        {loading && <li className="text-xs text-cocoa-500">Loading…</li>}
        {(data ?? []).map((ev) => (
          <li key={ev.event_id} className="rounded-xl border border-cream-300 bg-cream-100 px-3 py-1.5">
            <p className="text-sm text-cocoa-900">{ev.label}</p>
            <p className="tabular text-xs text-cocoa-500">
              {fmtRange(ev.starts_at.slice(11, 16), ev.ends_at.slice(11, 16))}
              {ev.rrule && <span className="ml-2 font-mono text-[10px] text-cocoa-400">{ev.rrule}</span>}
            </p>
          </li>
        ))}
        {!loading && (data ?? []).length === 0 && (
          <li className="text-xs text-cocoa-500">No events yet.</li>
        )}
      </ul>
    </Card>
  );
}
