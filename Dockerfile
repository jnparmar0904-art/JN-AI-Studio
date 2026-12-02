
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg unzip \
    && rm -rf /var/lib/apt/lists/*

COPY JN_AI_Studio_Android_Starter.zip /app/starter.zip

RUN python - <<'PY'
import zipfile

with zipfile.ZipFile('/app/starter.zip') as z:
    z.extract('backend/main.py', '/app/backend')
    z.extract('backend/requirements.txt', '/app/backend')
    z.extract('backend/stickman_animation.py', '/app/backend')
PY

RUN pip install --no-cache-dir -r /app/backend/backend/requirements.txt

WORKDIR /app/backend/backend

ENV PYTHONUNBUFFERED=1

CMD sh -c 'uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}'
