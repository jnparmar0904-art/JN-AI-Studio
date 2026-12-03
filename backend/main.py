
import os
import uuid
import base64
import subprocess
from pathlib import Path
from typing import Optional, List

import httpx
import edge_tts
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .motion_engine import router as motion_router

MEDIA = Path(os.getenv("MEDIA_DIR", "/tmp/jn-ai-studio-media"))
MEDIA.mkdir(parents=True, exist_ok=True)

CLOUDFLARE_ACCOUNT_ID = (
    os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    or os.getenv("CLOUDFLARE_ACCOUNT", "").strip()
)
CLOUDFLARE_API_TOKEN = (
    os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    or os.getenv("CLOUDFLARE_API_KEY", "").strip()
)
CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
HF_VIDEO_MODEL = os.getenv("HF_VIDEO_MODEL", "").strip()
HF_ENDPOINT = "https://router.huggingface.co/hf-inference/models/"

app = FastAPI(title="JN AI Studio Generation Backend", version="3.3.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/media", StaticFiles(directory=str(MEDIA)), name="media")

# Register the local stickman animation engine.
# This provides walk, run, jump, wave and bounce without a Video API.
app.include_router(motion_router)


class Payload(BaseModel):
    model_config = {"extra": "allow"}
    prompt: Optional[str] = None
    text: Optional[str] = None
    description: Optional[str] = None
    script: Optional[str] = None
    image_url: Optional[str] = None
    image_urls: List[str] = Field(default_factory=list)
    audio_url: Optional[str] = None
    aspect_ratio: Optional[str] = "9:16"
    duration: Optional[int] = 35
    voice: Optional[str] = "en-US-AriaNeural"
    model: Optional[str] = None


def get_prompt(p: Payload) -> str:
    prompt = p.prompt or p.description or p.text or p.script
    if not prompt or not prompt.strip():
        raise HTTPException(
            422,
            "Please provide prompt, description, text, or script."
        )
    return prompt.strip()


def hf_headers():
    if not HF_TOKEN:
        raise HTTPException(
            503,
            "HF_TOKEN is missing. Add it in Render > Environment."
        )
    return {"Authorization": f"Bearer {HF_TOKEN}"}


def media_url(filename: str) -> str:
    base = os.getenv(
        "PUBLIC_BASE_URL",
        "https://jn-ai-studio.onrender.com"
    ).rstrip("/")
    return f"{base}/media/{filename}"


async def cloudflare_image_request(prompt: str):
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise HTTPException(
            503,
            "Cloudflare credentials are missing. Check Render Environment."
        )

    if len(prompt) > 2048:
        raise HTTPException(
            422,
            "Cloudflare FLUX prompt must be 2048 characters or fewer."
        )

    endpoint = (
        "https://api.cloudflare.com/client/v4/accounts/"
        + CLOUDFLARE_ACCOUNT_ID
        + "/ai/run/"
        + CF_IMAGE_MODEL
    )

    try:
        async with httpx.AsyncClient(timeout=300) as client:
            response = await client.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={"prompt": prompt, "steps": 4},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            502,
            "Could not reach Cloudflare: " + str(exc)[:500]
        )

    if response.status_code >= 400:
        raise HTTPException(
            response.status_code,
            "Cloudflare image error: " + response.text[:1000]
        )

    try:
        payload = response.json()
        image_base64 = payload.get("result", {}).get("image")

        if not image_base64:
            detail = (
                payload.get("errors")
                or payload.get("messages")
                or payload
            )
            raise ValueError(str(detail)[:700])

        image_bytes = base64.b64decode(image_base64)

    except Exception as exc:
        raise HTTPException(
            502,
            "Could not decode Cloudflare image response: "
            + str(exc)[:700]
        )

    return image_bytes, "image/jpeg"


async def hf_request(model: str, prompt: str):
    async with httpx.AsyncClient(timeout=300) as client:
        response = await client.post(
            HF_ENDPOINT + model,
            headers={**hf_headers(), "Accept": "*/*"},
            json={"inputs": prompt},
        )

    if response.status_code >= 400:
        raise HTTPException(
            response.status_code,
            "Hugging Face error: " + response.text[:1000]
        )

    return response.content, response.headers.get(
        "content-type",
        "application/octet-stream"
    )


