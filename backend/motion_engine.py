
import os
import math
import uuid
import subprocess
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from PIL import Image, ImageDraw

router = APIRouter()

MEDIA = Path(os.getenv("MEDIA_DIR", "/tmp/jn-ai-studio-media"))
MEDIA.mkdir(parents=True, exist_ok=True)


class AnimationRequest(BaseModel):
    movement: Literal["walk", "run", "jump", "wave", "bounce"] = "walk"
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"] = "9:16"
    duration: int = Field(default=5, ge=5, le=10)
    fps: int = Field(default=24, ge=12, le=30)
    background: Literal["white", "sky"] = "white"


def draw_character(draw, cx, ground, phase, movement, scale):
    def point(x, y):
        return (int(cx + x * scale), int(ground + y * scale))

    outline = (35, 39, 57)
    skin = (255, 218, 190)
    blue = (48, 137, 190)
    green = (111, 126, 48)
    red = (210, 48, 48)

    if movement in ("walk", "run"):
        power = 34 if movement == "run" else 22
        leg = math.sin(phase) * power
        arm = math.sin(phase + math.pi) * power
        bob = abs(math.sin(phase * 2)) * (8 if movement == "run" else 4)
    elif movement == "jump":
        leg = math.sin(phase) * 18
        arm = -35
        bob = (1 - math.cos(phase)) * 26
    elif movement == "wave":
        leg, arm, bob = 0, 0, 0
    else:
        leg = math.sin(phase) * 8
        arm = math.sin(phase) * 12
        bob = abs(math.sin(phase)) * 14

    gy = -bob

    # Moving legs and shoes
    for side in (-1, 1):
        swing = leg * side
        hip = point(side * 13, -66 + gy)
        knee = point(side * 13 + swing * .42, -32 + gy)
        foot = point(side * 13 + swing, -4 + gy)

        draw.line([hip, knee, foot], fill=outline,
                  width=max(5, int(13 * scale)), joint="curve")
        draw.line([hip, knee, foot], fill=green,
                  width=max(3, int(9 * scale)), joint="curve")

        shoe = [
            point(side * 13 + swing - 12, -7 + gy),
            point(side * 13 + swing + 12, -7 + gy),
            point(side * 13 + swing + 18, 2 + gy),
            point(side * 13 + swing - 10, 3 + gy)
        ]
        draw.polygon(shoe, fill=red, outline=outline)

    # Moving arms
    for side in (-1, 1):
        shoulder = point(side * 23, -108 + gy)

        if movement == "wave" and side == 1:
            elbow = point(35, -125 + gy)
            hand = point(42, -158 + math.sin(phase * 3) * 7 + gy)
        else:
            angle = arm * side
            elbow = point(side * 31 + angle * .35, -93 + gy)
            hand = point(side * 39 + angle, -63 + gy)

        draw.line([shoulder, elbow, hand], fill=outline,
                  width=max(6, int(16 * scale)), joint="curve")
        draw.line([shoulder, elbow, hand], fill=blue,
                  width=max(4, int(11 * scale)), joint="curve")

        x, y = hand
        r = int(7 * scale)
        draw.ellipse((x-r, y-r, x+r, y+r),
                     fill=skin, outline=outline)

    # Hoodie body
    torso = [
        point(-30, -116 + gy), point(30, -116 + gy),
        point(39, -65 + gy), point(24, -58 + gy),
        point(-24, -58 + gy), point(-39, -65 + gy)
    ]
    draw.polygon(torso, fill=blue, outline=outline)

    # Neck
    draw.rectangle(
        [point(-9, -132 + gy), point(9, -113 + gy)],
        fill=skin
    )

    # Face
    x1, y1 = point(-34, -190 + gy)
    x2, y2 = point(34, -124 + gy)
    draw.ellipse((x1, y1, x2, y2),
                 fill=skin, outline=outline,
                 width=max(2, int(3 * scale)))

    # Curly hair
    curls = [
        (-29, -180, 13), (-19, -194, 14),
        (-4, -199, 14), (12, -195, 14),
        (27, -184, 13), (-34, -164, 10),
        (34, -164, 10)
    ]

    for dx, dy, radius in curls:
        x, y = point(dx, dy + gy)
        r = int(radius * scale)
        draw.ellipse(
            (x-r, y-r, x+r, y+r),
            fill=(36, 42, 66), outline=outline
        )

    # Blue eyes
    for ex in (-13, 13):
        x, y = point(ex, -160 + gy)
        r = int(6 * scale)
        draw.ellipse((x-r, y-r, x+r, y+r), fill="white")
        draw.ellipse(
            (x-int(3*scale), y-int(4*scale),
             x+int(3*scale), y+int(4*scale)),
            fill=(32, 116, 164)
        )
        draw.ellipse(
            (x-int(scale), y-int(2*scale),
             x+int(scale), y+int(2*scale)),
            fill=(20, 25, 35)
        )

    # Smile
    x1, y1 = point(-10, -147 + gy)
    x2, y2 = point(10, -131 + gy)
    draw.arc((x1, y1, x2, y2), 15, 165,
             fill=(150, 55, 65), width=max(2, int(2 * scale)))


