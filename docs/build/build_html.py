"""由 安裝操作說明書.md 產生單一檔案的 HTML 說明書（圖片以 base64 內嵌、專有名詞自動標色）。

在 docs/ 執行：python build/build_html.py
需要 pandoc 3.x。
"""
import base64
import mimetypes
import re
import subprocess
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
BUILD = DOCS / "build"
SRC, OUT = DOCS / "安裝操作說明書.md", DOCS / "安裝操作說明書.html"

# 專有名詞（寶藍色粗體）。英文詞前後不可接英數字，避免誤判。
TERMS = [
    "LINE Official Account Manager", "LINE Developers Console", "LINE 官方帳號", "Messaging API",
    "Channel access token", "Channel secret", "Webhook URL", "Webhook", "Web Push",
    "NVIDIA Container Toolkit", "Ultralytics YOLO", "Ultralytics", "YOLO", "TensorRT", "AGPL-3.0", "mAP@0.5",
    "CVAT", "Label Studio", "Jetson Orin Nano", "Jetson Orin", "JetPack", "Ubuntu Server", "Docker",
    "PostgreSQL", "MediaMTX", "Caddy", "Let's Encrypt", "WebRTC", "WHEP", "RTSP", "ONVIF",
    "H.264", "H.265", "PoE", "VLAN", "WDR", "NTP", "VPN", "WireGuard", "Tailscale", "HTTPS",
    "Modbus RTU", "RS-485", "UPS", "NVR", "CBR", "PWA", "systemd", "crontab", "ffprobe", "ffmpeg",
    "Earned Schedule", "SPI(t)", "S 曲線", "Open-Meteo",
    "邊緣 AI 主機", "主碼流", "子碼流", "智慧編碼", "信心門檻", "推論間隔", "類別對應", "作業半徑",
    "作業人時", "起算量", "每人時完成量", "進度時間差", "權重", "禁區", "閘道程式",
]
SKIP = {"code", "pre", "a", "h1", "h2", "h3", "h4", "title", "nav", "header", "style", "script",
        "strong", "b", "span", "th", "figcaption", "button"}
VOID = {"img", "br", "hr", "meta", "link", "input", "col", "source"}


def term_re():
    parts = []
    for t in sorted(TERMS, key=len, reverse=True):
        e = re.escape(t)
        if re.match(r"[A-Za-z0-9]", t):
            e = r"(?<![A-Za-z0-9_./-])" + e
        if re.search(r"[A-Za-z0-9)]$", t):
            e = e + r"(?![A-Za-z0-9_-])"
        parts.append(e)
    return re.compile("|".join(parts))


def highlight(html: str) -> str:
    rx, out, stack = term_re(), [], []
    for tok in re.split(r"(<[^>]*>)", html):
        if tok.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", tok)
            if m and not tok.startswith("<!"):
                close, name = m.group(1) == "/", m.group(2).lower()
                if close:
                    if name in stack:
                        while stack and stack.pop() != name:
                            pass
                elif name not in VOID and not tok.endswith("/>"):
                    stack.append(name)
            out.append(tok)
        elif tok and not (set(stack) & SKIP) and "main" in stack:
            out.append(rx.sub(lambda m: f'<b class="term">{m.group(0)}</b>', tok))
        else:
            out.append(tok)
    return "".join(out)


def embed_images(html: str) -> str:
    def rep(m):
        p = DOCS / m.group(2)
        mime = mimetypes.guess_type(p.name)[0] or ("image/svg+xml" if p.suffix == ".svg" else "application/octet-stream")
        return f'{m.group(1)}data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"'
    return re.sub(r'(<img[^>]*?\bsrc=")(img/[^"]+)"', rep, html)


def main():
    css = (BUILD / "manual.css").read_text(encoding="utf-8")
    html = subprocess.run(
        ["pandoc", str(SRC), "-s", "--toc", "--toc-depth=2", "--section-divs", "-f", "markdown+bracketed_spans+fenced_divs",
         f"--template={BUILD / 'template.html'}", "-V", f"css_inline={css}"],
        check=True, capture_output=True, text=True, cwd=DOCS).stdout
    # Markdown 裡的 [文字]{.warn} 轉成 <span class="warn">，改用 <b> 讓它在複製、閱讀器模式中也保持粗體
    html = re.sub(r'<span class="warn">(.*?)</span>', r'<b class="warn">\1</b>', html, flags=re.S)
    html = highlight(html)
    html = embed_images(html)
    OUT.write_text(html, encoding="utf-8")
    n_term = html.count('class="term"') - 1
    print(f"{OUT.name}: {len(html) / 1024:.0f} KB, 圖片 {html.count('data:image')} 張, 專有名詞 {n_term} 處")


if __name__ == "__main__":
    main()
