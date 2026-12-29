const CACHE_VERSION = 'krishisense-v6';
const STATIC_CACHE = `${CACHE_VERSION}-static`;
const DATA_CACHE = `${CACHE_VERSION}-data`;
const PAGE_CACHE = `${CACHE_VERSION}-pages`;

const STATIC_ASSETS = [
  '/manifest.json',
  '/offline.html',
  '/static/css/voice-assistant.css',
  '/static/css/style.css',
  '/static/css/disease.css',
  '/static/js/offline-sync.js',
  '/static/js/voice-assistant.js',
  '/static/js/lang-toggle.js',
  '/static/js/pwa-install.js',
  '/static/img/icon-192.png',
  '/static/img/icon-512.png',
  '/static/img/apple-touch-icon.png',
  '/static/img/krishi-bot-transparent.png',
  '/static/img/logo.png',
  '/static/favicon.ico'
];

const SENSITIVE_PREFIXES = [
  '/login',
  '/register',
  '/logout',
  '/admin',
  '/api/user',
  '/api/qr',
  '/api/assistant',
  '/api/auth',
  '/api/telemetry',
  '/api/alerts',
  '/api/client',
  '/api/admin',
  '/api/sync-live-prices'
];

const SWR_API_PREFIXES = [
  '/api/commodities',
  '/api/markets/',
  '/api/historical-price'
];

function isSensitivePath(pathname) {
  return SENSITIVE_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

function isSwrApiPath(pathname) {
  return SWR_API_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

function isCacheableResponse(res) {
  if (!res || res.status !== 200) return false;
  const cc = (res.headers.get('Cache-Control') || '').toLowerCase();
  if (cc.includes('no-store') || cc.includes('private')) return false;
  if (res.headers.has('Set-Cookie')) return false;
  return true;
}

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) =>
      Promise.allSettled(STATIC_ASSETS.map((url) => cache.add(url)))
    )
  );
});

self.addEventListener('activate', (event) => {
  const keep = new Set([STATIC_CACHE, DATA_CACHE, PAGE_CACHE]);
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.map((k) => (keep.has(k) ? null : caches.delete(k)))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;

  // Never intercept video / byte-range requests
  if (
    url.pathname.endsWith('.mp4') ||
    url.pathname.endsWith('.webm') ||
    url.pathname.includes('/videos/') ||
    req.headers.get('range')
  ) {
    return;
  }

  // Never cache sensitive auth, admin, or private user APIs
  if (isSensitivePath(url.pathname)) {
    return;
  }

  // 1. Static assets: Cache-First
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.json') {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((res) => {
          if (isCacheableResponse(res)) {
            const clone = res.clone();
            caches.open(STATIC_CACHE).then((cache) => cache.put(req, clone));
          }
          return res;
        });
      })
    );
    return;
  }

  // 2. Non-sensitive reference/historical APIs: Stale-While-Revalidate
  if (isSwrApiPath(url.pathname)) {
    event.respondWith(
      caches.open(DATA_CACHE).then((cache) =>
        cache.match(req).then((cached) => {
          const networkPromise = fetch(req)
            .then((res) => {
              if (isCacheableResponse(res)) {
                cache.put(req, res.clone());
              }
              return res;
            })
            .catch(() => cached);
          return cached || networkPromise;
        })
      )
    );
    return;
  }

  // 3. Other GET APIs (e.g., predictions): Network-First with cache fallback
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (isCacheableResponse(res)) {
            const clone = res.clone();
            caches.open(DATA_CACHE).then((cache) => cache.put(req, clone));
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // 4. HTML Navigation: Network-First, fallback to cached page or /offline.html
  if (req.mode === 'navigate' || (req.headers.get('accept') || '').includes('text/html')) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (isCacheableResponse(res)) {
            const clone = res.clone();
            caches.open(PAGE_CACHE).then((cache) => cache.put(req, clone));
          }
          return res;
        })
        .catch(() =>
          caches.match(req).then((cached) => cached || caches.match('/offline.html') || caches.match('/'))
        )
    );
  }
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});
