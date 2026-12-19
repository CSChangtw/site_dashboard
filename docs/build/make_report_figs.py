"""技術報告專用圖（SVG），輸出到 docs/img/fig-r-*.svg。在 docs/ 執行：python build/make_report_figs.py"""
from make_figs import BLUE, GRN, INK, LINE, MUT, ORG, SOFT, YEL, Svg


def latency():
    """從現場事件到手機響鈴的時間預算。"""
    s = Svg(1000, 330, "事件到通知的時間預算")
    s.text(500, 30, "從現場發生危險到工地主管手機響鈴：目標 5 秒內", 18, INK, 700)
    steps = [("攝影機\n取像", "0.1–0.5 s", "RTSP 子碼流"), ("邊緣主機\nAI 推論", "0.05–0.2 s", "GPU / Jetson"),
             ("快照與結果\n上傳", "0.2–1 s", "JPEG + JSON"), ("規則判斷\n開立風險", "< 0.05 s", "伺服器"),
             ("推播\n送達手機", "1–3 s", "Web Push / LINE")]
    x, w, gap = 30, 168, 26
    for i, (name, t, note) in enumerate(steps):
        bx = x + i * (w + gap)
        s.box(bx, 70, w, 92, name, fill="#fff" if i != 4 else "#fff3ee", stroke=BLUE if i < 4 else ORG, size=16)
        s.text(bx + w / 2, 186, t, 17, BLUE if i < 4 else ORG, 700)
        s.text(bx + w / 2, 212, note, 13, MUT)
        if i < 4:
            s.arrow([(bx + w + 2, 116), (bx + w + gap - 2, 116)])
    # 推論間隔
    s.box(30, 244, 940, 64, fill=SOFT, stroke=LINE, r=10)
    s.text(500, 262, "另加：等待下一次推論（推論間隔預設 2 秒，平均等 1 秒）", 15, INK, 600)
    s.text(500, 290, "合計約 2–6 秒；推播送達時間取決於手機廠牌的省電策略，是最大的變動來源", 14, MUT)
    s.save("fig-r-latency.svg")


def bandwidth():
    """16 路攝影機的工地上傳頻寬：全部影像上雲 vs 邊緣推論。"""
    s = Svg(1000, 380, "上傳頻寬比較")
    s.text(500, 30, "16 路攝影機的工地上傳頻寬（估算）", 18, INK, 700)
    x0, y0, scale = 300, 70, 9.2  # 每 Mbps 的像素
    rows = [("全部影像上傳雲端推論", "16 路 × 4 Mbps（1080p H.264）", 64, ORG),
            ("邊緣推論，只傳快照與結果", "16 路 × 每 2 秒一張約 100 KB", 6.4, GRN),
            ("邊緣推論＋2 路即時影片", "上式＋2 × 1.5 Mbps（有人觀看才推流）", 9.4, BLUE)]
    for i, (name, note, v, c) in enumerate(rows):
        y = y0 + i * 92
        s.text(x0 - 16, y + 16, name, 16, INK, 700, "end")
        s.text(x0 - 16, y + 42, note, 13, MUT, 400, "end")
        s.add(f'<rect x="{x0}" y="{y}" width="{v * scale:.0f}" height="56" rx="6" fill="{c}"/>')
        s.text(x0 + v * scale + 12, y + 29, f"{v:g} Mbps", 18, c, 700, "start")
    s.add(f'<line x1="{x0}" y1="{y0 - 8}" x2="{x0}" y2="{y0 + 3 * 92 - 30}" stroke="{LINE}" stroke-width="2"/>')
    s.text(500, 356, "一般工地光纖或 4G/5G 上傳約 20–100 Mbps，全部影像上雲在多數工地不可行", 14, MUT)
    s.save("fig-r-bandwidth.svg")


def roadmap():
    """導入時程（以一個工地試辦為例，單位：週）。"""
    s = Svg(1000, 360, "導入時程")
    s.text(500, 28, "單一工地試辦導入時程（週）", 18, INK, 700)
    x0, y0, wk, rh = 230, 60, 46, 40
    for k in range(16):
        s.text(x0 + k * wk + wk / 2, y0, str(k + 1), 13, MUT)
        if k % 2 == 0:
            s.add(f'<rect x="{x0 + k * wk}" y="{y0 + 14}" width="{wk}" height="{rh * 6 + 8}" fill="{SOFT}"/>')
    tasks = [("需求訪談與現勘", 0, 2, BLUE), ("網路、電力與攝影機安裝", 1, 4, BLUE), ("伺服器與邊緣主機建置", 2, 4, BLUE),
             ("本工地畫面標註與模型訓練", 3, 9, YEL), ("試行：規則與門檻調整", 7, 13, GRN), ("驗收與教育訓練", 13, 16, ORG)]
    for i, (name, a, b, c) in enumerate(tasks):
        y = y0 + 20 + i * rh
        s.text(x0 - 14, y + rh / 2 - 2, name, 14, INK, 600, "end")
        s.add(f'<rect x="{x0 + a * wk + 3}" y="{y + 6}" width="{(b - a) * wk - 6}" height="{rh - 16}" rx="5" fill="{c}"/>')
    s.text(x0 + 8 * wk, y0 + 20 + 6 * rh + 22, "模型訓練與試行重疊：先用通用模型上線，邊用邊標註本工地畫面再更新模型", 14, MUT)
    s.save("fig-r-roadmap.svg")


if __name__ == "__main__":
    latency()
    bandwidth()
    roadmap()
    print("ok")
