# JN AI Studio — Android starter project

This is a real Android Gradle project scaffold with a Compose UI and a small FastAPI backend starter.

## What is included
- Android app tabs: Character, Storyboard, Animate, Settings
- Storyboard panel choices: 6 / 9 / 12
- Aspect ratios: 9:16, 16:9, 1:1, 4:5
- Editable backend URL (default is the previously used Render URL)
- Backend health check and JSON API calls
- GitHub Actions workflow that builds a debug APK and uploads it as an artifact
- FastAPI starter routes: `/health`, `/storyboard-sheet`, `/stickman-character`, `/stickman-animation`

## Important honest status
This is **buildable starter source**, not a finished AI generator. The backend validates and prepares requests but does not yet create actual character images, storyboard image sheets, or MP4 files. Those require implementing renderers and/or configuring an image/video provider. Do not treat a successful HTTP response as a generated image/video.

## Build APK on GitHub
1. Upload the contents of this folder to the root of your GitHub repository (not the enclosing folder).
2. Open the repository's **Actions** tab.
3. Select **Build JN AI Studio APK** and tap **Run workflow** (or push to `main`).
4. When the run completes, open it and download the `JN-AI-Studio-debug-apk` artifact.

The workflow uses Gradle 8.9 and Java 17. The generated APK is a debug APK for testing.

## Run backend locally / deploy
From the `backend` folder install `requirements.txt`, then run:
`uvicorn main:app --host 0.0.0.0 --port 8000`

Deploy the backend folder as a Python service, with start command:
`uvicorn main:app --host 0.0.0.0 --port $PORT`

After deployment, paste the backend base URL into the app's Settings tab. The Android app currently uses HTTPS URLs.
