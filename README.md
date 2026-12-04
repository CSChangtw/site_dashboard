# 工地即時資訊儀表板

連結工地監視器，由 AI 判識人員、機具、材料與危險行為，即時顯示在電腦、手機與工務所大螢幕上，並依規則開立風險、推播告警、追蹤處置。

```
 監視器 (RTSP) ──► 邊緣 AI 主機 (edge/) ──HTTPS──► 伺服器 (backend/) ◄──► 資料庫 (PostgreSQL)
 門禁 / IoT ────►   物件偵測、人臉模糊              API、風險規則、推播          │
                                                    WebSocket 即時推送 ──► 儀表板 (frontend/)
                                                                            電腦／手機 PWA／電視牆
```

| 資料夾 | 內容 |
|---|---|
| `backend/` | FastAPI 伺服器：登入與權限、鏡頭設定、資料上傳、風險規則引擎、進度預測、施工日誌、推播 |
| `edge/` | 工地現場的 AI 主機程式：讀 RTSP 串流、YOLO 推論、上傳畫面與判識結果；含示範模式 |
| `frontend/` | 儀表板網頁（可安裝成手機 App），手機、平板、桌機、大螢幕自動換版 |
| `prototype/` | 最初的設計原型（模擬資料） |
| `deploy/` | HTTPS 反向代理設定 |

## 功能

- **監視器畫面**：1–16 路（上限可調），可設定名稱、串流位址、是否啟用 AI；版面自動切換主畫面＋縮圖或宮格電視牆；畫面上標出人員（有無安全帽）、機具、材料、吊物、禁區
- **即時數據**：在場人數（門禁與影像）、安全帽配戴率、機具運轉與稼動率、混凝土澆置量、材料可用天數、各工種人數、天氣
- **進度**：計畫與實際 S 曲線，以「進度時間差（Earned Schedule）」計算 SPI(t) 並預測完工日
- **風險規則**：未戴安全帽、吊物下方有人、人員進入機具作業半徑、進入禁區、火焰煙霧、強風、監視器離線；同類風險 10 分鐘內合併計次，每筆附標準處置措施與負責人
- **處置流程**：工地主管填寫處置說明後結案，可重新開啟，全程留紀錄
- **告警推播**：網頁即時跳出、瀏覽器通知、LINE 官方帳號、通用 Webhook
- **施工日誌**：自動彙整當日天氣、出工、機具、澆置、風險與進度，可複製後送出
- **帳號權限**：管理員（系統與鏡頭設定）、工地主管（處置風險、更新進度）、唯讀（業主、監造）
- **個資保護**：人員頭部在邊緣主機先模糊再上傳；串流位址只有管理員看得到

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

打開 <http://localhost:8000>，以 `admin` / `admin1234` 登入。

用 Docker：`cp .env.example .env`，填好密碼後 `docker compose --profile demo up -d`。

## 正式部署

### 1. 伺服器（雲端主機或工務所伺服器）

```bash
cp .env.example .env        # 填入 SECRET_KEY、DB_PASSWORD、ADMIN_PASSWORD、EDGE_API_KEY、SITE_DOMAIN
docker compose --profile https up -d
```

- 手機「加入主畫面」與推播通知都需要 **HTTPS**。`--profile https` 會啟動 Caddy，網域指向主機後自動申請憑證。
- 第一次登入後到「帳號管理」建立工地主管與唯讀帳號，並修改管理員密碼。

### 2. 匯入進度計畫

每月月底的累計進度（%），`actual` 填到最近一次估驗；本月可填「截至今天」的值。

```bash
curl -X PUT https://網域/api/progress -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '[{"month":"2025-10","plan":1.2,"actual":1.0},{"month":"2025-11","plan":2.9,"actual":2.5}, ...]'
```

`<token>` 由 `POST /api/auth/login` 取得。工地基本資料（開工月份、工期、停機風速、無事故起算日、鏡頭上限）用 `PUT /api/site` 設定。

### 3. 邊緣 AI 主機（工地現場）

建議規格：NVIDIA GPU（如 RTX 4060 以上或 Jetson Orin），每 2 秒推論一次可處理 16 路 1080p。

