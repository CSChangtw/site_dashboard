# 工地即時資訊儀表板 v1.2

連結工地監視器，由 AI 判識人員、機具、材料與危險行為，即時顯示在電腦、手機與工務所大螢幕上；依規則開立風險、推播到手機與 LINE、追蹤處置，並以工項概估進度、預測完工日。

**安裝與操作請看 [`docs/安裝操作說明書.md`](docs/安裝操作說明書.md)**；網頁版 [`docs/安裝操作說明書.html`](docs/安裝操作說明書.html)（PWA，可加入主畫面離線閱讀）（含硬體規格建議、監視器設定、AI 模型訓練、門禁 / IoT 串接、LINE 與手機推播、即時影片、進度工項、維護與驗收）。

```
 監視器 (RTSP) ──► 邊緣 AI 主機 (edge/) ──HTTPS──► 伺服器 (backend/) ◄──► PostgreSQL
 門禁 / IoT ────►   偵測、人臉模糊      ──RTSP───► MediaMTX ──WebRTC──► 瀏覽器（即時影片）
                                                  WebSocket ──► 儀表板 (frontend/)：電腦／手機 App／電視牆
                                                  Web Push、LINE、Webhook ──► 手機通知
```

| 資料夾 | 內容 |
|---|---|
| `backend/` | FastAPI 伺服器：帳號權限、系統設定、資料上傳、風險規則、進度概估與預測、推播、施工日誌 |
| `edge/` | 工地 AI 主機程式：讀 RTSP、YOLO 推論、上傳結果、按需推送即時影片；`gateway_example.py` 為門禁 / IoT 閘道範例；含示範模式 |
| `frontend/` | 儀表板網頁（PWA），手機、平板、桌機、大螢幕自動換版 |
| `deploy/` | Caddy（HTTPS）、MediaMTX 設定 |
| `docs/` | 安裝操作說明書（Markdown、Word） |
| `prototype/` | 最初的設計原型 |

## 功能

- **監視器畫面**：1–16 路（上限可調），主畫面＋縮圖或宮格電視牆；AI 標註人員（有無安全帽）、機具、材料、吊物、禁區
- **即時影片（v1.1）**：按「即時影片」以 WebRTC 播放，延遲約 1 秒；有人觀看才推流，無人觀看 90 秒自動停止，並可限制同時觀看路數以保護工地頻寬
- **推播通知（v1.1）**：手機 / 電腦背景推播（Web Push，關閉網頁也收得到，每人自選等級）、LINE 官方帳號（加入群組自動登記）、通用 Webhook；同類風險 10 分鐘內不重複推播
- **進度概估（v1.1）**：依工項權重計算實際進度；完成量來源可選人工回報、混凝土澆置累計、AI 作業人時 × 生產力；自動產生計畫 S 曲線，以 Earned Schedule 預測完工日
- **PWA（v1.2）**：儀表板、說明書、示範版都可加入手機主畫面；儀表板離線時顯示最後一次的資料、新版本會詢問後更新、主畫面捷徑直達施工日誌與通知。伺服器 `/manual/` 提供說明書與示範版
- **示範版**：[`docs/demo/index.html`](docs/demo/index.html) 單一檔案，以錄製的真實系統資料循環播放，不需伺服器，可雙擊開啟或放上 GitHub Pages；入口頁 [`docs/index.html`](docs/index.html)
- **工地天氣（v1.2）**：串接 Open-Meteo，設定工地座標後顯示即時觀測（氣溫、濕度、風、陣風、雨量）與未來 12 小時預報；未來 3 小時陣風達塔吊停機值或時雨量達警戒值自動開風險、解除後自動結案；施工日誌自動帶入天氣。免費版限非商業使用，商業使用可在設定頁填入付費金鑰
- **系統設定介面（v1.1）**：管理員在網頁上設定工地資料、AI 模型（上傳後邊緣主機自動更新）、判識參數、類別對應、推播通道、即時影片、進度工項、帳號，不必改設定檔
- **即時數據**：在場人數、安全帽配戴率、機具稼動、混凝土澆置、材料可用天數、工種人數、天氣
- **風險規則與處置**：未戴安全帽、吊物下方有人、機具作業半徑、禁區、火焰煙霧、強風、監視器離線；每筆附處置措施與負責人，填寫處置後結案
- **施工日誌**：自動彙整當日數據，可複製送出
- **個資保護**：人員頭部在邊緣主機先模糊再上傳

## 快速試用（示範模式，不需要監視器）

需要 Python 3.11 以上。

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt -r edge/requirements.txt

