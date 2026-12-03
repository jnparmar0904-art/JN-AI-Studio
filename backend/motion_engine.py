"""Add-on camera-motion renderer for the existing JN AI Studio backend.

This renders real MP4 camera movement from one or more generated still images.
It does not synthesize new limb/body poses; that requires a video model or
multiple separately generated pose frames.
"""
import os
import uuid
import subprocess
from pathlib import Path
from typing import List, Optional, Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
MEDIA = Path(os.getenv("MEDIA_DIR", "/tmp/jn-ai-studio-media"))
MEDIA.mkdir(parents=True, exist_ok=True)


class CameraMotionRequest(BaseModel):
    image_url: Optional[str] = None
    image_urls: List[str] = Field(default_factory=list)
    audio_url: Optional[str] = None
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"] = "9:16"
    duration: int = Field(default=5, ge=5, le=10)
    movement: Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "shake", "gentle"] = "gentle"


async def _download(url: str, suffix: str) -> Path:
    if not url.startswith("https://"):
        raise HTTPException(422, "Media links must start with https://")
    try:
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Could not download media: " + str(exc)[:300])
    if response.status_code >= 400:
        raise HTTPException(400, f"Could not download media: HTTP {response.status_code}")
    path = MEDIA / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(response.content)
    return path


def _movement_filter(movement: str, width: int, height: int, seconds: float) -> str:
    frames = max(1, int(seconds * 30))
    if movement == "zoom_in":
        z = "min(zoom+0.0012,1.12)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif movement == "zoom_out":
        z = "max(1.0,1.12-on*0.0012)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif movement == "pan_left":
        z = "1.10"
        x = "max(0,min(iw-iw/zoom,(iw-iw/zoom)/2+on*0.35))"
        y = "ih/2-(ih/zoom/2)"
    elif movement == "pan_right":
        z = "1.10"
        x = "max(0,min(iw-iw/zoom,(iw-iw/zoom)/2-on*0.35))"
        y = "ih/2-(ih/zoom/2)"
    elif movement == "shake":
        z = "1.08"
        x = "iw/2-(iw/zoom/2)+sin(on/3)*8"
        y = "ih/2-(ih/zoom/2)+cos(on/4)*5"
    else:
        z = "min(zoom+0.0007,1.07)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={width}x{height}:fps=30,"
        f"trim=duration={seconds:.3f},setpts=PTS-STARTPTS,format=yuv420p"
    )


@router.post("/camera-motion-video")
async def camera_motion_video(req: CameraMotionRequest):
    """Create a 5–10 second MP4 with camera motion from generated stills."""
    urls = req.image_urls or ([req.image_url] if req.image_url else [])
    if not urls:
        raise HTTPException(422, "Provide image_url or image_urls.")
    if len(urls) > 8:
        raise HTTPException(422, "Maximum 8 images per camera-motion video.")

    sizes = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
    width, height = sizes[req.aspect_ratio]
    segment = req.duration / len(urls)
    local_images = [await _download(url, ".jpg") for url in urls]
    local_audio = await _download(req.audio_url, ".audio") if req.audio_url else None
    output = MEDIA / f"jn_camera_motion_{uuid.uuid4().hex}.mp4"

    args = ["ffmpeg", "-y"]
    for image_path in local_images:
        args += ["-loop", "1", "-framerate", "30", "-t", f"{segment:.3f}", "-i", str(image_path)]
    audio_index = len(local_images)
    if local_audio:
        args += ["-i", str(local_audio)]

    filters = []
    for i in range(len(local_images)):
        filters.append(f"[{i}:v]{_movement_filter(req.movement, width, height, segment)}[v{i}]")
    concat_inputs = "".join(f"[v{i}]" for i in range(len(local_images)))
    filters.append(f"{concat_inputs}concat=n={len(local_images)}:v=1:a=0,format=yuv420p[vout]")
    args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
    if local_audio:
        args += ["-map", f"{audio_index}:a:0", "-c:a", "aac"]
    else:
        args += ["-an"]
    args += [
        "-t", str(req.duration), "-r", "30", "-c:v", "libx264",
        "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)
    ]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "FFmpeg render timed out. Try fewer images or a shorter video.")
    if result.returncode != 0 or not output.exists():
        raise HTTPException(500, "Camera-motion render failed: " + result.stderr[-1200:])

    base = os.getenv("PUBLIC_BASE_URL", "https://jn-ai-studio.onrender.com").rstrip("/")
    video_url = f"{base}/media/{output.name}"
    return {
        "status": "success",
        "video_url": video_url,
        "url": video_url,
        "duration": req.duration,
        "resolution": f"{width}x{height}",
        "movement": req.movement,
        "audio_included": bool(local_audio),
        "animation_type": "camera_motion_from_still_images",
        "note": "Camera movement is rendered. Character limb/body animation requires generated pose frames or a dedicated video model."
    }
