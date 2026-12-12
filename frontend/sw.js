// 背景服務：快取頁面外殼（加入主畫面後快速開啟）＋接收推播通知（關閉網頁、鎖定螢幕也收得到）。
const CACHE = 'site-dash-v5';
const SHELL = ['./', 'index.html', 'app.css', 'app.js', 'settings.js', 'manifest.webmanifest', 'icon-192.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') || u.pathname.startsWith('/live/') || u.pathname === '/ws') return;
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); } // 錯誤頁不快取
    return r;
  }).catch(() => caches.match(e.request)));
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