@app.get("/")
def home():
    return {
        "name": "JN AI Studio Generation Backend",
        "status": "healthy",
        "version": "3.3.1"
    }


@app.get("/health")
def health():
    ffmpeg_ok = (
        subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True
        ).returncode == 0
    )

    return {
        "status": "healthy",
        "version": "3.3.1",
        "cloudflare_configured": bool(
            CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN
        ),
        "image_provider": "cloudflare-workers-ai",
        "image_model": CF_IMAGE_MODEL,
        "hf_token_configured": bool(HF_TOKEN),
        "video_model_configured": bool(HF_VIDEO_MODEL),
        "camera_motion_video": True,
        "stickman_animation": True,
        "ffmpeg": ffmpeg_ok,
    }


@app.post("/image")
async def generate_image(p: Payload):
    prompt = get_prompt(p)
    data, content_type = await cloudflare_image_request(prompt)

    if not content_type.startswith("image/"):
        raise HTTPException(
            502,
            f"Cloudflare returned {content_type}, not an image."
        )

    filename = f"{uuid.uuid4().hex}.jpg"
    (MEDIA / filename).write_bytes(data)
    url = media_url(filename)

    return {
        "status": "success",
        "image_url": url,
        "url": url,
        "model": CF_IMAGE_MODEL,
        "provider": "cloudflare-workers-ai",
    }


@app.post("/stickman-character")
async def stickman_character(p: Payload):
    prompt = get_prompt(p)

    p.prompt = (
        prompt
        + ", full body 2D hand-drawn explainer stickman character, "
        "bold clean black outlines, flat colors, simple light background, "
        "consistent character design"
    )

    return await generate_image(p)


@app.post("/storyboard-sheet")
async def storyboard_sheet(p: Payload):
    prompt = get_prompt(p)

    p.prompt = (
        "Create a clear storyboard contact sheet with 6 to 9 "
        "distinct sequential panels. Keep the same character design "
        "in every panel. Story: " + prompt
    )

    return await generate_image(p)


async def download_https(url: str, suffix: str) -> Path:
    if not url.startswith("https://"):
        raise HTTPException(
            422,
            "Media links must start with https://"
        )

    async with httpx.AsyncClient(
        timeout=120,
        follow_redirects=True
    ) as client:
        response = await client.get(url)

    if response.status_code >= 400:
        raise HTTPException(
            400,
            f"Could not download media: HTTP {response.status_code}"
        )

    path = MEDIA / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(response.content)
    return path


def make_srt(script: str, duration: int, path: Path):
    words = script.split()

    if not words:
        raise HTTPException(422, "Script is empty.")

    step = max(0.25, duration / len(words))

    def stamp(seconds):
        ms = int(seconds * 1000)
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"

    rows = []

    for i, word in enumerate(words):
        start = i * step
        end = min(duration, (i + 1) * step)

        rows.append(
            f"{i+1}\n{stamp(start)} --> {stamp(end)}\n{word}\n"
        )

    path.write_text("\n".join(rows), encoding="utf-8")


