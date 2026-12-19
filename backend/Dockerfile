# 建置位置為專案根目錄：docker build -f backend/Dockerfile .
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data FRONTEND_DIR=/srv/frontend MANUAL_DIR=/srv/manual
COPY backend/requirements.txt .
# tzdata：讓 TZ 環境變數生效（slim 映像預設沒有時區資料，時間會是 UTC）
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY frontend ./frontend
# 說明書（PWA，可離線閱讀）與示範版，網址 /manual/
COPY docs/index.html docs/安裝操作說明書.html docs/營造業工地即時系統規劃設計技術報告.html docs/manual.webmanifest docs/manual-sw.js ./manual/
COPY docs/icons ./manual/icons
COPY docs/demo ./manual/demo
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
