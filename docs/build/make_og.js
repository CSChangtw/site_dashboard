// 產生分享網址時的預覽圖（Open Graph，1200×630）。在 docs/ 執行：node build/make_og.js
const { chromium } = require('playwright');
const path = require('path');
const ICON = 'data:image/png;base64,' + require('fs').readFileSync(path.resolve(__dirname, '../icons/logo-320.png')).toString('base64');
const cards = [
  ['icons/og-site.jpg', '工地即時資訊儀表板', '監視器 AI 判識＋即時數據儀表', ['人員機具材料', '進度預測', '風險處置', '推播通知']],
  ['icons/og-report.jpg', '營造業工地即時系統規劃設計', 'AI土建工程應用•技術報告', ['系統架構', 'AI 判識', '風險規則', '完工預測']],
];
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1200, height: 630 } });
  for (const [out, title, sub, chips] of cards) {
    await p.setContent(`<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      *{box-sizing:border-box;margin:0}
      body{width:1200px;height:630px;overflow:hidden;font-family:"Noto Sans TC","Noto Sans CJK TC","WenQuanYi Zen Hei",sans-serif;color:#fff;
        background:linear-gradient(120deg,#14284b 0%,#1b3a6b 55%,#166b5a 100%);display:flex;align-items:center;gap:56px;padding:0 70px;position:relative}
      body::after{content:"";position:absolute;left:0;right:0;bottom:0;height:22px;background:repeating-linear-gradient(-45deg,#ffc61a 0 22px,#111 22px 44px)}
      img{width:360px;height:360px;flex:none;filter:drop-shadow(0 14px 30px #0008)}
      h1{font-size:72px;white-space:nowrap;line-height:1.25;font-weight:900;letter-spacing:.02em}
      p{margin-top:18px;font-size:32px;color:#d7e1f2}
      ul{display:flex;flex-wrap:wrap;gap:12px;margin-top:30px;padding:0;list-style:none}
      li{font-size:24px;padding:6px 18px;border-radius:999px;background:#ffffff1f;border:1px solid #ffffff44}
    </style></head><body><img src="${ICON}"><div style="min-width:0;flex:1"><h1>${title}</h1><p>${sub}</p><ul>${chips.map(c => `<li>${c}</li>`).join('')}</ul></div></body></html>`);
    await p.waitForLoadState('networkidle');
    // 標題縮到一行放得下
    await p.evaluate(() => { const h = document.querySelector('h1'); let f = 72; while (h.scrollWidth > h.clientWidth && f > 36) h.style.fontSize = (f -= 2) + 'px'; });
    await p.screenshot({ path: path.resolve(__dirname, '..', out), type: 'jpeg', quality: 88 });
    console.log(out);
  }
  await b.close();
})();
