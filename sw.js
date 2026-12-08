/* Cache only the public app shell, never login, API replies or streamed content. */
const CACHE = 'jarvis-lite-shell-v1';
const SHELL = ['/', '/agent.js'];
self.addEventListener('install', event => event.waitUntil((async () => {
    const cache = await caches.open(CACHE); await cache.addAll(SHELL); await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key.startsWith('jarvis-lite-shell-') && key !== CACHE) await caches.delete(key);
    await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
    const r = event.request, u = new URL(r.url);
    if (r.method !== 'GET' || u.origin !== self.location.origin || !SHELL.includes(u.pathname)) return;
    event.respondWith((async () => {
        const cache = await caches.open(CACHE);
        try { const res = await fetch(r); if (res.ok) await cache.put(u.pathname, res.clone()); return res; }
        catch (err) { const cached = await cache.match(u.pathname); if (cached) return cached; throw err; }
    })());
});
