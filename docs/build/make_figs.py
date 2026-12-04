"""產生說明書用的流程與說明圖（SVG），輸出到 docs/img/。執行：python build/make_figs.py（在 docs/ 下）"""
from pathlib import Path
from html import escape

OUT = Path(__file__).resolve().parent.parent / "img"
INK, MUT, LINE, SOFT = "#1d2330", "#5b6475", "#c9d0dc", "#f5f7fa"
BLUE, ORG, YEL, GRN = "#1747c8", "#e0481b", "#e0a100", "#1f8a4c"
FONT = "'Noto Sans TC','Noto Sans CJK TC','PingFang TC','Microsoft JhengHei',sans-serif"


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h, self.title, self.el = w, h, title, []

    def add(self, s):
        self.el.append(s)

    def text(self, x, y, s, size=15, fill=INK, weight=400, anchor="middle"):
        lines = s.split("\n")
        y0 = y - (len(lines) - 1) * size * 0.65
        for i, ln in enumerate(lines):
            self.add(f'<text x="{x}" y="{y0 + i * size * 1.3:.1f}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
                     f'text-anchor="{anchor}" dominant-baseline="middle">{escape(ln)}</text>')

    def box(self, x, y, w, h, s="", fill="#fff", stroke=INK, color=INK, size=15, weight=600, r=10, dash=False, sw=2):
        d = ' stroke-dasharray="6 5"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
        if s:
            self.text(x + w / 2, y + h / 2, s, size, color, weight)

    def arrow(self, pts, color=INK, label="", lsize=13, dash=False, lpos=0.5, loff=(0, -12), sw=2):
        p = " ".join(f"{x},{y}" for x, y in pts)
        d = ' stroke-dasharray="6 5"' if dash else ""
        mid = color.replace("#", "")
        self.add(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{sw}"{d} marker-end="url(#a{mid})"/>')
        if label:
            # 標籤放在最長的一段中間
            segs = list(zip(pts, pts[1:]))
            (x1, y1), (x2, y2) = max(segs, key=lambda s: abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))
            self.text(x1 + (x2 - x1) * lpos + loff[0], y1 + (y2 - y1) * lpos + loff[1], label, lsize, color, 500)

    def badge(self, x, y, n, fill=YEL):
        self.add(f'<circle cx="{x}" cy="{y}" r="15" fill="{fill}"/>')
        self.text(x, y + 1, str(n), 15, INK, 700)

    def save(self, name):
        marks = "".join(
            f'<marker id="a{c.replace("#", "")}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for c in (INK, MUT, BLUE, ORG, GRN, YEL))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" '
               f'font-family="{FONT}" role="img" aria-label="{escape(self.title)}"><title>{escape(self.title)}</title>'
               f'<defs>{marks}</defs><rect width="100%" height="100%" fill="#fff"/>' + "".join(self.el) + "</svg>")
        (OUT / name).write_text(svg, encoding="utf-8")


def architecture():
    s = Svg(1000, 550, "系統架構")
    s.box(20, 20, 300, 480, fill=SOFT, stroke=LINE, r=14)
    s.text(170, 48, "工地現場", 17, MUT, 700)
    s.box(660, 20, 320, 480, fill=SOFT, stroke=LINE, r=14)
    s.text(820, 48, "雲端主機或公司機房", 17, MUT, 700)
    src = [("監視器（RTSP）", 95), ("門禁系統", 165), ("風速計（RS-485）", 235), ("地磅 / 材料表", 305)]
    for t, y in src:
        s.box(40, y, 150, 50, t, size=14)
    s.box(220, 150, 85, 190, "邊緣\nAI\n主機", fill="#fff4cc", stroke=YEL, size=16, weight=700)
    for _, y in src:
        s.arrow([(190, y + 25), (220, max(165, min(325, y + 25)))], MUT, sw=1.5)
    s.text(170, 400, "偵測人員、安全帽、機具\n人員頭部先模糊再上傳", 13, MUT)
    s.box(690, 75, 260, 50, "Caddy（HTTPS 憑證）", size=14)
    s.box(690, 150, 260, 70, "儀表板伺服器\nAPI · 風險規則 · 進度 · 推播", fill="#e8eefc", stroke=BLUE, color=BLUE, size=14)
    s.box(690, 245, 260, 50, "PostgreSQL 資料庫", size=14)
    s.box(690, 320, 260, 60, "MediaMTX\n即時影片轉 WebRTC", fill="#e8eefc", stroke=BLUE, color=BLUE, size=14)
    s.arrow([(820, 125), (820, 150)], sw=1.5)
    s.arrow([(820, 220), (820, 245)], sw=1.5)
    s.arrow([(305, 200), (690, 185)], BLUE, "判識結果、畫面（HTTPS 443）", 14, loff=(0, -20))
    s.arrow([(305, 300), (690, 345)], ORG, "即時影片（RTSP 8554，有人觀看才推送）", 14, dash=True, loff=(-20, 34))
    s.box(690, 420, 260, 60, "電腦 · 手機 App · 工務所電視牆", fill=INK, stroke=INK, color="#fff", size=14)
    s.arrow([(950, 175), (968, 175), (968, 450), (950, 450)], BLUE)
    s.arrow([(950, 350), (958, 350), (958, 430), (950, 430)], ORG)
    s.text(500, 528, "工地端只需「連出」網路，不需固定 IP、不必開放任何連入埠", 14, ORG, 700)
    s.save("fig-architecture.svg")


def install_flow():
    steps = [("安裝前準備", "網域、主機、網路、\n鏡頭清單", "第 3 章"), ("伺服器安裝", "Docker、.env、\n啟動 HTTPS", "第 4 章"),
             ("邊緣主機安裝", "顯示卡驅動、\nContainer Toolkit", "第 5 章"), ("監視器設定", "H.264、NTP、\n新增鏡頭", "第 6 章"),
             ("AI 模型", "收集、標註、\n訓練、上傳", "第 7 章"), ("門禁 / IoT", "閘道程式、\nmetrics.json", "第 8 章"),
             ("推播通知", "手機、LINE、\nWebhook", "第 9 章"), ("即時影片", "防火牆、\n子碼流", "第 10 章"),
             ("進度工項", "權重、數量、\n來源", "第 11 章"), ("驗收上線", "檢查表\n逐項測試", "第 15 章")]
    s = Svg(1000, 400, "安裝流程")
    for i, (t, d, ch) in enumerate(steps):
        row, col = divmod(i, 5)
        x = 20 + col * 196 if row == 0 else 20 + (4 - col) * 196
        y = 30 + row * 200
        last = i == len(steps) - 1
        s.box(x, y, 168, 140, fill="#fff4cc" if last else "#fff", stroke=YEL if last else INK)
        s.badge(x + 26, y + 26, i + 1)
        s.text(x + 96, y + 27, t, 16, INK, 700)
        s.text(x + 84, y + 78, d, 13, MUT)
        s.text(x + 84, y + 120, ch, 12, BLUE, 700)
        if i < len(steps) - 1:
            if i == 4:
                s.arrow([(x + 84, y + 140), (x + 84, y + 200)])
            elif row == 0:
                s.arrow([(x + 168, y + 70), (x + 196, y + 70)])
            else:
                s.arrow([(x, y + 70), (x - 28, y + 70)])
    s.save("fig-install-flow.svg")


def risk_flow():
    s = Svg(1000, 300, "風險判識與處置流程")
    items = [("監視器畫面", "每 2 秒一張", "#fff", INK), ("AI 物件偵測", "人員、安全帽、\n機具、吊物", "#e8eefc", BLUE),
             ("風險規則", "吊物下方、禁區、\n作業半徑…", "#e8eefc", BLUE), ("開立風險", "10 分鐘內\n同類合併", "#fde7df", ORG),
             ("推播通知", "手機、LINE、\nWebhook", "#fde7df", ORG), ("現場處置", "填寫說明\n標記已處置", "#e3f4ea", GRN)]
    for i, (t, d, f, c) in enumerate(items):
        x = 15 + i * 165
        s.box(x, 60, 140, 130, fill=f, stroke=c)
        s.text(x + 70, 92, t, 16, c, 700)
        s.text(x + 70, 145, d, 13, INK)
        if i < len(items) - 1:
            s.arrow([(x + 140, 125), (x + 165, 125)], c)
    s.arrow([(915, 190), (915, 250), (85, 250), (85, 190)], MUT, "持續監看：同一風險再次發生時累計次數；結案後可重新開啟", 13, dash=True, loff=(0, 18))
    s.text(500, 28, "從畫面到結案：全程自動留下紀錄，可在施工日誌彙整", 15, MUT, 600)
    s.save("fig-risk-flow.svg")


def live_flow():
    s = Svg(1000, 470, "即時影片運作流程")
    cols = [("瀏覽器", 110), ("儀表板伺服器", 360), ("邊緣 AI 主機", 620), ("MediaMTX", 870)]
    for t, x in cols:
        s.box(x - 85, 15, 170, 44, t, fill=INK, stroke=INK, color="#fff", size=15)
        s.add(f'<line x1="{x}" y1="59" x2="{x}" y2="455" stroke="{LINE}" stroke-width="2" stroke-dasharray="5 5"/>')
    msgs = [(110, 360, 95, "① 按「即時影片」：登記觀看（每 30 秒續約）", BLUE, False),
            (620, 360, 145, "② 每 2 秒詢問：有沒有人要看？", INK, True),
            (360, 620, 190, "③ 回覆：CAM-03 需要推流", INK, False),
            (620, 870, 240, "④ ffmpeg 推送 RTSP（金鑰驗證）", ORG, False),
            (110, 870, 300, "⑤ WebRTC（WHEP）連線，延遲約 0.5–1 秒", BLUE, False),
            (870, 110, 350, "⑥ 影像串流（UDP / TCP 8189）", GRN, False)]
    for x1, x2, y, t, c, back in msgs:
        if back:
            s.arrow([(x1, y), (x2 + 4, y)], c, t, 13)
        else:
            s.arrow([(x1, y), (x2 - 4 if x2 > x1 else x2 + 4, y)], c, t, 13)
    s.box(445, 395, 350, 52, "無人觀看 90 秒 → 邊緣主機自動停止推流\n平時不占用工地上傳頻寬", fill="#fde7df", stroke=ORG, color=ORG, size=13)
    s.save("fig-live-flow.svg")


def line_setup():
    steps = [("LINE Official\nAccount Manager", "建立官方帳號"), ("啟用\nMessaging API", "關自動回應\n開 Webhook"),
             ("LINE Developers\nConsole", "複製 Channel secret\n發行 access token"), ("填 Webhook URL", "按 Verify\n開啟 Use webhook"),
             ("儀表板\n系統設定", "貼上 token、secret\n勾選啟用"), ("邀請進\n工地群組", "勾選接收\n傳送測試通知")]
    s = Svg(1000, 250, "LINE 官方帳號設定流程")
    for i, (t, d) in enumerate(steps):
        x = 10 + i * 166
        s.box(x, 30, 146, 190, fill="#fff", stroke="#06c755")
        s.badge(x + 24, 52, i + 1, "#06c755")
        s.text(x + 73, 100, t, 14, INK, 700)
        s.text(x + 73, 170, d, 12, MUT)
        if i < len(steps) - 1:
            s.arrow([(x + 146, 125), (x + 166, 125)], INK)
    s.save("fig-line-setup.svg")


def phone(s, x, y, title, body, hl=None, n=None):
    s.box(x, y, 170, 320, fill=INK, stroke=INK, r=26)
    s.box(x + 10, y + 34, 150, 262, fill="#fff", stroke="#fff", r=6)
    s.add(f'<rect x="{x + 62}" y="{y + 14}" width="46" height="8" rx="4" fill="#4a5263"/>')
    s.text(x + 85, y + 54, title, 12, MUT, 600)
    for i, (t, kind) in enumerate(body):
        yy = y + 80 + i * 40
        if kind == "btn":
            s.box(x + 22, yy, 126, 30, t, fill=YEL if hl == i else "#fff", stroke=ORG if hl == i else INK, size=12, r=6, sw=3 if hl == i else 1.5)
        elif kind == "row":
            s.box(x + 22, yy, 126, 30, t, fill=SOFT, stroke=ORG if hl == i else LINE, size=12, weight=500, r=6, sw=3 if hl == i else 1.5)
        else:
            s.text(x + 85, yy + 15, t, 12, INK)
    if n:
        s.badge(x + 10, y + 10, n)


def push_steps():
    s = Svg(1000, 760, "手機開啟推播步驟")
    s.text(20, 22, "Android（Chrome）", 18, BLUE, 700, "start")
    phone(s, 20, 45, "Chrome 選單", [("新分頁", "row"), ("加入主畫面", "row"), ("設定", "row")], 1, 1)
    phone(s, 270, 45, "主畫面", [("📱", "t"), ("工地儀表板", "btn"), ("（點圖示開啟）", "t")], 1, 2)
    phone(s, 520, 45, "我的通知", [("☑ 高風險  ☑ 中風險", "t"), ("開啟這台裝置的通知", "btn"), ("傳送測試通知", "row")], 1, 3)
    phone(s, 770, 45, "系統詢問", [("允許顯示通知？", "t"), ("允許", "btn"), ("封鎖", "row")], 1, 4)
    s.text(20, 397, "iPhone / iPad（Safari，iOS 16.4 以上）", 18, BLUE, 700, "start")
    phone(s, 20, 420, "Safari 分享選單", [("拷貝", "row"), ("加入主畫面", "row"), ("加入書籤", "row")], 1, 1)
    phone(s, 270, 420, "主畫面", [("📱", "t"), ("工地儀表板", "btn"), ("一定要從這裡開", "t")], 1, 2)
    phone(s, 520, 420, "我的通知", [("☑ 高風險  ☑ 中風險", "t"), ("開啟這台裝置的通知", "btn"), ("傳送測試通知", "row")], 1, 3)
    phone(s, 770, 420, "系統詢問", [("允許傳送通知？", "t"), ("允許", "btn"), ("不允許", "row")], 1, 4)
    for y in (205, 580):
        for x in (190, 440, 690):
            s.arrow([(x + 2, y), (x + 76, y)], ORG, sw=3)
    s.save("fig-push-steps.svg")


def model_flow():
    steps = [("收集畫面", "每 30 秒一張\n2–4 週"), ("挑選", "2,000–5,000 張\n含日夜、雨天"), ("標註", "CVAT / Label Studio\n匯出 YOLO 格式"),
             ("訓練", "yolo11s.pt\nimgsz=960"), ("驗收", "mAP@0.5\n人員 ≥ 0.90"), ("上傳", "系統設定 ›\nAI 模型"), ("自動部署", "邊緣主機 30 秒內\n下載並載入")]
    s = Svg(1000, 250, "AI 模型訓練與部署流程")
    for i, (t, d) in enumerate(steps):
        x = 8 + i * 142
        last = i >= 5
        s.box(x, 40, 124, 150, fill="#e8eefc" if last else "#fff", stroke=BLUE if last else INK)
        s.badge(x + 22, 62, i + 1)
        s.text(x + 62, 100, t, 15, BLUE if last else INK, 700)
        s.text(x + 62, 150, d, 12, MUT)
        if i < len(steps) - 1:
            s.arrow([(x + 124, 115), (x + 142, 115)])
    s.arrow([(565, 190), (565, 225), (210, 225), (210, 190)], ORG, "未達標：補充誤報、漏報情境的畫面再訓練", 13, dash=True, loff=(0, 14))
    s.text(500, 18, "藍色步驟在儀表板完成；其餘在有 NVIDIA 顯示卡的電腦上進行", 13, MUT)
    s.save("fig-model-flow.svg")


def camera_mount():
    s = Svg(1000, 420, "監視器安裝高度與角度")
    s.add(f'<rect x="0" y="360" width="1000" height="60" fill="{SOFT}"/>')
    s.add(f'<line x1="0" y1="360" x2="1000" y2="360" stroke="{INK}" stroke-width="2"/>')
    s.add(f'<rect x="96" y="80" width="12" height="280" fill="{MUT}"/>')
    s.add(f'<rect x="100" y="66" width="60" height="28" rx="6" fill="{INK}" transform="rotate(35 100 80)"/>')
    s.add(f'<polygon points="140,105 980,360 360,360" fill="{BLUE}" fill-opacity=".10" stroke="{BLUE}" stroke-dasharray="6 5"/>')
    s.add(f'<line x1="40" y1="80" x2="40" y2="360" stroke="{ORG}" stroke-width="2" marker-start="url(#ae0481b)" marker-end="url(#ae0481b)"/>')
    s.text(50, 220, "3–6 m", 15, ORG, 700, "start")
    s.add(f'<path d="M 230 105 A 90 90 0 0 1 222 140" fill="none" stroke="{ORG}" stroke-width="2"/>')
    s.text(275, 120, "俯角 30–45°", 15, ORG, 700, "start")
    for px in (470, 640, 830):
        sc = 1 - (px - 470) / 900
        h = 70 * sc
        s.add(f'<circle cx="{px}" cy="{360 - h - 8 * sc}" r="{8 * sc}" fill="{YEL}"/>')
        s.add(f'<rect x="{px - 7 * sc}" y="{360 - h}" width="{14 * sc}" height="{h}" rx="3" fill="#f07c20"/>')
    s.box(440, 30, 520, 92, fill="#fff", stroke=INK)
    s.text(700, 58, "畫面中人員高度 ≥ 60 像素、頭部 ≥ 20 像素", 16, ORG, 700)
    s.text(700, 92, "才能可靠判斷安全帽；太遠的區域改用 800 萬畫素或長焦鏡頭", 13, INK)
    s.text(470, 390, "近", 13, MUT)
    s.text(830, 390, "遠：人員變小，辨識率下降", 13, MUT)
    s.save("fig-camera-mount.svg")


def network():
    s = Svg(1000, 330, "工地網路配置")
    s.box(15, 20, 560, 290, fill=SOFT, stroke=LINE, r=14)
    s.text(40, 45, "工務所", 15, MUT, 700, "start")
    for i in range(4):
        s.box(35, 70 + i * 55, 120, 40, f"監視器 {i + 1}", size=13)
        s.arrow([(155, 90 + i * 55), (205, 175)], MUT, sw=1.5)
    s.text(95, 295, "…最多 16 / 32 路", 12, MUT)
    s.box(205, 140, 120, 70, "PoE 交換器\n（監視器 VLAN）", size=13, fill="#e8eefc", stroke=BLUE, color=BLUE)
    s.box(365, 140, 110, 70, "邊緣 AI 主機\n雙網卡", size=13, fill="#fff4cc", stroke=YEL)
    s.arrow([(325, 175), (365, 175)])
    s.box(365, 245, 110, 45, "UPS 不斷電", size=13, dash=True)
    s.box(505, 140, 110, 70, "路由器 /\n5G 分享器", size=13)
    s.arrow([(475, 175), (505, 175)])
    s.box(735, 100, 245, 150, fill="#fff", stroke=BLUE)
    s.text(857, 128, "雲端伺服器", 15, BLUE, 700)
    s.text(857, 175, "443 網頁 / API（所有人）\n8189 即時影片（所有人）\n8554 推流（僅工地 IP / VPN）", 13, INK)
    s.arrow([(615, 175), (735, 175)], BLUE, "上傳 ≥ 40 Mbps", 13)
    s.arrow([(615, 200), (735, 220)], ORG, "VPN（建議）", 12, dash=True, loff=(0, 14))
    s.text(290, 245, "監視器網段與辦公網路分開\n並修改所有預設密碼", 12, ORG, 600)
    s.save("fig-network.svg")


def wbs_calc():
    s = Svg(1000, 360, "工項進度概估計算方式")
    rows = [("地上結構體混凝土", 22, 0.736, "混凝土澆置累計"), ("鋼筋組立", 10, 0.667, "AI 作業人時"),
            ("機電管線", 10, 0.36, "人工回報"), ("外牆及門窗", 10, 0.05, "人工回報")]
    s.text(20, 25, "工項", 14, MUT, 700, "start")
    s.text(230, 25, "權重", 14, MUT, 700)
    s.text(480, 25, "完成率", 14, MUT, 700)
    s.text(740, 25, "權重 × 完成率", 14, MUT, 700)
    s.text(905, 25, "完成量來源", 14, MUT, 700)
    for i, (n, w, p, src) in enumerate(rows):
        y = 50 + i * 55
        s.text(20, y + 18, n, 14, INK, 600, "start")
        s.text(230, y + 18, str(w), 15, BLUE, 700)
        s.add(f'<rect x="300" y="{y + 6}" width="360" height="24" rx="4" fill="{SOFT}" stroke="{LINE}"/>')
        s.add(f'<rect x="300" y="{y + 6}" width="{360 * p:.0f}" height="24" rx="4" fill="{INK}"/>')
        s.text(300 + 360 * p - 28 if p > .2 else 300 + 360 * p + 30, y + 18, f"{p * 100:.1f}%", 12, "#fff" if p > .2 else INK, 700)
        s.text(740, y + 18, f"{w * p:.2f}", 15, INK, 600)
        s.text(905, y + 18, src, 12, MUT)
    s.text(500, 268, "⋯ 其他工項同樣計算 ⋯", 13, MUT)
    s.box(120, 290, 760, 56, "實際進度 ＝ Σ（權重 × 完成率）÷ Σ 權重　　完成率 ＝ 完成量 ÷ 計畫量（上限 100%）", fill="#fde7df", stroke=ORG, color=ORG, size=16)
    s.save("fig-wbs-calc.svg")


def es_chart():
    s = Svg(1100, 390, "Earned Schedule 完工預測")
    x0, y0, W, H = 80, 330, 820, 280
    s.add(f'<line x1="{x0}" y1="{y0}" x2="{x0 + W}" y2="{y0}" stroke="{INK}"/><line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0 - H}" stroke="{INK}"/>')
    pts = lambda f, n, sx: " ".join(f"{x0 + t * sx:.0f},{y0 - f(t) * H:.0f}" for t in [i / n for i in range(n + 1)])
    import math
    plan = lambda t: (1 - math.cos(math.pi * t)) / 2
    s.add(f'<polyline points="{pts(plan, 40, W * 0.8)}" fill="none" stroke="{MUT}" stroke-width="2" stroke-dasharray="7 5"/>')
    AT, ES = 0.55, 0.42
    act = lambda t: plan(t * ES / AT)
    s.add(f'<polyline points="{pts(act, 30, W * 0.8 * AT) if False else " ".join(f"{x0 + t * W * .8:.0f},{y0 - act(t) * H:.0f}" for t in [AT * i / 30 for i in range(31)])}" fill="none" stroke="{INK}" stroke-width="3"/>')
    fc = " ".join(f"{x0 + t * W * .8:.0f},{y0 - act(t) * H:.0f}" for t in [AT + (AT / ES - AT) * i / 30 for i in range(31)])
    s.add(f'<polyline points="{fc}" fill="none" stroke="{YEL}" stroke-width="3"/>')
    yv = y0 - act(AT) * H
    xa, xe = x0 + AT * W * .8, x0 + ES * W * .8
    s.add(f'<line x1="{xe}" y1="{yv}" x2="{xa}" y2="{yv}" stroke="{ORG}" stroke-width="3"/>')
    s.add(f'<line x1="{xe}" y1="{yv}" x2="{xe}" y2="{y0}" stroke="{ORG}" stroke-dasharray="4 4"/><line x1="{xa}" y1="{yv}" x2="{xa}" y2="{y0}" stroke="{INK}" stroke-dasharray="4 4"/>')
    s.add(f'<circle cx="{xa}" cy="{yv}" r="6" fill="{INK}"/>')
    s.text(xe, y0 + 18, "ES", 14, ORG, 700)
    s.text(xa, y0 + 18, "今天（已過時間）", 13, INK, 700)
    s.text(xa + 10, yv - 6, "實際進度", 13, INK, 700, "start")
    s.text((xe + xa) / 2, yv + 16, "落後", 12, ORG, 700)
    s.text(x0 + W * .8, y0 + 18, "計畫完工", 13, MUT, 600)
    s.text(x0 + AT / ES * W * .8, y0 + 38, "預測完工", 13, "#9a6e00", 700)
    s.box(110, 30, 370, 92, fill="#fff", stroke=INK)
    s.text(295, 55, "SPI(t) ＝ ES ÷ 已過時間", 15, BLUE, 700)
    s.text(295, 85, "預測工期 ＝ 計畫工期 ÷ SPI(t)", 15, BLUE, 700)
    s.text(295, 110, "灰虛線：計畫　黑線：實際　黃線：預測", 12, MUT)
    s.save("fig-es.svg")


def iot_flow():
    s = Svg(1000, 260, "門禁與 IoT 數據流程")
    srcs = [("門禁系統", "在場人數、工種"), ("RS-485 風速計", "風速"), ("材料表 / ERP", "庫存、日用量"), ("地磅 / 送貨單", "混凝土方量")]
    for i, (t, d) in enumerate(srcs):
        y = 15 + i * 60
        s.box(15, y, 190, 48, fill="#fff", stroke=INK)
        s.text(110, y + 16, t, 14, INK, 700)
        s.text(110, y + 35, d, 12, MUT)
        s.arrow([(205, y + 24), (265, 130)], MUT, sw=1.5)
    s.box(265, 85, 170, 90, "閘道程式\ngateway_example.py\n每 30 秒", fill="#fff4cc", stroke=YEL, size=13)
    s.arrow([(435, 130), (480, 130)])
    s.box(480, 100, 140, 60, "metrics.json", fill=SOFT, stroke=INK, size=14)
    s.arrow([(620, 130), (665, 130)])
    s.box(665, 95, 130, 70, "邊緣 AI 主機\n每 15 秒", fill="#fff4cc", stroke=YEL, size=13)
    s.arrow([(795, 130), (845, 130)], BLUE, "HTTPS", 12)
    s.box(845, 85, 140, 90, "儀表板\n人數、風速告警\n進度概估", fill="#e8eefc", stroke=BLUE, color=BLUE, size=13)
    s.arrow([(330, 175), (330, 225), (845, 225), (900, 175)], MUT, "或由任何系統直接 POST /api/ingest/metrics（X-Edge-Key 驗證）", 13, dash=True, loff=(0, 14))
    s.save("fig-iot-flow.svg")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for f in (architecture, install_flow, risk_flow, live_flow, line_setup, push_steps, model_flow, camera_mount, network, wbs_calc, es_chart, iot_flow):
        f()
    print("done")
