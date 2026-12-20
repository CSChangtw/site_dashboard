"""由圖標原圖產生 PWA、首頁與網頁圖示。在 repo 根目錄執行：python docs/build/make_icons.py [原圖路徑]

原圖為圓形徽章，背景是畫進圖裡的灰白棋盤格（不是真正的透明），因此以金色外框的範圍做橢圓遮罩去背。
輸出：
  frontend/、docs/icons/  icon-192.png、icon-512.png（透明背景）、icon-maskable-512.png（深藍底、留安全區）、
                         icon-180.png（iPhone 主畫面，深藍底）、favicon-32.png
  docs/icons/logo-320.png  首頁橫幅用
  favicon.ico            repo 根目錄、docs/、frontend/
  docs/build/icon-master.png  去背後的 1024 px 母檔（之後可直接由它重產）
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
MASTER = ROOT / "docs/build/icon-master.png"
NAVY = (20, 40, 75, 255)


def cut(src: Path) -> Image.Image:
    im = Image.open(src).convert("RGB")
    a = np.asarray(im).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    gold = (r > 140) & (r - b > 60) & (g > 90)
    ys, xs = np.nonzero(gold)
    x0, x1, y0, y1 = xs.min() + 3, xs.max() - 3, ys.min() + 3, ys.max() - 3
    # 4 倍超取樣畫遮罩，邊緣平滑
    S = 4
    m = Image.new("L", (im.width * S, im.height * S), 0)
    ImageDraw.Draw(m).ellipse((x0 * S, y0 * S, x1 * S, y1 * S), fill=255)
    m = m.resize(im.size, Image.LANCZOS)
    out = im.convert("RGBA")
    out.putalpha(m)
    out = out.crop((x0 - 2, y0 - 2, x1 + 3, y1 + 3))
    side = max(out.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(out, ((side - out.width) // 2, (side - out.height) // 2))
    return sq.resize((1024, 1024), Image.LANCZOS)


def on_bg(master: Image.Image, size: int, scale: float, bg=NAVY) -> Image.Image:
    c = Image.new("RGBA", (size, size), bg)
    s = round(size * scale)
    c.alpha_composite(master.resize((s, s), Image.LANCZOS), ((size - s) // 2, (size - s) // 2))
    return c.convert("RGB")


def plain(master: Image.Image, size: int, scale: float = 0.98) -> Image.Image:
    c = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    s = round(size * scale)
    small = master.resize((s, s), Image.LANCZOS)
    if size <= 48:
        small = small.filter(ImageFilter.UnsharpMask(1, 80, 2))
    c.alpha_composite(small, ((size - s) // 2, (size - s) // 2))
    return c


def main():
    if len(sys.argv) > 1:
        MASTER.parent.mkdir(parents=True, exist_ok=True)
        cut(Path(sys.argv[1])).save(MASTER, optimize=True)
    master = Image.open(MASTER).convert("RGBA")
    files = {
        "icon-512.png": plain(master, 512),
        "icon-192.png": plain(master, 192),
        "icon-maskable-512.png": on_bg(master, 512, 0.80),  # Android 自適應圖示會裁成圓或方，安全區為中央 80%
        "icon-180.png": on_bg(master, 180, 0.90),  # iPhone 不支援透明，透明處會變黑
        "favicon-32.png": plain(master, 32, 1.0),
    }
    for d in (ROOT / "frontend", ROOT / "docs/icons"):
        for n, img in files.items():
            img.save(d / n, optimize=True)
    plain(master, 320, 1.0).save(ROOT / "docs/icons/logo-320.png", optimize=True)
    # favicon.ico（16/32/48）：通訊軟體、聊天機器人顯示連結前的小圖示時，常直接抓網站的 /favicon.ico
    ico = plain(master, 256, 1.0)
    for d in (ROOT, ROOT / "docs", ROOT / "frontend"):
        ico.save(d / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print("ok")


if __name__ == "__main__":
    main()
