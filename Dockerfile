
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

COPY JN_AI_Studio_Android_Starter.zip /app/starter.zip

RUN python - <<'PY'
import os
import zipfile

with zipfile.ZipFile("/app/starter.zip") as z:
    required = [
        "backend/main.py",
        "backend/requirements.txt",
        "backend/stickman_animation.py",
        "backend/__init__.py",
    ]

    for rel in required:
        matches = [n for n in z.namelist() if n.endswith("/" + rel)]
        if len(matches) != 1:
            raise FileNotFoundError(f"Missing or duplicate ZIP entry: {rel}")
        target = "/app/" + rel
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(matches[0]) as src, open(target, "wb") as dst:
            dst.write(src.read())

print("Backend files extracted successfully")
PY

RUN pip install --no-cache-dir -r /app/backend/requirements.txt

WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1

CMD sh -c 'uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}'
