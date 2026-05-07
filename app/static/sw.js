/**
 * Quayt — Service Worker (Faz 19)
 *
 * Görevler:
 *  1. Static asset cache (CSS, JS, images, fonts)
 *  2. Offline fallback (sinyal kesilirse offline.html göster)
 *  3. Network-first for HTML (taze surum), Cache-first for static
 *  4. Background sync queue (offline aksiyonlar — gelecek)
 *  5. Push notification handler (Web Push)
 *
 * Lifecycle:
 *  - install: temel asset'leri cache'le
 *  - activate: eski cache'leri sil
 *  - fetch: route bazli strateji
 */

const CACHE_VERSION = "quayt-v1";
const STATIC_CACHE = `${CACHE_VERSION}-static`;
const RUNTIME_CACHE = `${CACHE_VERSION}-runtime`;

// Pre-cache (install zamani)
const PRECACHE_URLS = [
    "/offline",
    "/static/style.css",
    "/static/manifest.json",
    "/static/img/icon-192.png",
    "/static/img/icon-512.png",
];

// Install — onceki cache'leri temizleyip yenilerini kur
self.addEventListener("install", (event) => {
    event.waitUntil(
        caches
            .open(STATIC_CACHE)
            .then((cache) => cache.addAll(PRECACHE_URLS).catch(() => {
                // Bazi asset'ler yoksa devam et, kritik degil
            }))
            .then(() => self.skipWaiting())
    );
});

// Activate — eski cache'leri temizle
self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys
                    .filter((k) => !k.startsWith(CACHE_VERSION))
                    .map((k) => caches.delete(k))
            )
        ).then(() => self.clients.claim())
    );
});

// Fetch — strateji secimi
self.addEventListener("fetch", (event) => {
    const { request } = event;
    const url = new URL(request.url);

    // POST/PUT/DELETE — cache'leme, direk network'e
    if (request.method !== "GET") {
        return;
    }

    // API istekleri — network-first, fallback offline JSON
    if (url.pathname.startsWith("/api/")) {
        event.respondWith(
            fetch(request).catch(() =>
                new Response(
                    JSON.stringify({
                        offline: true,
                        detail: "Aglar baglantisi yok — istek kuyruga eklendi",
                    }),
                    {
                        status: 503,
                        headers: { "Content-Type": "application/json" },
                    }
                )
            )
        );
        return;
    }

    // Static asset — cache-first
    if (
        url.pathname.startsWith("/static/") ||
        url.pathname.endsWith(".css") ||
        url.pathname.endsWith(".js") ||
        url.pathname.match(/\.(png|jpg|jpeg|svg|woff|woff2)$/)
    ) {
        event.respondWith(
            caches.match(request).then((cached) => {
                if (cached) return cached;
                return fetch(request).then((response) => {
                    if (response.ok) {
                        const clone = response.clone();
                        caches.open(RUNTIME_CACHE).then((cache) => {
                            cache.put(request, clone);
                        });
                    }
                    return response;
                });
            })
        );
        return;
    }

    // HTML sayfa — network-first, offline fallback
    event.respondWith(
        fetch(request)
            .then((response) => {
                // Basarili HTML'i runtime cache'e koy
                if (response.ok && request.headers.get("accept")?.includes("text/html")) {
                    const clone = response.clone();
                    caches.open(RUNTIME_CACHE).then((cache) => {
                        cache.put(request, clone);
                    });
                }
                return response;
            })
            .catch(() =>
                caches.match(request).then((cached) => {
                    if (cached) return cached;
                    return caches.match("/offline");
                })
            )
    );
});

// Push notification handler (Faz 19.2)
self.addEventListener("push", (event) => {
    if (!event.data) return;
    let data;
    try {
        data = event.data.json();
    } catch {
        data = { title: "Quayt Bildirim", body: event.data.text() };
    }

    const options = {
        body: data.body || "",
        icon: data.icon || "/static/img/icon-192.png",
        badge: data.badge || "/static/img/icon-192.png",
        tag: data.tag,
        data: { url: data.url || "/" },
        vibrate: data.vibrate || [200, 100, 200],
        requireInteraction: data.requireInteraction || false,
    };

    event.waitUntil(
        self.registration.showNotification(data.title || "Quayt", options)
    );
});

// Notification click — bildirime tiklayinca ilgili sayfayi ac
self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    const url = event.notification.data?.url || "/";

    event.waitUntil(
        clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientList) => {
            // Mevcut acik tab varsa odaklan
            for (const client of clientList) {
                if (client.url.includes(url) && "focus" in client) {
                    return client.focus();
                }
            }
            // Yoksa yeni ac
            if (clients.openWindow) {
                return clients.openWindow(url);
            }
        })
    );
});

// Background sync — offline kuyruk (gelecek faz icin yer tutucu)
self.addEventListener("sync", (event) => {
    if (event.tag === "quayt-offline-queue") {
        event.waitUntil(syncOfflineQueue());
    }
});

async function syncOfflineQueue() {
    // TODO: IndexedDB'den bekleyen istekleri al, server'a gonder
    console.log("[SW] offline queue sync triggered");
}
