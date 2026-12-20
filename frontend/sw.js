// 背景服務（PWA）：
//  1. 快取頁面外殼：加入主畫面後秒開，網路不穩時也打得開
//  2. 離線檢視：儀表板資料採「網路優先」，連不上時顯示最後一次取得的資料（回應標頭 X-SD-Cached 註明時間）
//  3. 版本更新：新版下載完成後由頁面詢問使用者是否立即更新
//  4. 接收推播通知：關閉網頁、鎖定螢幕也收得到
const VERSION = 'v9';
const SHELL_CACHE = 'site-dash-shell-' + VERSION;
const DATA_CACHE = 'site-dash-data';  // 離線用的最後一份資料；登出時清除
const SHELL = ['./', 'index.html', 'app.css', 'app.js', 'settings.js', 'manifest.webmanifest',
  'icon-192.png', 'icon-512.png', 'icon-180.png', 'icon-maskable-512.png', 'favicon-32.png', 'favicon.ico'];
const OFFLINE_API = ['/api/me', '/api/dashboard'];  // 只有這兩個 GET 提供離線檢視

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL_CACHE).then(c => c.addAll(SHELL)));
  // 第一次安裝直接啟用；之後的更新等使用者按「立即更新」（避免操作到一半畫面被換掉）
  if (!self.registration.active) self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL_CACHE && k !== DATA_CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('message', e => {
  if (e.data?.type === 'SKIP_WAITING') self.skipWaiting();
  if (e.data?.type === 'CLEAR_DATA') caches.delete(DATA_CACHE);
});

async function apiNetworkFirst(req) {
  const cache = await caches.open(DATA_CACHE);
  const key = new URL(req.url).pathname;  // 不含查詢字串；同一裝置同一時間只有一位登入者，登出時清除
  try {
    const r = await fetch(req);
    if (r.ok) {
      const h = new Headers(r.headers);
      h.set('X-SD-Cached', new Date().toISOString());
      const body = await r.clone().arrayBuffer();
      cache.put(key, new Response(body, { status: 200, headers: h }));
    }
    return r;
  } catch (err) {
    const hit = await cache.match(key);
    if (hit) return hit;
    throw err;
  }
}

self.addEventListener('fetch', e => {
  const req = e.request, u = new URL(req.url);
  if (req.method !== 'GET' || u.origin !== location.origin) return;
  if (OFFLINE_API.includes(u.pathname)) { e.respondWith(apiNetworkFirst(req)); return; }
  if (u.pathname.startsWith('/api/') || u.pathname.startsWith('/live/') || u.pathname === '/ws' || u.pathname.startsWith('/manual/')) return;
  e.respondWith(fetch(req).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL_CACHE).then(c => c.put(req, copy)); }  // 錯誤頁不快取
    return r;
  }).catch(async () => (await caches.match(req)) || (req.mode === 'navigate' ? caches.match('index.html') : Response.error())));
});

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || '工地通知', {
    body: d.body || '', icon: 'icon-192.png', badge: 'icon-192.png',
    tag: d.risk_id ? 'risk-' + d.risk_id : undefined, renotify: !!d.risk_id,
    requireInteraction: d.level === 'h', vibrate: d.level === 'h' ? [300, 100, 300, 100, 300] : [200],
    data: { url: d.url || './' },
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = e.notification.data && e.notification.data.url || './';
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(ws => {
    for (const w of ws) if ('focus' in w) return w.focus();
    return clients.openWindow(url);
  }));
});
