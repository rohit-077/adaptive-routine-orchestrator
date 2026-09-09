"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { Card } from "../../../components/ui/Card";
import { Button } from "../../../components/ui/Button";
import { ErrorBanner } from "../../../components/ui/Empty";
import { Pill } from "../../../components/ui/Pill";
import { getConversation, sendMessage, acceptPlan } from "../../../lib/endpoints";
import { AroApiError } from "../../../lib/api";
import { fmtRange } from "../../../lib/format";
import type { ChatTurn, Conversation } from "../../../lib/types";

interface PlanProposal {
  proposed_plan_id: string;
  blocks: Array<{ block_id?: string; kind: string; start: string; end: string }>;
  decisions?: Array<{ reason: string }>;
  supersedes?: string;
}

export default function ChatThreadPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = params?.id;
  const [conv, setConv] = useState<Conversation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [accepting, setAccepting] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const c = await getConversation(id);
      setConv(c);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [conv?.turns?.length]);

  async function send() {
    const text = draft.trim();
    if (!text || !id || sending) return;
    setSending(true);
    setError(null);
    setDraft("");
    // Optimistic user bubble — show immediately so the user can see what
    // they sent while the assistant is thinking.
    const optimisticId = `optimistic-${Date.now()}`;
    const optimisticTurn: ChatTurn = {
      id: optimisticId,
      role: "user",
      content: text,
      tool_call: null,
      tool_result: null,
      created_at: new Date().toISOString(),
    };
    setConv((prev) => prev ? { ...prev, turns: [...prev.turns, optimisticTurn] } : prev);
    try {
      const resp = await sendMessage(id, text);
      setConv((prev) => {
        if (!prev) return prev;
        // Replace the optimistic turn with the server-confirmed one.
        const withoutOptimistic = prev.turns.filter((t) => t.id !== optimisticId);
        const turns = [...withoutOptimistic, resp.user_turn, resp.assistant_turn];
        if (resp.tool_turn) turns.push(resp.tool_turn);
        return { ...prev, turns };
      });
    } catch (e) {
      // Keep the optimistic bubble so the user can retry without retyping.
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setSending(false);
    }
  }

  async function onAccept(proposal: PlanProposal) {
    setAccepting(proposal.proposed_plan_id);
    setError(null);
    try {
      await acceptPlan(proposal.proposed_plan_id, { alternative_index: 0 });
      router.push("/today");
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
      setAccepting(null);
    }
  }

  if (!id) return null;

  return (
    <div className="flex min-h-[80vh] flex-col gap-3">
      <div className="flex items-center justify-between">
        <Link href="/chat" className="text-xs text-cocoa-500 transition-colors hover:text-cocoa-900">
          ← All chats
        </Link>
        {conv?.plan_id && (
          <Pill tone="info">pinned to plan</Pill>
        )}
      </div>

      {error && <ErrorBanner title="Couldn't send" detail={error} />}

      <div className="flex-1 space-y-3 overflow-y-auto">
        {conv === null ? (
          <p className="text-sm text-cocoa-500">Loading…</p>
        ) : conv.turns.length === 0 ? (
          <Card>
            <p className="text-sm text-cocoa-700">
              Ask anything about your plan, or describe a change you want to make.
            </p>
          </Card>
        ) : (
          conv.turns.map((t) => (
            <Bubble key={t.id} turn={t} onAccept={onAccept} accepting={accepting} />
          ))
        )}
        {sending && <TypingBubble />}
        <div ref={bottomRef} />
      </div>

      <div className="sticky bottom-16 flex gap-2 border-t border-cream-300 bg-cream-50/95 pt-2 backdrop-blur">
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          rows={2}
          placeholder="Ask anything, or say what you want to change…"
          className="flex-1 resize-none rounded-2xl border border-taupe-300 bg-cream-50 px-4 py-2.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          disabled={sending}
        />
        <Button onClick={send} disabled={sending || !draft.trim()}>
          {sending ? "…" : "Send"}
        </Button>
      </div>
    </div>
  );
}

function fmtTurnTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function Bubble({ turn, onAccept, accepting }: {
  turn: ChatTurn;
  onAccept: (p: PlanProposal) => void;
  accepting: string | null;
}) {
  const ts = fmtTurnTime(turn.created_at);
  if (turn.role === "user") {
    return (
      <div className="flex flex-col items-end">
        <div className="max-w-[80%] rounded-3xl rounded-tr-md bg-brand-700 px-3.5 py-2 text-sm text-cream-50 shadow-sm shadow-brand-900/15">
          {turn.content}
        </div>
        {ts && <span className="mt-0.5 mr-2 text-[10px] text-cocoa-400">{ts}</span>}
      </div>
    );
  }
  if (turn.role === "assistant") {
    return (
      <div className="flex flex-col items-start">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-3xl rounded-tl-md border border-cream-300 bg-cream-50 px-3.5 py-2 text-sm leading-relaxed text-cocoa-900">
          {turn.content}
        </div>
        {ts && <span className="mt-0.5 ml-2 text-[10px] text-cocoa-400">{ts}</span>}
      </div>
    );
  }
  // tool turn — proposed plan card or error
  const result = turn.tool_result as Record<string, unknown> | null;
  const proposed = result?.proposed_plan_id as string | undefined;
  if (proposed) {
    const proposal: PlanProposal = {
      proposed_plan_id: proposed,
      blocks: (result?.blocks as PlanProposal["blocks"]) ?? [],
      decisions: result?.decisions as PlanProposal["decisions"],
      supersedes: result?.supersedes as string | undefined,
    };
    return (
      <Card>
        <p className="text-xs font-semibold uppercase tracking-wider text-brand-700">
          Proposed change
        </p>
        <p className="mt-1 text-sm text-cocoa-700">{turn.content}</p>
        <ul className="mt-2 space-y-1">
          {proposal.blocks.slice(0, 8).map((b, i) => (
            <li key={i} className="flex items-center justify-between rounded-xl bg-cream-100 px-3 py-1.5">
              <span className="text-xs font-medium capitalize text-cocoa-900">{b.kind}</span>
              <span className="tabular text-[10px] text-cocoa-500">{fmtRange(b.start, b.end)}</span>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex justify-end">
          <Button
            size="sm"
            onClick={() => onAccept(proposal)}
            disabled={accepting === proposal.proposed_plan_id}
          >
            {accepting === proposal.proposed_plan_id ? "Accepting…" : "Accept change"}
          </Button>
        </div>
      </Card>
    );
  }
  return (
    <div className="rounded-2xl border border-brand-200 bg-brand-50 px-3 py-2 text-xs text-brand-900">
      {turn.content}
    </div>
  );
}

function TypingBubble() {
  return (
    <div className="flex justify-start">
      <div className="rounded-3xl rounded-tl-md border border-cream-300 bg-cream-50 px-3.5 py-2 text-sm text-cocoa-500">
        <span className="inline-flex items-center gap-1">
          Thinking
          <span className="inline-flex gap-0.5">
            <span className="h-1 w-1 animate-pulse rounded-full bg-cocoa-400" style={{ animationDelay: "0ms" }} />
            <span className="h-1 w-1 animate-pulse rounded-full bg-cocoa-400" style={{ animationDelay: "150ms" }} />
            <span className="h-1 w-1 animate-pulse rounded-full bg-cocoa-400" style={{ animationDelay: "300ms" }} />
          </span>
        </span>
      </div>
    </div>
  );
}
