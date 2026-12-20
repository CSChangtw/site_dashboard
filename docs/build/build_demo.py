"""產生示範版 PWA：docs/demo/

index.html 為單一檔案（CSS、程式、錄製資料、鏡頭畫面全部內嵌），直接雙擊也能開啟；
放上 HTTPS 網站（GitHub Pages 或正式伺服器的 /manual/demo/）時，搭配同資料夾的
manifest.webmanifest、sw.js 與圖示，即可「加入主畫面」並離線使用。

在 docs/ 執行：python build/build_demo.py [錄製資料.json]
錄製資料由示範伺服器產生（見 build/README.md），未指定時沿用 build/demo_fixture.json。
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
ROOT = DOCS.parent
FE = ROOT / "frontend"
OUT = DOCS / "demo"
BUILD = DOCS / "build"


def js_safe(s: str) -> str:
    return s.replace("</", "<\\/")  # 避免內嵌字串提早結束 <script>


def main():
    OUT.mkdir(exist_ok=True)
    saved = BUILD / "demo_fixture.json"
    fx_path = Path(sys.argv[1]) if len(sys.argv) > 1 else saved
    fx = json.loads(fx_path.read_text(encoding="utf-8"))
    if fx_path.resolve() != saved.resolve():
        saved.write_text(json.dumps(fx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    html = (FE / "index.html").read_text(encoding="utf-8")
    css = (FE / "app.css").read_text(encoding="utf-8") + """
/* 示範版標籤 */
.demoTag{position:fixed;right:10px;bottom:calc(10px + env(safe-area-inset-bottom));opacity:.92;z-index:70;background:#17181b;color:#ffc61a;font:700 13px/1.3 "Noto Sans TC",sans-serif;padding:6px 10px;border-radius:8px;box-shadow:0 2px 10px #0004;pointer-events:none;display:flex;flex-direction:column}
.demoTag small{color:#c8c8c8;font-weight:400;font-size:11px}
@media(max-width:600px){.demoTag small{display:none}}
"""
    mock = (BUILD / "demo_mock.js").read_text(encoding="utf-8")
    app = (FE / "app.js").read_text(encoding="utf-8")
    settings = (FE / "settings.js").read_text(encoding="utf-8")
    fixture_js = "window.SD_FIXTURE=" + json.dumps(fx, ensure_ascii=False, separators=(",", ":")) + ";"

    def rep(a, b):
        nonlocal html
        assert html.count(a) == 1, a
        html = html.replace(a, b)
    import og
    rep('<title>工地即時資訊儀表板</title>', '<title>工地即時資訊儀表板（示範版）</title>\n' + og.meta('docs/demo/index.html', '工地即時資訊儀表板（示範版）', '以模擬資料展示監視器 AI 判識、現場數量、S 曲線、風險處置與天氣，不需伺服器，可加入主畫面離線開啟。'))
    rep('<meta name="apple-mobile-web-app-title" content="工地儀表板">', '<meta name="apple-mobile-web-app-title" content="工地儀表板示範">')
    rep('<link rel="stylesheet" href="app.css">', "<style>\n" + css + "\n</style>")
    rep('<script src="app.js"></script>',
        "<script>\n" + js_safe(fixture_js) + "\n</script>\n<script>\n" + js_safe(mock) + "\n</script>\n<script>\n" + js_safe(app) + "\n</script>")
    rep('<script src="settings.js"></script>', "<script>\n" + js_safe(settings) + "\n</script>")
    (OUT / "index.html").write_text(html, encoding="utf-8")

    # PWA 檔案
    man = json.loads((FE / "manifest.webmanifest").read_text(encoding="utf-8"))
    man.update(id="site-dashboard-demo", name="工地即時資訊儀表板（示範版）", short_name="工地儀表板示範",
               description="以模擬資料展示工地即時資訊儀表板，可離線使用")
    (OUT / "manifest.webmanifest").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in ("icon-192.png", "icon-512.png", "icon-180.png", "icon-maskable-512.png", "favicon-32.png", "favicon.ico", "screenshot-wide.jpg", "screenshot-narrow.jpg"):
        if (FE / f).exists():
            shutil.copy2(FE / f, OUT / f)
    (OUT / "sw.js").write_text("""// 示範版背景服務：整個示範版（單一 HTML）快取後可離線開啟；有網路時先取最新版。
const CACHE = 'site-dash-demo-""" + hashlib.md5(html.encode() + b"".join((FE / f).read_bytes() for f in ("icon-192.png", "icon-512.png", "icon-180.png", "icon-maskable-512.png", "favicon-32.png"))).hexdigest()[:10] + """';
const FILES = ['./', 'index.html', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'icon-180.png', 'icon-maskable-512.png', 'favicon-32.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES))); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('site-dash-demo-') && k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('message', e => { if (e.data?.type === 'SKIP_WAITING') self.skipWaiting(); });
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(fetch(e.request, { cache: 'no-cache' }).then(r => {  // 每次確認新版，不用瀏覽器的 HTTP 快取
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
    return r;
  }).catch(async () => (await caches.match(e.request, { ignoreSearch: true })) || caches.match('index.html')));
});
""", encoding="utf-8")
    kb = (OUT / "index.html").stat().st_size / 1024
    print(f"demo/index.html: {kb:.0f} KB，{len(fx['frames'])} 格錄製資料（{fx.get('captured', '')}）")


if __name__ == "__main__":
    main()
