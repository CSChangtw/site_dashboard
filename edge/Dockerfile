FROM python:3.12-slim
# ffmpeg：即時影片推流
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /edge
ENV PYTHONUNBUFFERED=1
ARG WITH_AI=0
COPY requirements.txt requirements-ai.txt ./
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$WITH_AI" = "1" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi
COPY edge_agent.py demo.py ./
CMD ["python", "edge_agent.py"]
