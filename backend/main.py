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

MEDIA = Path(os.getenv("MEDIA_DIR", "/tmp/jn-ai-studio-media"))
MEDIA.mkdir(parents=True, exist_ok=True)

# Cloudflare Workers AI is used for image generation.
CLOUDFLARE_ACCOUNT_ID = (
    os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    or os.getenv("CLOUDFLARE_ACCOUNT", "").strip()
)
CLOUDFLARE_API_TOKEN = (
    os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    or os.getenv("CLOUDFLARE_API_KEY", "").strip()
)
CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

# Hugging Face remains optional for video generation only.
HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
HF_VIDEO_MODEL = os.getenv("HF_VIDEO_MODEL", "").strip()
HF_ENDPOINT = "https://router.huggingface.co/hf-inference/models/"

app = FastAPI(title="JN AI Studio Generation Backend", version="3.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/media", StaticFiles(directory=str(MEDIA)), name="media")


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
    image_base64: Optional[str] = None
    image_mime_type: Optional[str] = "image/jpeg"
    fps: Optional[int] = 24
    camera_movement: Optional[str] = "Zoom In"
    motion_strength: Optional[str] = "Medium"
    motion_speed: Optional[str] = "Normal"
    auto_music: Optional[bool] = True
    auto_sfx: Optional[bool] = True
    resolution: Optional[str] = "1080p"


def get_prompt(p: Payload) -> str:
    prompt = p.prompt or p.description or p.text or p.script
    if not prompt or not prompt.strip():
        raise HTTPException(422, "Please provide prompt, description, text, or script.")
    return prompt.strip()


def hf_headers():
    if not HF_TOKEN:
        raise HTTPException(503, "HF_TOKEN is missing. Add it in Render > Environment.")
    return {"Authorization": f"Bearer {HF_TOKEN}"}


def media_url(filename: str) -> str:
    base = os.getenv("PUBLIC_BASE_URL", "https://jn-ai-studio.onrender.com").rstrip("/")
    return f"{base}/media/{filename}"


async def cloudflare_image_request(prompt: str):
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise HTTPException(
            503,
            "Cloudflare credentials are missing. Check CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in Render Environment."
        )

    if len(prompt) > 2048:
        raise HTTPException(422, "Cloudflare FLUX prompt must be 2048 characters or fewer.")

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
        raise HTTPException(502, "Could not reach Cloudflare: " + str(exc)[:500])

    if response.status_code >= 400:
        raise HTTPException(
            response.status_code,
            "Cloudflare image error: " + response.text[:1000]
        )

    try:
        payload = response.json()
        image_base64 = payload.get("result", {}).get("image")
        if not image_base64:
            detail = payload.get("errors") or payload.get("messages") or payload
            raise ValueError(str(detail)[:700])
        image_bytes = base64.b64decode(image_base64)
    except Exception as exc:
        raise HTTPException(502, "Could not decode Cloudflare image response: " + str(exc)[:700])

    return image_bytes, "image/jpeg"


async def hf_request(model: str, prompt: str):
    async with httpx.AsyncClient(timeout=300) as client:
        response = await client.post(
            HF_ENDPOINT + model,
            headers={**hf_headers(), "Accept": "*/*"},
            json={"inputs": prompt},
        )
    if response.status_code >= 400:
        raise HTTPException(response.status_code, "Hugging Face error: " + response.text[:1000])
    return response.content, response.headers.get("content-type", "application/octet-stream")


@app.get("/")
def home():
    return {"name": "JN AI Studio Generation Backend", "status": "healthy", "version": "3.2.0"}


@app.get("/health")
def health():
    ffmpeg_ok = subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
    return {
        "status": "healthy",
        "version": "3.2.0",
        "cloudflare_configured": bool(CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN),
        "image_provider": "cloudflare-workers-ai",
        "image_model": CF_IMAGE_MODEL,
        "hf_token_configured": bool(HF_TOKEN),
        "video_model_configured": bool(HF_VIDEO_MODEL),
        "ffmpeg": ffmpeg_ok,
    }


