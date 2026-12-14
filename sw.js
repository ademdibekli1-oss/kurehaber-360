const CACHE_NAME = 'kurehaber-360-v2.5.0';

self.addEventListener('install', (event) => {
  // Yeni sürüm algılandığında kullanıcı "Yenile" diyene kadar veya mesaj gelene kadar hazır bekler
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
