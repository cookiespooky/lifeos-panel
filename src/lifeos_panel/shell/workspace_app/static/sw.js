// Оболочка без связи. Вид оболочки (страница, стили, скрипт, шрифты) берётся из сети, а копия — в кеш телефона; Мак
// спит (сервер отвечает «Мак не в сети», 502/504) или нет интернета — вид отдаётся из кеша, и оболочка открывается
// обычной, из своего последнего состояния (shell.js, копия «state»): заметки пишутся как всегда и ждут на телефоне.
// Данных здесь нет: /api/, вход и страницы не кешируются — только вид, в котором нет ни строки хранилища. Последние
// данные страниц хранит сама страница у своего адреса (page.js), не этот кеш.
const CACHE = 'lifeos-shell-v11';   // v8 (1.12): two machines by turns, the hub chip; v7 (23.11): обновление иконок LifeOS; v6: очистка кэша по кнопке; v5: пуш о новом входе
const SHELL = ['/', '/app/shell.css', '/app/tokens.css', '/app/shell.js', '/app/theme.js', '/app/manifest.webmanifest',
  '/app/icons/icon.svg', '/app/icons/apple-touch-icon.png', '/app/icons/icon-192.png', '/app/icons/icon-512.png',
  '/app/icons/icon-maskable-512.png'];
const OURS = new Set(SHELL);
const DOWN = new Set([502, 503, 504]);
const SLOW = 4000;

// Keep startup independent of slow icons and storage quotas.
async function preload() {
  const cache = await caches.open(CACHE);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  const pending = SHELL.slice();
  async function next() {
    while (pending.length && !controller.signal.aborted) {
      const url = pending.shift();
      try {
        const response = await fetch(url, { credentials: 'same-origin', redirect: 'manual', signal: controller.signal });
        if (response.ok) await cache.put(url, response);
      } catch { /* Optional offline asset. */ }
    }
  }
  try { await Promise.all([next(), next(), next()]); }
  finally { clearTimeout(timer); }
}
self.addEventListener('install', e => e.waitUntil(
  preload().catch(() => {}).then(() => self.skipWaiting())));

self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('lifeos-shell-') && k !== CACHE).map(k => caches.delete(k)))).catch(() => {}).then(() => self.clients.claim())));

self.addEventListener('message', e => {
  if (e.data && e.data.type === 'workspace-clear-cache') e.waitUntil(caches.delete(CACHE));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  const key = e.request.mode === 'navigate' && url.pathname === '/' ? '/' : url.pathname;
  if (!OURS.has(key)) return;                      // /api/, /login, /sw.js — всегда в сеть, мимо кеша
  // Сеть молчит дольше SLOW (туннель после сна ещё не порвался, слабая связь) — вид из кеша сразу, а ответ сети
  // всё равно дождётся и обновит кеш к следующему открытию.
  e.respondWith((async () => {
    let cache, hit;
    try {
      cache = await caches.open(CACHE);
      hit = await cache.match(key);
      // A slow connection must not mix a fresh HTML file with an older script.
      if (hit && url.searchParams.has('v') && hit.url !== url.href && self.navigator.onLine !== false) hit = null;
    } catch { return fetch(e.request); }
    const net = (async () => {
      try {
        const r = await fetch(e.request);
        if (r.ok && !r.redirected) {
          e.waitUntil(cache.put(key, r.clone()).catch(() => {}));
          return r;
        }
        if (DOWN.has(r.status)) return hit || r;     // Мак не в сети — вид из кеша
        return r;                                     // вход, отказ — как ответил сервер
      } catch (err) {
        if (hit) return hit;                          // нет интернета
        throw err;
      }
    })();
    if (!hit) return net;
    e.waitUntil(net.catch(() => {}));
    return Promise.race([net, new Promise(ok => setTimeout(() => ok(hit), SLOW))]);
  })());
});

// Пуш о новом входе (webpush.py). Пуш приходит пустым — текст сервис-воркер берёт у оболочки со своей cookie; без
// входа или без связи — общее «новый вход». Тап — оболочка с вкладкой этого входа (`/?login=<id>`).
self.addEventListener('push', e => e.waitUntil((async () => {
  let m = { title: 'Новый вход в пульт', body: 'Откройте пульт, чтобы проверить', url: '/', tag: 'login' };
  try {
    const r = await fetch('/api/push/last', { credentials: 'same-origin', cache: 'no-store' });
    if (r.ok) m = { ...m, ...(await r.json()) };
  } catch { /* Мак не ответил — общее уведомление */ }
  await self.registration.showNotification(m.title, { body: m.body, tag: m.tag, data: { url: m.url },
    icon: '/app/icons/icon-192.png', badge: '/app/icons/icon-192.png', requireInteraction: true });
})()));

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || '/', self.location.origin);
  if (url.origin !== self.location.origin) return;
  e.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const win = all.find(c => new URL(c.url).origin === url.origin);
    if (win) { win.postMessage({ type: 'workspace-open-login', url: url.pathname + url.search }); return win.focus(); }
    return self.clients.openWindow(url.href);
  })());
});
