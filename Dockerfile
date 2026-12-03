
FROM python:3.11-slim

WORKDIR /app

# Install FFmpeg for video rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Copy backend starter ZIP
COPY JN_AI_Studio_Android_Starter.zip /app/starter.zip

# Extract backend files
RUN python - <<'PY'
import os
import zipfile

zip_path = "/app/starter.zip"
extract_path = "/app"

required_files = [
    "backend/main.py",
    "backend/requirements.txt",
    "backend/stickman_animation.py",
    "backend/__init__.py",
]

with zipfile.ZipFile(zip_path, "r") as z:
    names = z.namelist()

    for rel in required_files:
        matches = [
            name for name in names
            if name.endswith("/" + rel)
        ]

        if len(matches) != 1:
            raise FileNotFoundError(
                f"Expected exactly one ZIP entry for {rel}. Found: {matches}"
            )

        target = os.path.join(extract_path, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)

        with z.open(matches[0]) as source:
            with open(target, "wb") as destination:
                destination.write(source.read())

print("Backend files extracted successfully")
PY

# Install Python dependencies
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Run backend as a package so relative imports work
WORKDIR /app

ENV PYTHONUNBUFFERED=1

CMD sh -c 'uvicorn backend.main:app --app-dir /app --host 0.0.0.0 --port ${PORT:-10000}'
