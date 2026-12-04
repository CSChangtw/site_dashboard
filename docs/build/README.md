由 Markdown 重新產生 HTML 說明書（在 docs/ 執行）：

    pandoc 安裝操作說明書.md -s --toc --toc-depth=2 --template=build/template.html \
      -V css_inline="$(cat build/manual.css)" -o 安裝操作說明書.html
