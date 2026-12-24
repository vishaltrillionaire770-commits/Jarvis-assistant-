/* JARVIS PWA service worker.
 *
 * Caches only the static app shell (HTML/CSS/JS/icons) so the UI opens
 * instantly and works even with a flaky connection to the JARVIS backend.
 * It deliberately does NOT cache /chat, /memory, /tools, /logs or the
 * /ws/chat websocket -- those must always hit the real local server, since
 * serving a stale cached answer for "what's my battery level" would be
 * actively wrong. Network-first, falling back to cache, for everything
 * else (so a UI update on the server is picked up next time you're online).
 */
const CACHE_NAME = "jarvis-shell-v1";
const SHELL_FILES = [
  "/",
  "/static/styles.css",
  "/static/app.js",
  "/static/manifest.webmanifest",
  "/static/icon-192.png",
  "/static/icon-512.png",
];

const NEVER_CACHE_PATHS = ["/chat", "/memory", "/tools", "/logs", "/ws/", "/health"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET") return; // never intercept POST/PUT/DELETE
  if (NEVER_CACHE_PATHS.some((p) => url.pathname.startsWith(p))) return; // let these hit the network directly

  event.respondWith(
    fetch(event.request)
      .then((response) => {
        const copy = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        return response;
      })
      .catch(() => caches.match(event.request))
  );
});
