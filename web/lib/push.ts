// Browser-side web push: SW registration, VAPID subscribe/unsubscribe.
//
// Backend handles push fan-out — see api_contract.md §8. The frontend's job:
//   1. Register /sw.js
//   2. Ask Notification permission
//   3. Subscribe with VAPID public key (NEXT_PUBLIC_VAPID_PUBLIC_KEY)
//   4. POST endpoint + keys to /push/subscribe; remember subscription_id
//   5. DELETE on unsubscribe.

import { subscribePush, unsubscribePush } from "./endpoints";

const SUBSCRIPTION_ID_KEY = "aro:push_subscription_id";

export type PushSupport =
  | { ok: true }
  | { ok: false; reason: string };

export function checkSupport(): PushSupport {
  if (typeof window === "undefined") return { ok: false, reason: "Not in browser." };
  if (!("serviceWorker" in navigator)) return { ok: false, reason: "Service workers not supported." };
  if (!("PushManager" in window)) return { ok: false, reason: "Push API not supported." };
  if (typeof Notification === "undefined") return { ok: false, reason: "Notifications not supported." };
  if (!process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY) {
    return { ok: false, reason: "Missing NEXT_PUBLIC_VAPID_PUBLIC_KEY." };
  }
  return { ok: true };
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration> {
  const existing = await navigator.serviceWorker.getRegistration("/sw.js");
  if (existing) return existing;
  return navigator.serviceWorker.register("/sw.js");
}

export async function getCurrentSubscription(): Promise<PushSubscription | null> {
  const reg = await registerServiceWorker();
  return reg.pushManager.getSubscription();
}

export async function getStoredSubscriptionId(): Promise<string | null> {
  if (typeof localStorage === "undefined") return null;
  return localStorage.getItem(SUBSCRIPTION_ID_KEY);
}

export async function enablePush(): Promise<{ subscription_id: string }> {
  const support = checkSupport();
  if (!support.ok) throw new Error(support.reason);

  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error(`Notification permission: ${permission}`);

  const reg = await registerServiceWorker();
  const existing = await reg.pushManager.getSubscription();
  if (existing) await existing.unsubscribe();

  const sub = await reg.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY!),
  });

  const json = sub.toJSON() as { endpoint?: string; keys?: { p256dh?: string; auth?: string } };
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
    throw new Error("Browser returned an incomplete push subscription.");
  }
  const r = await subscribePush({
    endpoint: json.endpoint,
    keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
    user_agent: navigator.userAgent,
  });
  localStorage.setItem(SUBSCRIPTION_ID_KEY, r.subscription_id);
  return r;
}

export async function disablePush(): Promise<void> {
  const id = await getStoredSubscriptionId();
  const sub = await getCurrentSubscription();
  if (sub) await sub.unsubscribe().catch(() => {});
  if (id) {
    try { await unsubscribePush(id); } catch { /* fall through; clear local state */ }
  }
  if (typeof localStorage !== "undefined") localStorage.removeItem(SUBSCRIPTION_ID_KEY);
}

// VAPID keys ship as URL-safe base64; PushManager wants a Uint8Array.
function urlBase64ToUint8Array(base64: string): Uint8Array {
  const padding = "=".repeat((4 - (base64.length % 4)) % 4);
  const b64 = (base64 + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(b64);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}
