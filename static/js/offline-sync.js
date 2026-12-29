/**
 * KrishiSense Offline-First & Low-Network Resilience Layer
 * - IndexedDB caching for non-sensitive predictions & market datasets
 * - Request deduplication & AbortController cancellation
 * - Exponential backoff retry for unstable connections
 * - Background sync queue when connectivity returns
 */
(function (global) {
  'use strict';

  const DB_NAME = 'krishisense_offline_v1';
  const DB_VERSION = 1;
  const CACHE_STORE = 'api_cache';
  const QUEUE_STORE = 'sync_queue';
  const DEFAULT_TTL_MS = 24 * 60 * 60 * 1000; // 24h offline fallback

  let dbPromise = null;
  let isFlushing = false;
  const inFlightControllers = new Map();
  const memoryCache = new Map();

  function openDB() {
    if (dbPromise) return dbPromise;
    if (!('indexedDB' in global)) return Promise.resolve(null);
    dbPromise = new Promise((resolve) => {
      try {
        const req = indexedDB.open(DB_NAME, DB_VERSION);
        req.onupgradeneeded = (ev) => {
          const db = ev.target.result;
          if (!db.objectStoreNames.contains(CACHE_STORE)) {
            db.createObjectStore(CACHE_STORE, { keyPath: 'key' });
          }
          if (!db.objectStoreNames.contains(QUEUE_STORE)) {
            db.createObjectStore(QUEUE_STORE, { keyPath: 'id', autoIncrement: true });
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
    return dbPromise;
  }

  async function idbGet(key) {
    if (memoryCache.has(key)) {
      const mem = memoryCache.get(key);
      if (Date.now() - mem.ts < DEFAULT_TTL_MS) return mem.data;
    }
    const db = await openDB();
    if (!db) return null;
    return new Promise((resolve) => {
      try {
        const tx = db.transaction(CACHE_STORE, 'readonly');
        const req = tx.objectStore(CACHE_STORE).get(key);
        req.onsuccess = () => {
          const rec = req.result;
          if (rec && Date.now() - rec.ts < (rec.ttl || DEFAULT_TTL_MS)) {
            memoryCache.set(key, { ts: rec.ts, data: rec.data });
            resolve(rec.data);
          } else {
            resolve(null);
          }
        };
        req.onerror = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
  }

  async function idbSet(key, data, ttlMs) {
    const entry = { key, data, ts: Date.now(), ttl: ttlMs || DEFAULT_TTL_MS };
    memoryCache.set(key, { ts: entry.ts, data });
    const db = await openDB();
    if (!db) return;
    try {
      const tx = db.transaction(CACHE_STORE, 'readwrite');
      tx.objectStore(CACHE_STORE).put(entry);
    } catch (e) {
      // Ignore quota errors cleanly
    }
  }

  async function enqueueSync(url, options) {
    const db = await openDB();
    if (!db) return;
    const method = (options && options.method) || 'POST';
    const body = options && options.body ? options.body : null;
    const dedupeSig = `${method}:${url}:${typeof body === 'string' ? body : JSON.stringify(body || '')}`;
    try {
      const existing = await new Promise((resolve) => {
        const tx = db.transaction(QUEUE_STORE, 'readonly');
        const req = tx.objectStore(QUEUE_STORE).getAll();
        req.onsuccess = () => resolve(req.result || []);
        req.onerror = () => resolve([]);
      });
      if (existing.some((item) => item.dedupeSig === dedupeSig)) {
        return; // Prevent duplicate queued operations
      }
      const tx = db.transaction(QUEUE_STORE, 'readwrite');
      tx.objectStore(QUEUE_STORE).add({
        url,
        method,
        body,
        dedupeSig,
        headers: (options && options.headers) || { 'Content-Type': 'application/json' },
        createdAt: Date.now(),
        retries: 0
      });
    } catch (e) {
      // Ignore
    }
  }

  async function flushSyncQueue() {
    if (!navigator.onLine || isFlushing) return;
    isFlushing = true;
    try {
      const db = await openDB();
      if (!db) return;
      const items = await new Promise((resolve) => {
        try {
          const tx = db.transaction(QUEUE_STORE, 'readonly');
          const req = tx.objectStore(QUEUE_STORE).getAll();
          req.onsuccess = () => resolve(req.result || []);
          req.onerror = () => resolve([]);
        } catch (e) {
          resolve([]);
        }
      });

      for (const item of items) {
        try {
          const res = await fetch(item.url, {
            method: item.method,
            headers: item.headers,
            body: item.body
          });
          if (res.ok || res.status < 500) {
            const delTx = db.transaction(QUEUE_STORE, 'readwrite');
            delTx.objectStore(QUEUE_STORE).delete(item.id);
          }
        } catch (e) {
          // Will retry next online event
          break;
        }
      }
    } finally {
      isFlushing = false;
    }
  }

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  /**
   * Fetch JSON with:
   * - AbortController deduplication via `dedupeKey`
   * - Exponential backoff retries on transient failures
   * - IndexedDB offline fallback when `cacheKey` is provided
   */
  async function fetchJSON(url, opts) {
    const options = opts || {};
    const dedupeKey = options.dedupeKey || null;
    const cacheKey = options.cacheKey || (options.method && options.method !== 'GET' ? null : url);
    const retries = typeof options.retries === 'number' ? options.retries : 2;
    const timeoutMs = options.timeoutMs || 15000;

    if (dedupeKey && inFlightControllers.has(dedupeKey)) {
      inFlightControllers.get(dedupeKey).abort();
      inFlightControllers.delete(dedupeKey);
    }

    const outerController = new AbortController();
    if (dedupeKey) {
      inFlightControllers.set(dedupeKey, outerController);
    }

    let lastErr = null;
    try {
      for (let attempt = 0; attempt <= retries; attempt++) {
        if (outerController.signal.aborted) {
          const abortErr = new Error('Aborted');
          abortErr.name = 'AbortError';
          throw abortErr;
        }
        const attemptController = new AbortController();
        const onOuterAbort = () => attemptController.abort();
        outerController.signal.addEventListener('abort', onOuterAbort, { once: true });
        const timer = setTimeout(() => attemptController.abort(), timeoutMs);
        const fetchOpts = Object.assign({}, options.fetchOptions || {}, {
          method: options.method || 'GET',
          signal: attemptController.signal
        });
        try {
          const res = await fetch(url, fetchOpts);
          clearTimeout(timer);
          outerController.signal.removeEventListener('abort', onOuterAbort);
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            const err = new Error(errData.error || `HTTP ${res.status}`);
            err.status = res.status;
            if (res.status >= 400 && res.status < 500) throw err;
            throw err;
          }
          const data = await res.json();
          if (cacheKey) {
            idbSet(cacheKey, data, options.ttlMs);
          }
          return data;
        } catch (err) {
          clearTimeout(timer);
          outerController.signal.removeEventListener('abort', onOuterAbort);
          if (outerController.signal.aborted) {
            throw err; // Cancelled by newer request
          }
          lastErr = err;
          if (err && err.status && err.status >= 400 && err.status < 500) {
            throw err;
          }
          if (attempt < retries) {
            await sleep(350 * Math.pow(2, attempt));
          }
        }
      }
    } finally {
      if (dedupeKey && inFlightControllers.get(dedupeKey) === outerController) {
        inFlightControllers.delete(dedupeKey);
      }
    }

    if (cacheKey) {
      const cached = await idbGet(cacheKey);
      if (cached) {
        return Object.assign({}, cached, { _offlineCached: true });
      }
    }
    throw lastErr || new Error('Network unavailable');
  }

  function debounce(fn, waitMs) {
    let timer = null;
    return function () {
      const ctx = this;
      const args = arguments;
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(ctx, args), waitMs);
    };
  }

  function showConnectivityBadge(online) {
    let el = document.getElementById('krishiNetBadge');
    if (online && !el) return;
    if (!el) {
      el = document.createElement('div');
      el.id = 'krishiNetBadge';
      el.style.cssText = 'position:fixed;bottom:14px;left:14px;z-index:9999;padding:8px 14px;border-radius:999px;font-size:12px;font-weight:600;box-shadow:0 6px 18px rgba(0,0,0,0.18);transition:opacity 0.3s;font-family:Inter,sans-serif;';
      document.body.appendChild(el);
    }
    if (online) {
      el.style.background = '#15803d';
      el.style.color = '#fff';
      el.textContent = 'Back online · Synced';
      setTimeout(() => {
        if (el && el.parentNode) el.parentNode.removeChild(el);
      }, 2500);
    } else {
      el.style.background = '#b45309';
      el.style.color = '#fff';
      el.textContent = 'Offline mode · Using cached data';
    }
  }

  global.addEventListener('online', () => {
    showConnectivityBadge(true);
    flushSyncQueue();
  });
  global.addEventListener('offline', () => {
    showConnectivityBadge(false);
  });

  global.KrishiOffline = {
    get: idbGet,
    set: idbSet,
    enqueueSync,
    flushSyncQueue
  };
  global.KrishiNet = {
    fetchJSON,
    debounce
  };
})(window);
