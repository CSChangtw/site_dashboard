"""分享網址時的預覽（Open Graph / Twitter Card）meta 標籤。LINE、Facebook、Messenger、Slack 等都讀這些標籤。
預覽圖必須是完整網址；網站搬家時改 BASE 即可。"""
from html import escape
from urllib.parse import quote

BASE = "https://cschangtw.github.io/site_dashboard/"


def meta(path: str, title: str, desc: str, image: str = "docs/icons/og-site.jpg") -> str:
    url, img = BASE + quote(path), BASE + quote(image)
    t, d = escape(title), escape(desc)
    return "\n".join([
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="工地即時資訊儀表板">',
        '<meta property="og:locale" content="zh_TW">',
        f'<meta property="og:title" content="{t}">',
        f'<meta property="og:description" content="{d}">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:image" content="{img}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{t}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:image" content="{img}">',
    ])


if __name__ == "__main__":
    # 更新不經過建置程式的靜態頁（首頁、根目錄轉址頁）：取代 <!-- og --> … <!-- /og --> 之間的內容
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    pages = {
        root / "index.html": ("", "工地即時資訊儀表板", "監視器 AI 判識、人員機具材料、進度預測、風險處置與工地天氣。示範版、安裝操作說明書、技術報告與原始碼。"),
        root / "docs/index.html": ("docs/", "工地即時資訊儀表板", "監視器 AI 判識、人員機具材料、進度預測、風險處置與工地天氣。示範版、安裝操作說明書、技術報告與原始碼。"),
    }
    for p, (path, t, d) in pages.items():
        s = p.read_text(encoding="utf-8")
        block = "<!-- og -->\n" + meta(path, t, d) + "\n<!-- /og -->"
        s = re.sub(r"<!-- og -->.*?<!-- /og -->", lambda m: block, s, flags=re.S) if "<!-- og -->" in s else s.replace("</title>", "</title>\n" + block, 1)
        p.write_text(s, encoding="utf-8")
        print(p.relative_to(root))
