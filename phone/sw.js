/**
 * JARVIS Service Worker (V0.2)
 *
 * Minimal service worker required for PWA installability on iOS Safari.
 *
 * V0.2 strategy: Network-first for everything.
 * The phone must be on the same Wi-Fi as the PC for JARVIS to work,
 * so offline caching is not the priority yet.
 *
 * The SW is registered mainly to satisfy the PWA installation criteria.
 * A proper offline cache strategy will be added in a future version.
 */

// Self-destructing Service Worker to purge legacy V0.2 caches
self.addEventListener('install', (event) => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
      .then(() => self.registration.unregister())
      .then(() => self.clients.claim())
      .then(() => {
        return self.clients.matchAll({ type: 'window' }).then((clients) => {
          for (const client of clients) {
            client.navigate(client.url);
          }
        });
      })
  );
});

self.addEventListener('fetch', (event) => {
  event.respondWith(fetch(event.request));
});
