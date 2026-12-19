// 說明書背景服務：第一次開啟後整本說明書（圖片已內嵌）存在手機，工地沒有網路也能閱讀。
// 有網路時先取最新版，沒有網路時用快取。示範版（demo/）有自己的背景服務，不在此處理。
const CACHE = 'site-dash-manual-v5';
const FILES = ['./', './index.html', './安裝操作說明書.html', './營造業工地即時系統規劃設計技術報告.html', './manual.webmanifest', './icons/icon-192.png', './icons/icon-512.png', './icons/icon-maskable-512.png', './icons/logo-320.png', './icons/icon-180.png', './icons/favicon-32.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES))); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('site-dash-manual-') && k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.includes('/demo/')) return;
  // cache: 'no-cache'：每次向伺服器確認是否有新版（GitHub Pages 允許瀏覽器快取 10 分鐘，否則改版後會看到舊頁）
  e.respondWith(fetch(e.request, { cache: 'no-cache' }).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
    return r;
  }).catch(async () => (await caches.match(e.request, { ignoreSearch: true })) ||
    (e.request.mode === 'navigate' ? caches.match('./安裝操作說明書.html') : Response.error())));
});