async def render_slideshow(
    image_urls: List[str],
    audio_path: Path,
    duration: int,
    srt_path: Optional[Path] = None,
):
    if not image_urls:
        raise HTTPException(422, "Provide at least one image URL.")

    local_images = [
        await download_https(url, ".jpg")
        for url in image_urls[:30]
    ]

    out = MEDIA / f"{uuid.uuid4().hex}.mp4"
    segment = max(2, duration // len(local_images))

    args = ["ffmpeg", "-y"]

    for img in local_images:
        args += [
            "-loop", "1",
            "-t", str(segment),
            "-i", str(img)
        ]

    audio_index = len(local_images)
    args += ["-i", str(audio_path)]

    filters = []

    for i in range(len(local_images)):
        filters.append(
            f"[{i}:v]scale=1080:1920:"
            "force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "zoompan=z='min(zoom+0.0007,1.08)':d=1:"
            "s=1080x1920:fps=30,setsar=1[v" + str(i) + "]"
        )

    concat = "".join(
        f"[v{i}]" for i in range(len(local_images))
    )

    filters.append(
        f"{concat}concat=n={len(local_images)}:v=1:a=0,"
        "format=yuv420p[v]"
    )

    if srt_path:
        srt_arg = str(srt_path).replace("\\", "/").replace(
            ":", r"\:"
        )

        filters[-1] += (
            f";[v]subtitles='{srt_arg}':force_style="
            "'FontName=DejaVu Sans,FontSize=18,Outline=2,Alignment=2'[vo]"
        )

        video_map = "[vo]"
    else:
        video_map = "[v]"

    args += [
        "-filter_complex", ";".join(filters),
        "-map", video_map,
        "-map", f"{audio_index}:a:0",
        "-t", str(duration),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        str(out),
    ]

    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=360
    )

    if proc.returncode:
        raise HTTPException(
            500,
            "FFmpeg render failed: " + proc.stderr[-1200:]
        )

    return out


@app.post("/render-video")
async def render_video(p: Payload):
    urls = p.image_urls or (
        [p.image_url] if p.image_url else []
    )

    if not urls or not p.audio_url:
        raise HTTPException(
            422,
            "render-video requires image_url(s) and audio_url."
        )

    audio = await download_https(p.audio_url, ".mp3")
    duration = max(5, min(int(p.duration or 35), 180))

    out = await render_slideshow(urls, audio, duration)
    url = media_url(out.name)

    return {
        "status": "success",
        "video_url": url,
        "url": url,
        "duration": duration
    }


@app.post("/faceless-short")
async def faceless_short(p: Payload):
    script = get_prompt(p)

    urls = p.image_urls or (
        [p.image_url] if p.image_url else []
    )

    if not urls:
        raise HTTPException(
            422,
            "Generate or provide scene image URLs first."
        )

    duration = max(10, min(int(p.duration or 35), 60))
    audio = MEDIA / f"{uuid.uuid4().hex}.mp3"

    try:
        communicate = edge_tts.Communicate(
            script,
            p.voice or "en-US-AriaNeural"
        )
        await communicate.save(str(audio))

    except Exception as exc:
        raise HTTPException(
            502,
            "Free online TTS failed: " + str(exc)[:500]
        )

    srt = MEDIA / f"{uuid.uuid4().hex}.srt"
    make_srt(script, duration, srt)

    out = await render_slideshow(
        urls,
        audio,
        duration,
        srt
    )

    url = media_url(out.name)

    return {
        "status": "success",
        "video_url": url,
        "url": url,
        "audio_url": media_url(audio.name),
        "captions": "word-by-word approximate timing",
        "duration": duration,
        "resolution": "1080x1920",
    }


# Provider-based AI video routes.
# Do not register /stickman-animation here:
# that route belongs to the local motion_engine router above.
@app.post("/motion-video")
@app.post("/image-to-video")
@app.post("/image-to-video-upload")
@app.post("/text-to-video")
async def provider_video(p: Payload):
    if not HF_VIDEO_MODEL:
        raise HTTPException(
            503,
            "Video AI is not connected. Use /stickman-animation "
            "for local character animation or /camera-motion-video "
            "for camera movement."
        )

    prompt = get_prompt(p)
    data, content_type = await hf_request(
        HF_VIDEO_MODEL,
        prompt
    )

    if (
        not content_type.startswith("video/")
        and not data.startswith(b"\x00\x00\x00")
    ):
        raise HTTPException(
            502,
            f"Video provider returned unexpected content type: {content_type}"
        )

    filename = f"{uuid.uuid4().hex}.mp4"
    (MEDIA / filename).write_bytes(data)
    url = media_url(filename)

    return {
        "status": "success",
        "video_url": url,
        "url": url,
        "model": HF_VIDEO_MODEL
    }
