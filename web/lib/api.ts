// Typed fetch wrapper for /api/v1.
// Auth: Authorization: Bearer <jwt> issued by /auth/login. Falls back to
// X-User-Id (api_contract.md §0) only when no token is stored, and only
// outside a production build — useful for the dev seed user, never live.

import type { ApiError } from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";

const TOKEN_KEY = "aro.token";
const USER_ID_KEY = "aro.user_id";

export function getToken(): string | undefined {
  if (typeof window === "undefined") return undefined;
  return window.localStorage?.getItem(TOKEN_KEY) ?? undefined;
}

export function setSession(token: string, userId: string) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
  window.localStorage.setItem(USER_ID_KEY, userId);
}

export function clearSession() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_ID_KEY);
}

function devUserId(): string | undefined {
  // Never honour the dev bypass in a production build — this branch is
  // dead-code-eliminated by Next's bundler since NODE_ENV is statically
  // "production" for `next build`.
  if (process.env.NODE_ENV === "production") return undefined;
  if (typeof window !== "undefined") {
    const stored = window.localStorage?.getItem(USER_ID_KEY);
    if (stored) return stored;
  }
  return process.env.NEXT_PUBLIC_DEV_USER_ID;
}

export class AroApiError extends Error {
  status: number;
  detail?: string;
  body: ApiError;
  constructor(body: ApiError) {
    super(body.title || `HTTP ${body.status}`);
    this.status = body.status;
    this.detail = body.detail;
    this.body = body;
  }
}

interface RequestOpts {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  idempotencyKey?: string;
  signal?: AbortSignal;
  /** Skip the auth header (used by /auth/login + /auth/signup). */
  skipAuth?: boolean;
}

function buildPath(path: string, query?: RequestOpts["query"]): string {
  if (!query) return `${API_BASE}${path}`;
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null) continue;
    sp.set(k, String(v));
  }
  const qs = sp.toString();
  return qs ? `${API_BASE}${path}?${qs}` : `${API_BASE}${path}`;
}

export async function apiFetch<T>(path: string, opts: RequestOpts = {}): Promise<T> {
  const { method = "GET", body, query, idempotencyKey, signal, skipAuth } = opts;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (!skipAuth) {
    const token = getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    } else {
      const uid = devUserId();
      if (uid) headers["X-User-Id"] = uid;
    }
  }
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;

  const res = await fetch(buildPath(path, query), {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let parsed: unknown = null;
  if (text) {
    try { parsed = JSON.parse(text); } catch { parsed = null; }
  }

  if (!res.ok) {
    // Auto-clear an expired/invalid session so the auth gate can redirect.
    if (res.status === 401 && !skipAuth && typeof window !== "undefined") {
      clearSession();
    }
    const err: ApiError = parsed && typeof parsed === "object"
      ? { type: "about:blank", title: "HTTPError", status: res.status, ...(parsed as object) }
      : {
          type: "about:blank",
          title: `HTTP ${res.status}`,
          status: res.status,
          detail: text ? text.slice(0, 500) : undefined,
        };
    throw new AroApiError(err);
  }
  if (parsed === null && text) {
    throw new AroApiError({
      type: "about:blank",
      title: "InvalidJSON",
      status: res.status,
      detail: text.slice(0, 500),
    });
  }
  return parsed as T;
}

export function newIdemKey(): string {
  return (typeof crypto !== "undefined" && "randomUUID" in crypto)
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
