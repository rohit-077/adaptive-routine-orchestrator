"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { ErrorBanner } from "../../components/ui/Empty";
import { listConversations, createConversation, getToday } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { ConversationSummaryItem } from "../../lib/types";

export default function ChatListPage() {
  const router = useRouter();
  const [items, setItems] = useState<ConversationSummaryItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const resp = await listConversations();
      setItems(resp.items);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    }
  }

  useEffect(() => { load(); }, []);

  async function startNew(pinToToday: boolean) {
    setBusy(true);
    setError(null);
    try {
      let plan_id: string | null = null;
      if (pinToToday) {
        try {
          const today = await getToday();
          plan_id = today.plan_id ?? null;
        } catch {
          // No plan? Start unpinned.
        }
      }
      const conv = await createConversation({ plan_id });
      router.push(`/chat/${conv.id}`);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Chat</p>
          <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">Assistant</h1>
        </div>
        <Button size="sm" onClick={() => startNew(true)} disabled={busy}>
          New chat
        </Button>
      </div>

      {error && <ErrorBanner title="Couldn't load conversations" detail={error} />}

      {items === null && !error && (
        <p className="text-sm text-cocoa-500">Loading…</p>
      )}

      {items && items.length === 0 && (
        <Card>
          <p className="text-sm text-cocoa-700">
            No conversations yet. Start one to ask questions about your plan or
            request changes.
          </p>
        </Card>
      )}

      {items && items.length > 0 && (
        <ul className="space-y-2">
          {items.map((it) => (
            <li key={it.id}>
              <Link
                href={`/chat/${it.id}`}
                className="block rounded-2xl border border-cream-300 bg-cream-50 px-3.5 py-3 transition-colors hover:border-taupe-300 hover:bg-cream-100"
              >
                <div className="flex items-baseline justify-between gap-2">
                  <p className="truncate text-sm font-medium text-cocoa-900">
                    {it.title || "(untitled)"}
                  </p>
                  <span className="tabular shrink-0 text-[10px] text-cocoa-500">
                    {new Date(it.updated_at).toLocaleString()}
                  </span>
                </div>
                {it.last_message_preview && (
                  <p className="mt-1 line-clamp-2 text-xs text-cocoa-700">
                    {it.last_message_preview}
                  </p>
                )}
                {it.plan_id && (
                  <p className="mt-1 text-[10px] uppercase tracking-wider text-brand-700">
                    pinned to a plan
                  </p>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
