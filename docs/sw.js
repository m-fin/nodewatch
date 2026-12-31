// Offline support. Network first, with the saved copy as a fallback.
const CACHE = "nodewatch-v1";
const PREFIX = "nodewatch-";
const PRECACHE = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/icon-maskable-512.png",
  "./icons/apple-touch-icon.png"
];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(PRECACHE.map(p => new Request(p, {cache: 'reload'})))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith(PREFIX) && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  const url = new URL(req.url);
  const scope = new URL(self.registration.scope);
  if (req.method !== 'GET' || url.origin !== self.location.origin || !url.pathname.startsWith(scope.pathname) || req.headers.has('range')) return;
  const plain = new URL(url.pathname, url.origin).href;
  const known = PRECACHE.some(p => new URL(p, scope).href === plain);
  if (!known) return;
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    try {
      const res = await fetch(req);
      if (res.ok && res.status === 200) {
        const copy = res.clone();
        e.waitUntil(c.put(plain, copy));
        return res;
      }
      if (res.status >= 500) {
        const hit = await c.match(plain);
        if (hit) return hit;
      }
      return res;
    } catch (err) {
      const hit = await c.match(plain);
      return hit || Response.error();
    }
  })());
});