@app.post("/image")
async def generate_image(p: Payload):
    prompt = get_prompt(p)
    data, content_type = await cloudflare_image_request(prompt)
    if not content_type.startswith("image/"):
        raise HTTPException(502, f"Cloudflare returned {content_type}, not an image.")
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
        + ", full body 2D hand-drawn explainer stickman character, bold clean black outlines, "
          "flat colors, simple light background, consistent character design"
    )
    return await generate_image(p)


@app.post("/storyboard-sheet")
async def storyboard_sheet(p: Payload):
    prompt = get_prompt(p)
    p.prompt = (
        "Create a clear storyboard contact sheet with 6 to 9 distinct sequential panels. "
        "Keep the same character design in every panel. Story: " + prompt
    )
    return await generate_image(p)


async def download_https(url: str, suffix: str) -> Path:
    if not url.startswith("https://"):
        raise HTTPException(422, "Media links must start with https://")
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        response = await client.get(url)
    if response.status_code >= 400:
        raise HTTPException(400, f"Could not download media: HTTP {response.status_code}")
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
        rows.append(f"{i+1}\n{stamp(start)} --> {stamp(end)}\n{word}\n")
    path.write_text("\n".join(rows), encoding="utf-8")


async def render_slideshow(
    image_urls: List[str],
    audio_path: Path,
    duration: int,
    srt_path: Optional[Path] = None,
):
    if not image_urls:
        raise HTTPException(422, "Provide at least one image URL.")
    local_images = [await download_https(url, ".jpg") for url in image_urls[:30]]
    out = MEDIA / f"{uuid.uuid4().hex}.mp4"
    segment = max(2, duration // len(local_images))
    args = ["ffmpeg", "-y"]
    for img in local_images:
        args += ["-loop", "1", "-t", str(segment), "-i", str(img)]
    audio_index = len(local_images)
    args += ["-i", str(audio_path)]
    filters = []
    for i in range(len(local_images)):
        filters.append(
            f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,zoompan=z='min(zoom+0.0007,1.08)':d=1:"
            f"s=1080x1920:fps=30,setsar=1[v{i}]"
        )
    concat = "".join(f"[v{i}]" for i in range(len(local_images)))
    filters.append(f"{concat}concat=n={len(local_images)}:v=1:a=0,format=yuv420p[v]")
    if srt_path:
        srt_arg = str(srt_path).replace("\\", "/").replace(":", r"\:")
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
    proc = subprocess.run(args, capture_output=True, text=True, timeout=360)
    if proc.returncode:
        raise HTTPException(500, "FFmpeg render failed: " + proc.stderr[-1200:])
    return out


@app.post("/render-video")
async def render_video(p: Payload):
    urls = p.image_urls or ([p.image_url] if p.image_url else [])
    if not urls or not p.audio_url:
        raise HTTPException(422, "render-video requires image_url(s) and audio_url.")
    audio = await download_https(p.audio_url, ".mp3")
    duration = max(5, min(int(p.duration or 35), 180))
    out = await render_slideshow(urls, audio, duration)
    url = media_url(out.name)
    return {"status": "success", "video_url": url, "url": url, "duration": duration}


@app.post("/faceless-short")
async def faceless_short(p: Payload):
    script = get_prompt(p)
    urls = p.image_urls or ([p.image_url] if p.image_url else [])
    if not urls:
        raise HTTPException(422, "Generate or provide scene image URLs first.")
    duration = max(10, min(int(p.duration or 35), 60))
    audio = MEDIA / f"{uuid.uuid4().hex}.mp3"
    try:
        communicate = edge_tts.Communicate(script, p.voice or "en-US-AriaNeural")
        await communicate.save(str(audio))
    except Exception as exc:
        raise HTTPException(502, "Free online TTS failed: " + str(exc)[:500])
    srt = MEDIA / f"{uuid.uuid4().hex}.srt"
    make_srt(script, duration, srt)
    out = await render_slideshow(urls, audio, duration, srt)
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


@app.post("/motion-video")
@app.post("/image-to-video")
@app.post("/image-to-video-upload")
@app.post("/text-to-video")
@app.post("/stickman-animation")
async def provider_video(p: Payload):
    if not HF_VIDEO_MODEL:
        raise HTTPException(
            503,
            "Video AI is not connected yet. Set HF_VIDEO_MODEL to a video model available to your Hugging Face account."
        )
    prompt = get_prompt(p)
    data, content_type = await hf_request(HF_VIDEO_MODEL, prompt)
    if not content_type.startswith("video/") and not data.startswith(b"\x00\x00\x00"):
        raise HTTPException(502, f"Video provider returned unexpected content type: {content_type}")
    filename = f"{uuid.uuid4().hex}.mp4"
    (MEDIA / filename).write_bytes(data)
    url = media_url(filename)
    return {"status": "success", "video_url": url, "url": url, "model": HF_VIDEO_MODEL}


# ---------------- JN AI Studio Animation Studio v2 ----------------

def decode_uploaded_image(p: Payload) -> Path:
    if not p.image_base64:
        raise HTTPException(422, "Upload an image with image_base64.")
    try:
        raw = base64.b64decode(p.image_base64, validate=True)
    except Exception:
        raise HTTPException(422, "Uploaded image data is not valid base64.")
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(413, "Image is too large. Please use an image under 15 MB.")
    mime = (p.image_mime_type or "image/jpeg").lower()
    suffix = ".png" if "png" in mime else ".webp" if "webp" in mime else ".jpg"
    path = MEDIA / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(raw)
    return path


def video_dimensions(ratio: str, resolution: str = "1080p"):
    base = 720 if resolution == "720p" else 1080
    dims = {
        "9:16": (int(base * 9 / 16), base),
        "16:9": (base, int(base * 9 / 16)),
        "1:1": (base, base),
        "4:5": (int(base * 4 / 5), base),
    }
    w, h = dims.get(ratio or "9:16", dims["9:16"])
    # H.264 encoders require even dimensions.
    return w - (w % 2), h - (h % 2)


@app.post("/unlimited-motion-animation")
async def unlimited_motion_animation(p: Payload):
    """No-AI-credit image motion render. Camera movement only; not generative subject animation."""
    image_path = decode_uploaded_image(p)
    prompt = (p.prompt or "").lower()
    duration = max(5, min(int(p.duration or 5), 30))
    fps = max(12, min(int(p.fps or 24), 30))
    width, height = video_dimensions(p.aspect_ratio or "9:16", p.resolution or "1080p")
    camera = (p.camera_movement or "Zoom In").lower()
    strength = (p.motion_strength or "Medium").lower()
    speed = (p.motion_speed or "Normal").lower()
    zoom_step = {"subtle": "0.00025", "medium": "0.00055", "strong": "0.0009"}.get(strength, "0.00055")
    if speed == "slow": zoom_step = "0.00025"
    if speed == "fast": zoom_step = "0.0010"
    if "zoom out" in camera or "zoom out" in prompt:
        zoom = f"max(1.0,1.10-on*{zoom_step})"
    elif "no camera" in camera:
        zoom = "1.0"
    else:
        zoom = f"min(1.0+on*{zoom_step},1.10)"
    if "pan left" in camera or "pan left" in prompt:
        x_expr = "(iw-iw/zoom)*(1-on/({duration}*{fps}))"
    elif "pan right" in camera or "pan right" in prompt:
        x_expr = "(iw-iw/zoom)*(on/({duration}*{fps}))"
    else:
        x_expr = "(iw-iw/zoom)/2"
    x_expr = x_expr.format(duration=duration, fps=fps)
    y_expr = "(ih-ih/zoom)/2"
    output = MEDIA / f"{uuid.uuid4().hex}.mp4"
    vf = (
        f"scale={width*2}:{height*2}:force_original_aspect_ratio=increase,"
        f"crop={width*2}:{height*2},"
        f"zoompan=z='{zoom}':x='{x_expr}':y='{y_expr}':d=1:s={width}x{height}:fps={fps},"
        "format=yuv420p"
    )
    args = ["ffmpeg", "-y", "-loop", "1", "-i", str(image_path)]
    audio_inputs = 0
    if p.auto_music:
        args += ["-f", "lavfi", "-i", f"sine=frequency=110:sample_rate=44100:duration={duration}"]
        audio_inputs += 1
    elif p.auto_sfx:
        # Keep the full video duration even when only a short sound effect is enabled.
        args += ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=44100:duration={duration}"]
        audio_inputs += 1
    if p.auto_sfx:
        args += ["-f", "lavfi", "-i", "sine=frequency=660:sample_rate=44100:duration=0.22"]
        audio_inputs += 1
    args += ["-t", str(duration), "-vf", vf, "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio_inputs == 1 and p.auto_music:
        args += ["-filter:a", "volume=0.025", "-c:a", "aac", "-shortest"]
    elif audio_inputs == 1 and p.auto_sfx:
        args += ["-filter:a", "volume=0.06,adelay=1200|1200", "-c:a", "aac", "-shortest"]
    elif audio_inputs == 2:
        args += ["-filter_complex", "[1:a]volume=0.025[bg];[2:a]volume=0.06,adelay=1200|1200[sfx];[bg][sfx]amix=inputs=2:duration=first[a]", "-map", "0:v:0", "-map", "[a]", "-c:a", "aac", "-shortest"]
    args += [str(output)]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=420)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Motion render timed out. Try a shorter duration or 720p.")
    if proc.returncode != 0:
        raise HTTPException(500, "Motion render failed: " + proc.stderr[-1000:])
    url = media_url(output.name)
    return {"status": "success", "mode": "no-ai-credit-motion", "video_url": url, "url": url,
            "duration": duration, "resolution": f"{width}x{height}", "fps": fps,
            "note": "Camera motion only; subject/body pose is not regenerated."}


@app.post("/true-ai-animation")
async def true_ai_animation(p: Payload):
    """Generative image-to-video. Requires a compatible HF image-to-video model configured on Render."""
    model = os.getenv("HF_IMAGE_TO_VIDEO_MODEL", "").strip()
    if not model:
        raise HTTPException(503, "True AI Animation is not configured. Add HF_IMAGE_TO_VIDEO_MODEL in Render Environment.")
    if not HF_TOKEN:
        raise HTTPException(503, "HF_TOKEN is missing in Render Environment.")
    image_path = decode_uploaded_image(p)
    prompt = get_prompt(p)
    image_bytes = image_path.read_bytes()
    # Hugging Face image-to-video models differ in their request schemas. This common JSON
    # contract sends the uploaded image as base64 alongside the motion prompt.
    payload = {"inputs": {"image": base64.b64encode(image_bytes).decode("ascii"), "prompt": prompt},
               "parameters": {"num_frames": max(16, min(int(p.duration or 5) * int(p.fps or 24), 96))}}
    try:
        async with httpx.AsyncClient(timeout=600) as client:
            response = await client.post(HF_ENDPOINT + model, headers={**hf_headers(), "Accept": "video/mp4", "Content-Type": "application/json"}, json=payload)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Could not reach the configured image-to-video model: " + str(exc)[:500])
    if response.status_code >= 400:
        raise HTTPException(response.status_code, "Image-to-video provider error: " + response.text[:1200])
    content_type = response.headers.get("content-type", "")
    data = response.content
    if not (content_type.startswith("video/") or data[:4] == b"\x00\x00\x00\x18" or data[:4] == b"\x00\x00\x00\x1c"):
        raise HTTPException(502, "The configured model did not return an MP4 video. Check that HF_IMAGE_TO_VIDEO_MODEL supports image-to-video and this input schema.")
    filename = f"{uuid.uuid4().hex}.mp4"
    (MEDIA / filename).write_bytes(data)
    url = media_url(filename)
    return {"status": "success", "mode": "generative-ai-image-to-video", "video_url": url, "url": url, "model": model}
