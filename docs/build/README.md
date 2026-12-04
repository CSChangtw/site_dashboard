# 說明書產生方式

在 `docs/` 執行（需要 pandoc 3.x、Python 3）：

| 檔案 | 指令 |
|---|---|
| 流程與說明圖（`img/fig-*.svg`） | `python build/make_figs.py` |
| HTML（單一檔案、圖片 base64 內嵌、專有名詞自動標色） | `python build/build_html.py` |
| Word | 先把 `img/fig-*.svg` 轉成 PNG，再 `pandoc 安裝操作說明書.md -o 安裝操作說明書.docx --toc --toc-depth=2 -M toc-title=目錄 --lua-filter=build/docx.lua` |

撰寫 Markdown 時：

- 重點與注意事項（橙紅色粗體）：`[文字]{.warn}`
- 注意事項方塊：`::: warn` … `:::`
- 專有名詞（寶藍色粗體）由 `build_html.py` 的 `TERMS` 清單自動標示，新增名詞請加到清單中
- 模擬畫面（`img/scr-*.jpg`）由示範模式（`SEED_DEMO=1`、`DEMO=1`）截圖
