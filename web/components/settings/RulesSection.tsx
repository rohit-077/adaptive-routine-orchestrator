"use client";

import { useEffect, useMemo, useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Pill } from "../ui/Pill";
import { Button } from "../ui/Button";
import { ErrorBanner } from "../ui/Empty";
import { getRules, patchRule } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { Domain, RuleEntry, RulesByDomain } from "../../lib/types";

export function RulesSection({ userDomains }: { userDomains: Domain[] }) {
  const [bundles, setBundles] = useState<RulesByDomain[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [opError, setOpError] = useState<string | null>(null);
  const [reasonFor, setReasonFor] = useState<string | null>(null);
  const [reasonText, setReasonText] = useState("");

  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const r = await getRules();
      const arr = Array.isArray(r) ? r : [r];
      setBundles(arr as RulesByDomain[]);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setLoading(false);
    }
  }

  async function setDisabled(rule: RuleEntry, disabled: boolean, reason?: string) {
    if (!rule.user_toggleable) return;
    setBusy(true);
    setOpError(null);
    try {
      await patchRule(rule.id, { disabled, reason: reason ?? null });
      await load();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function resetDomain(b: RulesByDomain) {
    setBusy(true);
    setOpError(null);
    try {
      const disabledToggleable = [...b.soft, ...b.preferences].filter(
        (r) => r.disabled && r.user_toggleable,
      );
      for (const r of disabledToggleable) {
        await patchRule(r.id, { disabled: false, reason: null });
      }
      await load();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  const visibleBundles = useMemo(() => {
    const allowed = new Set<Domain | "all">(userDomains.length > 0 ? userDomains : []);
    return bundles.filter((b) => userDomains.length === 0 || b.domain === "all" || allowed.has(b.domain as Domain));
  }, [bundles, userDomains]);

  function matches(r: RuleEntry, q: string) {
    if (!q) return true;
    const s = q.toLowerCase();
    return r.text.toLowerCase().includes(s) || r.rationale.toLowerCase().includes(s);
  }

  return (
    <Card>
      <CardTitle>Rules</CardTitle>
      <p className="text-xs text-cocoa-500">
        Hard rules are locked — change difficulty to soften. Disabling a soft rule needs a reason.
      </p>
      {error && <ErrorBanner title="Couldn't load rules" detail={error} />}
      {opError && <ErrorBanner title="Operation failed" detail={opError} />}

      <input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Search rules…"
        className="mt-3 w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
      />

      {loading && <p className="mt-3 text-xs text-cocoa-500">Loading rules…</p>}

      <div className="mt-3 space-y-2">
        {visibleBundles.map((b) => {
          const all = [...b.hard, ...b.soft, ...b.preferences];
          const filtered = all.filter((r) => matches(r, search));
          if (search && filtered.length === 0) return null;
          const enabledCount = all.filter((r) => !r.disabled).length;
          const isOpen = !!open[b.domain] || !!search;
          const toggleableDisabled = [...b.soft, ...b.preferences].filter(
            (r) => r.disabled && r.user_toggleable,
          ).length;

          return (
            <div key={b.domain} className="overflow-hidden rounded-2xl border border-cream-300 bg-cream-100">
              <button
                onClick={() => setOpen((o) => ({ ...o, [b.domain]: !o[b.domain] }))}
                className="flex w-full items-center justify-between p-3 text-left transition-colors hover:bg-cream-100"
              >
                <span className="text-sm font-medium capitalize text-cocoa-900">{b.domain}</span>
                <span className="tabular text-xs text-cocoa-500">
                  {enabledCount} / {all.length} enabled
                </span>
                <span className="ml-2 text-cocoa-400">{isOpen ? "▾" : "▸"}</span>
              </button>
              {isOpen && (
                <div className="border-t border-cream-300 p-3">
                  {toggleableDisabled > 0 && (
                    <div className="mb-2 flex justify-end">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => resetDomain(b)}
                        disabled={busy}
                      >
                        Reset to defaults ({toggleableDisabled})
                      </Button>
                    </div>
                  )}
                  <ul className="space-y-1.5">
                    {filtered.map((r) => (
                      <li key={r.id} className="rounded-xl bg-cream-100 p-2.5">
                        <RuleRow
                          rule={r}
                          busy={busy}
                          asking={reasonFor === r.id}
                          reasonText={reasonText}
                          onAsk={() => { setReasonFor(r.id); setReasonText(""); }}
                          onCancelAsk={() => { setReasonFor(null); setReasonText(""); }}
                          onChangeReason={setReasonText}
                          onConfirmDisable={async () => {
                            const reason = reasonText.trim() || undefined;
                            setReasonFor(null);
                            setReasonText("");
                            await setDisabled(r, true, reason);
                          }}
                          onEnable={() => setDisabled(r, false)}
                        />
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          );
        })}
        {!loading && visibleBundles.length === 0 && (
          <p className="text-xs text-cocoa-500">No rules loaded.</p>
        )}
      </div>
    </Card>
  );
}

function RuleRow({
  rule, busy, asking, reasonText,
  onAsk, onCancelAsk, onChangeReason, onConfirmDisable, onEnable,
}: {
  rule: RuleEntry;
  busy: boolean;
  asking: boolean;
  reasonText: string;
  onAsk: () => void;
  onCancelAsk: () => void;
  onChangeReason: (s: string) => void;
  onConfirmDisable: () => void;
  onEnable: () => void;
}) {
  const tierTone = rule.tier === "hard" ? "warn" : rule.tier === "soft" ? "info" : "neutral";
  const locked = !rule.user_toggleable;

  return (
    <div>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <Pill tone={tierTone}>{rule.tier}</Pill>
            {locked && (
              <span title="Required by template — change difficulty to soften." className="text-xs text-cocoa-400">🔒</span>
            )}
            {rule.disabled && <Pill tone="bad">disabled</Pill>}
          </div>
          <p className="mt-1 text-sm text-cocoa-900">{rule.text}</p>
          <p className="mt-0.5 text-xs text-cocoa-500">{rule.rationale}</p>
          {rule.disabled_reason && (
            <p className="mt-0.5 text-xs italic text-cocoa-500">Reason: {rule.disabled_reason}</p>
          )}
        </div>
        {!locked && !asking && (
          rule.disabled ? (
            <Button size="sm" variant="ghost" onClick={onEnable} disabled={busy}>Enable</Button>
          ) : (
            <Button size="sm" variant="ghost" onClick={onAsk} disabled={busy}>Disable</Button>
          )
        )}
      </div>
      {asking && (
        <div className="mt-2 space-y-1.5">
          <input
            value={reasonText}
            onChange={(e) => onChangeReason(e.target.value)}
            placeholder="Optional reason (e.g. I work nights)"
            className="w-full rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-xs text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          />
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="ghost" onClick={onCancelAsk} disabled={busy}>Cancel</Button>
            <Button size="sm" variant="danger" onClick={onConfirmDisable} disabled={busy}>Disable rule</Button>
          </div>
        </div>
      )}
    </div>
  );
}
