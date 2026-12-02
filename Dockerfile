
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    unzip \
    && rm -rf /var/lib/apt/lists/*

COPY JN_AI_Studio_Android_Starter.zip /app/starter.zip

RUN python - <<'PY'
import zipfile
import os

zip_path = "/app/starter.zip"
extract_path = "/app"

with zipfile.ZipFile(zip_path, "r") as z:
    required_files = [
        "backend/main.py",
        "backend/requirements.txt",
        "backend/stickman_animation.py"
    ]

    for file in required_files:
        if file not in z.namelist():
            raise FileNotFoundError(f"Missing from ZIP: {file}")
        z.extract(file, extract_path)

    print("All backend files extracted successfully")
PY

RUN pip install --no-cache-dir -r /app/backend/requirements.txt

WORKDIR /app/backend

ENV PYTHONUNBUFFERED=1

CMD sh -c 'uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}'