```bash
cd edge
cp .env.example .env        # SERVER_URL、EDGE_API_KEY
mkdir models && cp 你的模型.pt models/ppe.pt
docker compose -f docker-compose.edge.yml up -d
```

鏡頭在儀表板的「鏡頭設定」新增，填入 RTSP 位址（例如 `rtsp://帳號:密碼@192.168.10.101:554/stream1`），邊緣主機 30 秒內自動套用。

#### AI 模型

程式使用 [Ultralytics YOLO](https://docs.ultralytics.com/) 格式的模型（`.pt`）。需要能辨識的類別：

| 系統類別 | 用途 | 常見的模型類別名稱 |
|---|---|---|
| `person` | 人數、規則判斷 | person, worker |
| `helmet` / `head` | 判斷是否戴安全帽 | helmet, hardhat / head, no-helmet, NO-Hardhat |
| `vest` | 反光背心 | vest, safety-vest |
| `excavator`、`truck`、`mixer`、`forklift` | 機具與作業半徑 | excavator, dump truck, concrete mixer truck |
| `crane_load` | 吊物下方有人 | load |
| `lift`、`rebar`、`formwork` | 工序判讀、材料 | — |
| `fire`、`smoke` | 火災 | fire, smoke |

類別名稱不同時用 `CLASS_MAP` 對應。開源的安全帽資料集可以先上線人數與安全帽判識；機具、吊物、材料建議用**本工地 2–4 週的畫面標註 2,000–5,000 張**微調，準確度會明顯提高。

#### 禁區

每支鏡頭可設定禁區（正規化座標 0–1），人員進入即開高風險：

```bash
curl -X PUT https://網域/api/cameras/1 -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"zones":[{"name":"5F 樓板開口","box":[0.82,0.45,0.16,0.40],"level":"h"}]}'
```

### 4. 門禁、IoT、機具、材料數據

由各系統的閘道程式寫成 JSON，邊緣主機設定 `METRICS_FILE` 後每 15 秒轉傳；或直接呼叫 `POST /api/ingest/metrics`（標頭 `X-Edge-Key`）：

```json
{
  "workers_gate": 88,
  "trades": {"鋼筋": 24, "模板": 21},
  "equipment": [{"name": "塔吊 1", "util": 88, "status": "running"}],
  "materials": [{"name": "鋼筋 #8", "stock": 9, "unit": "t", "daily_use": 3}],
  "concrete": {"done": 126, "plan": 180},
  "weather": {"wind": 9.2, "temp": 24, "desc": "多雲"},
  "events": [{"level": "info", "message": "混凝土車第 18 車進場"}]
}
```

`status` 可用 `running`、`idle`、`stopped`；風速達停機值會自動開風險。

### 5. LINE 推播

1. 在 [LINE Developers](https://developers.line.biz/) 建立 Messaging API 官方帳號，取得 Channel access token
2. 把官方帳號加入工地群組，取得群組 ID
3. `.env` 設定 `LINE_CHANNEL_TOKEN`、`LINE_TO`，重啟伺服器

> LINE Notify 已於 2025 年停止服務，因此改用 Messaging API。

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
| WS | `/ws?token=` | 登入 | 即時更新通知 |

完整欄位說明：伺服器啟動後開 `/docs`。

## 測試

```bash
cd backend && pytest -q
```

## 尚未包含、建議下一階段

- **即時串流**：目前儀表板每 2 秒更新一張 AI 標註畫面；若要看即時影片，加裝 [MediaMTX](https://github.com/bluenviron/mediamtx) 把 RTSP 轉成 WebRTC
- **BIM 進度比對**：目前進度由人工匯入；可串接 BIM 模型與無人機點雲自動計算完成率
- **手機背景推播**：目前瀏覽器開著時才會跳通知；背景推播需加 Web Push（VAPID）或包成原生 App
- **禁區畫面編輯器**：目前禁區用 API 設定
- **多工地**：目前一套系統對應一個工地
- **AI 自然語言日報與問答**：可在施工日誌加上大型語言模型潤稿
