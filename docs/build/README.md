# 說明書產生方式

在 `docs/` 執行（需要 pandoc 3.x、Python 3）：

| 檔案 | 指令 |
|---|---|
| 流程與說明圖（`img/fig-*.svg`） | `python build/make_figs.py` |
| HTML（單一檔案、圖片 base64 內嵌、專有名詞自動標色） | `python build/build_html.py` |
| 圖示（首頁、PWA；由 `build/icon-master.png` 產生） | `python docs/build/make_icons.py`（在 repo 根目錄） |
| 分享預覽圖（`icons/og-*.jpg`）與首頁 og 標籤 | `node build/make_og.js`、`python build/og.py` |
| 技術報告用圖（`img/fig-r-*.svg`） | `python build/make_report_figs.py` |
| 技術報告 HTML（`營造業工地即時系統規劃設計技術報告.html`） | `python build/build_report.py` |
| Word | 先把 `img/fig-*.svg` 轉成 PNG，再 `pandoc 安裝操作說明書.md -o 安裝操作說明書.docx --toc --toc-depth=2 -M toc-title=目錄 --lua-filter=build/docx.lua` |

撰寫 Markdown 時：

- 重點與注意事項（橙紅色粗體）：`[文字]{.warn}`
- 注意事項方塊：`::: warn` … `:::`
- 專有名詞（寶藍色粗體）由 `build_html.py` 的 `TERMS` 清單自動標示，新增名詞請加到清單中
- 模擬畫面（`img/scr-*.jpg`）由示範模式（`SEED_DEMO=1`、`DEMO=1`）截圖

## PWA：說明書、示範版、入口頁

| 檔案 | 說明 |
|---|---|
| `index.html` | 入口頁（GitHub Pages 或伺服器 `/manual/` 的首頁），連到說明書與示範版 |
| `manual.webmanifest`、`manual-sw.js`、`icons/` | 說明書 PWA：加入主畫面、離線閱讀（`build/template.html` 已加入 manifest 與註冊程式） |
| `demo/` | 示範版 PWA，由 `python build/build_demo.py` 產生，請勿手動修改 |

示範版更新流程（前端程式有改動時重新產生即可；要更新錄製的資料才需要第 1、2 步）：

1. 啟動示範伺服器與示範邊緣主機（見專案 README「快速試用」，伺服器加 `TZ=Asia/Taipei`），等候約 30 秒
2. `python build/capture_demo.py /tmp/demo.json 16`（錄 16 格、約 1 分鐘，存成 `build/demo_fixture.json`）
3. `python build/build_demo.py /tmp/demo.json`；只改前端程式時直接 `python build/build_demo.py`

示範版的 `index.html` 內嵌前端 `app.js`、`settings.js`、`app.css` 與模擬層 `build/demo_mock.js`（取代 `fetch` 與 `WebSocket`，循環播放錄製資料）。
