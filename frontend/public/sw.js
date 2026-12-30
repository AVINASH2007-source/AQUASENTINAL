/* AQUASENTINAL Service Worker: app-shell cache, offline read snapshots, Background Sync, and Push. */
const SHELL_CACHE = "vellamai-shell-v2";
const DATA_CACHE = "vellamai-public-data-v2";
const SHELL_ASSETS = ["/", "/index.html", "/chennai.png"];
const PUBLIC_CACHEABLE = ["/api/v1/risk-zones", "/api/v1/notifications"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_ASSETS).catch(() => undefined))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== DATA_CACHE)
          .map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Network-first for safe public read endpoints so offline citizens see last-known data.
  if (PUBLIC_CACHEABLE.some((p) => url.pathname === p)) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(DATA_CACHE).then((c) => c.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req).then((cached) => cached || new Response("[]", { headers: { "Content-Type": "application/json" } })))
    );
    return;
  }

  // Never cache other API calls (auth, staff operations, private data).
  if (url.pathname.startsWith("/api/")) return;

  // Network first: avoid serving stale app builds after a development restart.
  event.respondWith(
    fetch(req).then((res) => {
      if (res.ok && res.type === "basic") {
        const copy = res.clone();
        event.waitUntil(caches.open(SHELL_CACHE).then((c) => c.put(req, copy)));
      }
      return res;
    }).catch(async () => {
      const cached = await caches.match(req);
      if (cached) return cached;
      if (req.mode === "navigate") {
        const shell = await caches.match("/index.html");
        if (shell) return shell;
      }
      return Response.error();
    })
  );
});

// Background Sync: notify open clients to flush IndexedDB offline queue.
self.addEventListener("sync", (event) => {
  if (event.tag === "vellamai-offline-sync") {
    event.waitUntil(
      self.clients.matchAll({ includeUncontrolled: true }).then((clients) => {
        for (const client of clients) {
          client.postMessage({ type: "vellamai.bg_sync" });
        }
      })
    );
  }
});

// Web Push notification handler.
self.addEventListener("push", (event) => {
  const data = event.data ? (() => { try { return event.data.json(); } catch { return { title: "AQUASENTINAL Alert", body: event.data.text() }; } })() : { title: "AQUASENTINAL Alert", body: "Check latest flood advisory." };
  event.waitUntil(
    self.registration.showNotification(data.title || "AQUASENTINAL Flood Alert", {
      body: data.body || "New emergency update available.",
      tag: data.tag || "vellamai-alert",
      data: { url: data.url || "/#alerts" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = (event.notification.data && event.notification.data.url) || "/#alerts";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if ("focus" in client) {
          client.navigate(target);
          return client.focus();
        }
      }
      return self.clients.openWindow(target);
    })
  );
});
