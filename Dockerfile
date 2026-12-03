FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt

RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend

ENV PYTHONUNBUFFERED=1
ENV MEDIA_DIR=/tmp/jn-ai-studio-media

CMD sh -c 'uvicorn backend.main:app --app-dir /app --host 0.0.0.0 --port ${PORT:-10000}'
