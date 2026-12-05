// Служебный сценарий приложения «Домовой». Он нужен для установки на телефон и для экрана «Нет связи».
// Данные не кэшируются намеренно (спека 6): своей базы и копии заявок у приложения нет, всё — с сервера.
const CACHE = 'domovoy-shell-1';
const SHELL = ['offline.html', 'icons/icon-192.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || url.pathname.includes('/api/')) return; // запросы к серверу не трогаем
  if (req.mode === 'navigate') {
    // страница всегда берётся с сервера; нет сети — показываем экран «Нет связи»
    event.respondWith(fetch(req).catch(() => caches.match('offline.html')));
    return;
  }
  if (SHELL.some((p) => url.pathname.endsWith(p))) {
    event.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
  }
});
