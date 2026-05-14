// Tiny formatters. Avoid pulling date-fns just for these.

export function fmtTime(iso: string): string {
  // Accept "07:15" or full ISO. Render as 12h "7:15 AM".
  const m = iso.match(/^(\d{2}):(\d{2})/);
  if (!m) return iso;
  const h = parseInt(m[1], 10);
  const mm = m[2];
  const period = h >= 12 ? "PM" : "AM";
  const h12 = ((h + 11) % 12) + 1;
  return `${h12}:${mm} ${period}`;
}

export function fmtRange(start: string, end: string): string {
  return `${fmtTime(start)} – ${fmtTime(end)}`;
}

// Lowercase, compact 12h time: "9am", "9:30am", "12pm".
export function fmtTimeShort(iso: string): string {
  const d = new Date(iso);
  let h: number;
  let mm: string;
  if (!Number.isNaN(d.getTime())) {
    h = d.getHours();
    mm = String(d.getMinutes()).padStart(2, "0");
  } else {
    const m = iso.match(/^(\d{2}):(\d{2})/);
    if (!m) return iso;
    h = parseInt(m[1], 10);
    mm = m[2];
  }
  const period = h >= 12 ? "pm" : "am";
  const h12 = ((h + 11) % 12) + 1;
  return mm === "00" ? `${h12}${period}` : `${h12}:${mm}${period}`;
}

// "9am-12pm" — used in block list rows where the header already shows date.
export function fmtTimeRangeShort(start: string, end: string): string {
  return `${fmtTimeShort(start)}-${fmtTimeShort(end)}`;
}

// "13/05/2026" — used in detail views.
export function fmtDmy(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!m) return iso;
    return `${m[3]}/${m[2]}/${m[1]}`;
  }
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getFullYear()}`;
}

// "13/05/2026 · 9am-12pm · 3h" — used by detail views.
export function fmtBlockRange(start: string, end: string): string {
  const date = fmtDmy(start);
  const range = fmtTimeRangeShort(start, end);
  const s = new Date(start);
  const e = new Date(end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) {
    return `${date} · ${range}`;
  }
  const mins = Math.round((e.getTime() - s.getTime()) / 60000);
  if (mins <= 0) return `${date} · ${range}`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  const dur = h && m ? `${h}h ${m}m` : h ? `${h}h` : `${m}m`;
  return `${date} · ${range} · ${dur}`;
}

// "7:15 AM – 8:15 AM · 1h" — used by detail views where duration is useful.
export function fmtRangeWithDuration(start: string, end: string): string {
  const range = fmtRange(start, end);
  const s = new Date(start);
  const e = new Date(end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return range;
  const mins = Math.round((e.getTime() - s.getTime()) / 60000);
  if (mins <= 0) return range;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  const dur = h && m ? `${h}h ${m}m` : h ? `${h}h` : `${m}m`;
  return `${range} · ${dur}`;
}

// Hide internal agent terms from user-facing reason text. The planner /
// negotiator / constraint agents occasionally drop their own names into
// `reason` fields; users shouldn't see those words.
const _AGENT_TERMS = /\b(?:negotiator|negotiation|constraint agent|planner agent|the planner|the constraint|the negotiator)\b/gi;
export function cleanReason(text: string | null | undefined): string {
  if (!text) return "";
  return text
    .replace(_AGENT_TERMS, "the system")
    .replace(/\s+/g, " ")
    .trim();
}

export function pct(n: number): string {
  return `${Math.round(n * 100)}%`;
}

export function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function tomorrowIso(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

// "2026-05-12" -> "Tue, May 12, 2026" (US style).
export function fmtDate(iso: string): string {
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return iso;
  const y = Number(m[1]);
  const mo = Number(m[2]) - 1;
  const d = Number(m[3]);
  const dt = new Date(y, mo, d);
  return `${WEEKDAYS[dt.getDay()]}, ${MONTHS[mo]} ${d}, ${y}`;
}

// "Today" / "Tomorrow" / "Yesterday" / fmtDate-style for any other day.
export function relativeDay(iso: string): "Today" | "Tomorrow" | "Yesterday" | null {
  if (iso === todayIso()) return "Today";
  if (iso === tomorrowIso()) return "Tomorrow";
  const yest = new Date();
  yest.setDate(yest.getDate() - 1);
  if (iso === yest.toISOString().slice(0, 10)) return "Yesterday";
  return null;
}

export function isoWeekOf(d: Date = new Date()): string {
  // ISO 8601 week.
  const tmp = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = tmp.getUTCDay() || 7;
  tmp.setUTCDate(tmp.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(tmp.getUTCFullYear(), 0, 1));
  const weekNo = Math.ceil((((tmp.getTime() - yearStart.getTime()) / 86400000) + 1) / 7);
  return `${tmp.getUTCFullYear()}-W${String(weekNo).padStart(2, "0")}`;
}
