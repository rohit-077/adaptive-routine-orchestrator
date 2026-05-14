// ARO service worker — handles incoming web pushes + click-through.
// Backend (api/services/push.py) sends payloads matching `data` below.

self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (err) {
    payload = { title: "ARO", body: event.data ? event.data.text() : "" };
  }

  const title = payload.title || "ARO";
  const options = {
    body: payload.body || "",
    icon: payload.icon || "/icon-192.png",
    badge: payload.badge || "/icon-192.png",
    tag: payload.tag || "aro-default",
    renotify: !!payload.renotify,
    data: {
      url: payload.url || "/today",
      block_id: payload.block_id || null,
      task_id: payload.task_id || null,
    },
    actions: payload.actions || [],
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/today";

  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of all) {
      try {
        const u = new URL(client.url);
        if (u.pathname === url || u.pathname === "/") {
          client.focus();
          if ("navigate" in client) await client.navigate(url);
          return;
        }
      } catch {}
    }
    if (self.clients.openWindow) await self.clients.openWindow(url);
  })());
});