def make_frame(path, width, height, frame, fps, movement, background):
    if background == "sky":
        image = Image.new("RGB", (width, height), (218, 244, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle(
            (0, int(height * .82), width, height),
            fill=(226, 239, 207)
        )
    else:
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)

    phase = 2 * math.pi * frame / (fps * 1.5)
    scale = min(width / 420, height / 780)
    cx = width / 2
    ground = height * .72

    if movement == "jump":
        ground = height * .76

    # Ground shadow
    draw.ellipse(
        (int(cx-85*scale), int(ground-2*scale),
         int(cx+85*scale), int(ground+12*scale)),
        fill=(205, 205, 205)
    )

    draw_character(draw, cx, ground, phase, movement, scale)
    image.save(path, quality=94)


@router.post("/stickman-animation")
async def stickman_animation(req: AnimationRequest):
    sizes = {
        "9:16": (720, 1280),
        "16:9": (1280, 720),
        "1:1": (900, 900),
        "4:5": (864, 1080)
    }

    width, height = sizes[req.aspect_ratio]
    job = uuid.uuid4().hex
    frame_dir = MEDIA / f"frames_{job}"
    frame_dir.mkdir(parents=True, exist_ok=True)

    output = MEDIA / f"jn_stickman_animation_{job}.mp4"
    total_frames = req.duration * req.fps

    try:
        for frame in range(total_frames):
            frame_path = frame_dir / f"frame_{frame:05d}.jpg"
            make_frame(
                frame_path, width, height, frame,
                req.fps, req.movement, req.background
            )

        command = [
            "ffmpeg", "-y",
            "-framerate", str(req.fps),
            "-i", str(frame_dir / "frame_%05d.jpg"),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-t", str(req.duration),
            str(output)
        ]

        result = subprocess.run(
            command, capture_output=True,
            text=True, timeout=300
        )

        if result.returncode != 0 or not output.exists():
            raise HTTPException(
                500, "Animation render failed: " + result.stderr[-1000:]
            )

    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Animation render timed out.")

    finally:
        for file in frame_dir.glob("*"):
            file.unlink(missing_ok=True)
        frame_dir.rmdir()

    base = os.getenv(
        "PUBLIC_BASE_URL",
        "https://jn-ai-studio.onrender.com"
    ).rstrip("/")

    video_url = f"{base}/media/{output.name}"

    return {
        "status": "success",
        "video_url": video_url,
        "url": video_url,
        "duration": req.duration,
        "resolution": f"{width}x{height}",
        "fps": req.fps,
        "movement": req.movement,
        "animation_type": "procedural_2d_character_animation",
        "note": "This renders a new cartoon character with moving arms and legs. It does not animate the uploaded image itself."
    }
    