# 終端機 1：伺服器
cd backend
EDGE_API_KEY=demo-key ADMIN_PASSWORD=admin1234 SEED_DEMO=1 uvicorn app.main:app --port 8000

# 終端機 2：示範用邊緣主機（產生模擬工地畫面與門禁 / IoT 數據）
cd edge
SERVER_URL=http://localhost:8000 EDGE_API_KEY=demo-key DEMO=1 python edge_agent.py
```

打開 <http://localhost:8000>，以 `admin` / `admin1234` 登入。即時影片與手機推播需要 HTTPS 與 MediaMTX，請用 Docker 正式部署測試。

## 正式部署（摘要）

```bash
cp .env.example .env                       # 填入密碼、金鑰、網域
docker compose --profile https up -d --build
```

伺服器防火牆開放 80、443、8189（UDP/TCP），8554 只開放給工地。邊緣主機：

```bash
cd edge && cp .env.example .env           # SERVER_URL、EDGE_API_KEY
docker compose -f docker-compose.edge.yml up -d --build
```

其餘設定（鏡頭、AI 模型、推播、即時影片、進度工項）都在網頁「系統設定」完成，步驟見說明書。

## API

| 方法 | 路徑 | 權限 | 說明 |
|---|---|---|---|
| POST | `/api/auth/login` | — | 登入，回傳 token |
| GET | `/api/dashboard` | 登入 | 儀表板全部數據 |
| GET / PUT | `/api/site` | 登入 / 管理員 | 工地設定 |
| GET / POST | `/api/cameras` | 登入 / 管理員 | 鏡頭清單（唯讀者看不到串流位址）、新增 |
| PUT / DELETE | `/api/cameras/{id}` | 管理員 | 修改、移除鏡頭 |
| GET | `/api/cameras/{id}/snapshot` | 登入 | 最新畫面 JPEG |
| GET | `/api/risks?status=open\|resolved\|all` | 登入 | 風險清單 |
| PATCH | `/api/risks/{id}` | 工地主管 | 結案或重新開啟 |
| GET | `/api/events` | 登入 | 事件紀錄 |
| GET / PUT | `/api/progress` | 登入 / 工地主管 | 進度與預測 |
| GET | `/api/reports/daily?day=YYYY-MM-DD` | 登入 | 施工日誌草稿 |
| GET / POST / PATCH | `/api/users` | 管理員 | 帳號管理 |
| GET | `/api/edge/cameras` | 邊緣金鑰 | 邊緣主機取得鏡頭設定 |
| POST | `/api/ingest/detections` | 邊緣金鑰 | 上傳判識結果與畫面（multipart：`meta` JSON、`image` JPEG） |
| POST | `/api/ingest/metrics` | 邊緣金鑰 | 上傳門禁 / IoT 數據 |
| GET / PUT | `/api/settings`、`/api/settings/{section}` | 管理員 | 系統設定（general、ai、notify、live） |
| POST | `/api/settings/ai/model` | 管理員 | 上傳 AI 模型 |
| GET / PUT / PATCH | `/api/wbs`、`/api/wbs/{id}` | 登入 / 管理員 / 工地主管 | 進度工項、回報完成量 |
| PATCH | `/api/progress/{YYYY-MM}` | 工地主管 | 補登某月實際進度 |
| POST | `/api/cameras/{id}/live` | 登入 | 要求即時影片（每 30 秒續約） |
| GET / POST | `/api/push/key`、`/api/push/subscribe`、`/api/push/unsubscribe`、`/api/push/test` | 登入 | 手機推播 |
| POST | `/api/notify/test` | 管理員 | 測試所有推播通道 |
| POST | `/api/weather/refresh` | 管理員 | 立即更新 Open-Meteo 天氣 |
| GET | `/api/geocode?q=` | 管理員 | 地名查詢工地座標 |
| POST | `/api/line/webhook` | LINE 簽章 | 自動登記 LINE 群組 |
| GET | `/api/edge/config`、`/api/edge/model`、`/api/edge/live` | 邊緣金鑰 | 邊緣主機取得 AI 設定、模型、推流清單 |
| POST | `/api/mediamtx/auth` | MediaMTX 內部 | 即時影片推流與觀看驗證 |
| WS | `/ws?token=` | 登入 | 即時更新通知 |

完整欄位說明：伺服器啟動後開 `/docs`。

## 測試

```bash
cd backend && pytest -q
```

## 建議下一階段

- **禁區畫面編輯器**：目前禁區用 API 設定
- **BIM 進度比對**：串接 BIM 模型與無人機點雲自動計算完成率
- **多工地**：目前一套系統對應一個工地
- **AI 自然語言日報與問答**：施工日誌可加上大型語言模型潤稿
