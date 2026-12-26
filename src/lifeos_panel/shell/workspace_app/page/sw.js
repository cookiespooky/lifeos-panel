// Страницы без Мака: вид страницы (index.html и /lib/ — стили, скрипты, шрифты) — из сети, копия — в кеш телефона.
// Сеть молчит дольше SLOW, Мак спит (502/504) или нет интернета — вид из кеша, а данные страница берёт из своей копии
// (page.js, «последние данные»). /api/, вход, билет и свои представления (/views/) мимо кеша.
const CACHE = 'lifeos-pages-v5';
const DOWN = new Set([502, 503, 504]);
const SLOW = 4000;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('lifeos-pages-') && k !== CACHE).map(k => caches.delete(k)))).catch(() => {}).then(() => self.clients.claim())));

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname === '/frame' || url.pathname.startsWith('/frame/lib/')) return;
  const key = url.pathname === '/' ? '/' : url.pathname.startsWith('/lib/') ? url.pathname + url.search : null;
  if (!key) return;
  e.respondWith((async () => {
    let cache, hit;
    try {
      cache = await caches.open(CACHE);
      hit = await cache.match(key);
      if (!hit && url.search && self.navigator.onLine === false) hit = await cache.match(url.pathname);
    } catch { return fetch(e.request); }
    const net = (async () => {
      try {
        const r = await fetch(e.request);
        if (r.ok && !r.redirected) {
          e.waitUntil(cache.put(key, r.clone()).catch(() => {}));
          if (url.search) e.waitUntil(cache.put(url.pathname, r.clone()).catch(() => {}));
          return r;
        }
        if (DOWN.has(r.status)) return hit || r;
        return r;
      } catch (err) {
        if (hit) return hit;
        throw err;
      }
    })();
    if (!hit) return net;
    e.waitUntil(net.catch(() => {}));
    return Promise.race([net, new Promise(ok => setTimeout(() => ok(hit), SLOW))]);
  })());
});

// оболочка попросила забыть (выход): кеш вида — тоже
self.addEventListener('message', e => {
  if (e.data && e.data.type === 'workspace-forget') e.waitUntil(caches.delete(CACHE));
});
