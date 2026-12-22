/* Pustakam (पुस्तकम्) — keeps the offline app's pages and scripts on the device.
   Notes never pass through here: they are only in the encrypted store. */
const CACHE = 'pustakam-{{ asset_v }}';
const FILES = {{ files|tojson }};

self.addEventListener('install', e => e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(FILES.map(f => new Request(f, { cache: 'reload', credentials: 'omit' })));
    await self.skipWaiting();
})()));

self.addEventListener('activate', e => e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('pustakam-') && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
})()));

self.addEventListener('fetch', e => {
    const u = new URL(e.request.url);
    if (e.request.method !== 'GET' || u.origin !== location.origin) return;
    if (e.request.mode === 'navigate') {
        if (u.pathname === '/offline') e.respondWith(caches.match('/offline', { ignoreSearch: true }).then(r => r || fetch(e.request)));
        else if (u.pathname === '/') e.respondWith(fetch(e.request).catch(() => caches.match('/offline')));
    } else if (u.pathname.startsWith('/static/')) {
        e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
    }
});
