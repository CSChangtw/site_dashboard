"""由 營造業工地即時系統規劃設計技術報告.md 產生單一檔案 HTML（圖片 base64 內嵌、專業名詞自動標色）。

在 docs/ 執行：python build/build_report.py
"""
import re
import subprocess

import build_html as bh

SRC = bh.DOCS / "營造業工地即時系統規劃設計技術報告.md"
OUT = SRC.with_suffix(".html")
bh.TERMS += ["FastAPI", "pytest", "Jetson Orin NX", "Web Push", "Earned Schedule", "SPI", "EV", "PV", "BIM",
             "JSON", "JPEG", "ES", "PWA", "實獲值管理", "物件追蹤", "高斯模糊", "響應式", "斷點", "API 金鑰"]


def main():
    css = (bh.BUILD / "manual.css").read_text(encoding="utf-8") + (bh.BUILD / "report.css").read_text(encoding="utf-8")
    html = subprocess.run(
        ["pandoc", str(SRC), "-s", "--toc", "--toc-depth=2", "--section-divs", "-f", "markdown+bracketed_spans+fenced_divs",
         f"--template={bh.BUILD / 'report_template.html'}", "-V", f"css_inline={css}"],
        check=True, capture_output=True, text=True, cwd=bh.DOCS).stdout
    html = re.sub(r'<span class="warn">(.*?)</span>', r'<b class="warn">\1</b>', html, flags=re.S)
    html = bh.highlight(html)
    html = bh.embed_images(html)
    OUT.write_text(html, encoding="utf-8")
    print(f"{OUT.name}: {len(html) / 1024:.0f} KB, 圖片 {html.count('data:image')} 張, 專業名詞 {html.count('class=\"term\"') - 1} 處")


if __name__ == "__main__":
    main()
