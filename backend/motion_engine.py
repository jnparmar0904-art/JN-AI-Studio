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

MOVEMENTS = Literal[
    "walk", "run", "jump", "wave", "bounce", "idle", "dance",
    "clap", "point", "sit", "stand", "crouch", "kick", "punch",
    "stretch", "nod", "shake_head", "celebrate", "fall", "crawl",
    "skip", "march", "turn", "spin", "squat", "push", "pull",
    "thumbs_up"
]

class AnimationRequest(BaseModel):
    movement: MOVEMENTS = "walk"
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"] = "9:16"
    duration: int = Field(default=5, ge=5, le=10)
    fps: int = Field(default=24, ge=12, le=30)
    background: Literal["white", "sky"] = "white"

def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def draw_limb(draw, a, b, color, width, joint_color=None):
    draw.line([a, b], fill=color, width=width)
    r = max(2, width // 2)
    for x, y in (a, b):
        draw.ellipse((x-r, y-r, x+r, y+r), fill=joint_color or color)

def draw_person(draw, cx, ground, scale, t, movement, width, height):
    def P(x, y):
        return (int(cx + x * scale), int(ground + y * scale))

    ink = (35, 39, 57)
    skin = (255, 218, 190)
    hoodie = (48, 137, 190)
    pants = (111, 126, 48)
    shoe = (210, 48, 48)
    hair = (36, 42, 66)

    cycle = 2 * math.pi * t
    gait = math.sin(cycle)
    bob = 0.0
    body_tilt = 0.0
    arm_l = arm_r = 0.0
    leg_l = leg_r = 0.0
    arm_pose_l = arm_pose_r = None
    leg_pose_l = leg_pose_r = None
    head_tilt = 0.0

    if movement in ("walk", "march", "skip"):
        leg_l, leg_r = 25*gait, -25*gait
        arm_l, arm_r = -30*gait, 30*gait
        bob = abs(math.sin(cycle*2))*5
        body_tilt = -5
        if movement == "march":
            leg_l, leg_r = 38*gait, -38*gait
            arm_l, arm_r = -38*gait, 38*gait
        if movement == "skip":
            bob = abs(math.sin(cycle))*12
            leg_l, leg_r = 34*gait, -34*gait
    elif movement == "run":
        leg_l, leg_r = 48*gait, -48*gait
        arm_l, arm_r = -48*gait, 48*gait
        bob = abs(math.sin(cycle*2))*10
        body_tilt = -8
    elif movement == "jump":
        bob = (1 - math.cos(cycle))*22
        leg_l, leg_r = 18*math.sin(cycle), -18*math.sin(cycle)
        arm_l = arm_r = -28
    elif movement == "bounce":
        bob = abs(math.sin(cycle))*17
        leg_l, leg_r = 8*gait, -8*gait
        arm_l, arm_r = 15*gait, -15*gait
    elif movement == "wave":
        arm_pose_r = (P(26, -110), P(38, -145 + 9*math.sin(cycle*2)), P(34, -174 + 9*math.sin(cycle*2)))
    elif movement == "dance":
        bob = abs(math.sin(cycle*2))*12
        body_tilt = 8*math.sin(cycle)
        arm_l, arm_r = 45*math.sin(cycle), -45*math.sin(cycle+1.2)
        leg_l, leg_r = 30*math.sin(cycle+1), -30*math.sin(cycle+2)
    elif movement == "clap":
        clap = 8 * abs(math.sin(cycle*2))
        arm_pose_l = (P(-26,-110), P(-12+clap,-126), P(-3+clap,-132))
        arm_pose_r = (P(26,-110), P(12-clap,-126), P(3-clap,-132))
    elif movement == "point":
        arm_pose_r = (P(26,-110), P(48,-126), P(75,-126))
    elif movement == "sit":
        leg_pose_l = (P(-13,-65), P(-37,-36), P(-60,-35))
        leg_pose_r = (P(13,-65), P(37,-36), P(60,-35))
        bob = 2*math.sin(cycle)
    elif movement in ("crouch", "squat"):
        bob = 24 + 5*math.sin(cycle)
        leg_pose_l = (P(-13,-65+bob), P(-31,-35+bob), P(-43,-5+bob))
        leg_pose_r = (P(13,-65+bob), P(31,-35+bob), P(43,-5+bob))
        arm_l, arm_r = 22, -22
    elif movement == "kick":
        leg_l = 0
        leg_pose_r = (P(13,-65), P(45,-48-25*abs(math.sin(cycle))), P(72,-42-45*abs(math.sin(cycle))))
        arm_l, arm_r = -22, 22
    elif movement == "punch":
        punch = 10 * max(0, math.sin(cycle*2))
        arm_pose_r = (P(26,-110), P(52+punch,-124), P(82+punch,-124))
        arm_pose_l = (P(-26,-110), P(-38,-94), P(-42,-78))
    elif movement == "stretch":
        arm_pose_l = (P(-26,-110), P(-42,-145), P(-34,-180))
        arm_pose_r = (P(26,-110), P(42,-145), P(34,-180))
    elif movement == "nod":
        head_tilt = 4*math.sin(cycle*2)
    elif movement == "shake_head":
        head_tilt = 8*math.sin(cycle*2)
    elif movement == "celebrate":
        bob = abs(math.sin(cycle))*9
        arm_pose_l = (P(-26,-110), P(-42,-145), P(-48,-174))
        arm_pose_r = (P(26,-110), P(42,-145), P(48,-174))
        leg_l, leg_r = 20*gait, -20*gait
    elif movement == "fall":
        body_tilt = 52 * clamp(t*2, 0, 1)
        bob = 20
        arm_l, arm_r = -25, 30
    elif movement == "crawl":
        bob = 32
        body_tilt = 60
        leg_l, leg_r = 22*gait, -22*gait
        arm_l, arm_r = 25*gait, -25*gait
    elif movement == "turn":
        head_tilt = 3*math.sin(cycle)
        body_tilt = 10*math.sin(cycle)
    elif movement == "spin":
        body_tilt = 18*math.sin(cycle)
        arm_l, arm_r = 35*math.sin(cycle), -35*math.sin(cycle)
        leg_l, leg_r = 22*math.sin(cycle+1), -22*math.sin(cycle+1)
    elif movement == "push":
        arm_pose_l = (P(-26,-110), P(-45,-103), P(-63,-98))
        arm_pose_r = (P(26,-110), P(45,-103), P(63,-98))
        body_tilt = -7
    elif movement == "pull":
        arm_pose_l = (P(-26,-110), P(-48,-92), P(-38,-80))
        arm_pose_r = (P(26,-110), P(48,-92), P(38,-80))
        body_tilt = 6
    elif movement == "thumbs_up":
        arm_pose_r = (P(26,-110), P(42,-130), P(38,-157))

    gy = -bob
    torso_top = P(-30, -116 + gy)
    torso_top_r = P(30, -116 + gy)
    torso_bottom_r = P(25 + body_tilt*.12, -58 + gy)
    torso_bottom_l = P(-25 + body_tilt*.12, -58 + gy)

    for side, swing, custom in ((-1, leg_l, leg_pose_l), (1, leg_r, leg_pose_r)):
        hip = P(side*13, -66 + gy)
        if custom:
            knee, foot = custom[1], custom[2]
        elif movement in ("walk", "march", "run", "skip"):
            # Natural alternating gait: one leg reaches forward while the
            # opposite leg pushes off; lifted leg bends at the knee.
            phase = cycle + (0 if side == -1 else math.pi)
            step = math.sin(phase)
            lift = max(0.0, math.cos(phase))
            lift_height = 43 if movement == "run" else (31 if movement == "skip" else 25)
            stride = 46 if movement == "run" else (38 if movement == "skip" else 34)
            knee_x = side*13 + step*stride*0.38
            foot_x = side*13 + step*stride
            knee_y = -34 - lift*lift_height*0.38 + gy
            foot_y = -5 - lift*lift_height + gy
            # Pull heel upward on the recovery phase instead of keeping the
            # whole leg rigid and straight.
            if lift > 0.15:
                knee_y -= 7*lift
            knee = P(knee_x, knee_y)
            foot = P(foot_x, foot_y)
        else:
            knee = P(side*13 + swing*.42, -32 + gy)
            foot = P(side*13 + swing, -4 + gy)

        draw_limb(draw, hip, knee, ink, max(5, int(13*scale)))
        draw_limb(draw, hip, knee, pants, max(3, int(9*scale)))
        draw_limb(draw, knee, foot, ink, max(5, int(13*scale)))
        draw_limb(draw, knee, foot, pants, max(3, int(9*scale)))
        fx, fy = foot
        shoe_poly = [(fx-int(11*scale), fy-int(5*scale)),
                     (fx+int(13*scale), fy-int(5*scale)),
                     (fx+int(22*scale), fy+int(2*scale)),
                     (fx-int(9*scale), fy+int(4*scale))]
        draw.polygon(shoe_poly, fill=shoe, outline=ink)

    for side, swing, custom in ((-1, arm_l, arm_pose_l), (1, arm_r, arm_pose_r)):
        shoulder = P(side*23, -108 + gy)
        if custom:
            shoulder, elbow, hand = custom
        elif movement in ("walk", "march", "run", "skip"):
            # Arms swing opposite to the legs and stay naturally bent.
            phase = cycle + (math.pi if side == -1 else 0)
            arm_swing = math.sin(phase)
            elbow = P(side*31 + arm_swing*13, -91 + gy)
            hand = P(side*31 + arm_swing*24, -68 + gy)
        else:
            elbow = P(side*31 + swing*.35, -92 + gy)
            hand = P(side*39 + swing, -63 + gy)
        draw_limb(draw, shoulder, elbow, ink, max(6, int(15*scale)))
        draw_limb(draw, shoulder, elbow, hoodie, max(4, int(10*scale)))
        draw_limb(draw, elbow, hand, ink, max(6, int(15*scale)))
        draw_limb(draw, elbow, hand, hoodie, max(4, int(10*scale)))
        hx_hand, hy_hand = hand
        rr = max(4, int(7*scale))
        draw.ellipse((hx_hand-rr,hy_hand-rr,hx_hand+rr,hy_hand+rr), fill=skin, outline=ink)

    draw.polygon([torso_top, torso_top_r, torso_bottom_r, torso_bottom_l],
                 fill=hoodie, outline=ink)
    draw.line([P(0,-111+gy), P(0,-68+gy)], fill=(32,105,151),
              width=max(1,int(2*scale)))

    # Neck follows the slight forward lean during walking.
    draw.polygon([P(-9,-132+gy), P(9,-132+gy),
                  P(8,-113+gy), P(-7,-113+gy)], fill=skin, outline=ink)

    # Walking characters look in the direction they are travelling.
    # One visible eye + projecting nose makes the profile readable.
    facing_right = movement in ("walk", "march", "run", "skip", "crawl")
    head_shift = 7 if facing_right else 0
    hx, hy = P(head_tilt + head_shift, -157 + gy)
    face_w, face_h = int(66*scale), int(64*scale)
    face_box = (hx-face_w//2, hy-face_h//2, hx+face_w//2, hy+face_h//2)
    draw.rounded_rectangle(face_box, radius=max(5,int(12*scale)),
                           fill=skin, outline=ink, width=max(2,int(3*scale)))
    if facing_right:
        nose_y = hy + int(1*scale)
        draw.polygon([(hx+int(25*scale), nose_y-int(5*scale)),
                      (hx+int(38*scale), nose_y),
                      (hx+int(25*scale), nose_y+int(6*scale))],
                     fill=skin, outline=ink)

    for dx, dy, radius in [(-27,-184,11),(-16,-195,12),(-3,-199,12),
                           (11,-196,12),(25,-185,11),(-32,-170,9),(31,-170,9)]:
        x, y = P(dx + head_tilt + head_shift, dy+gy)
        r = max(3,int(radius*scale))
        draw.ellipse((x-r,y-r,x+r,y+r), fill=hair, outline=ink)

    eye_positions = (10,) if facing_right else (-13, 13)
    for ex in eye_positions:
        x, y = P(ex + head_tilt + head_shift, -160+gy)
        r = max(3,int(6*scale))
        draw.ellipse((x-r,y-r,x+r,y+r), fill="white")
        draw.ellipse((x-int(3*scale),y-int(4*scale),
                      x+int(3*scale),y+int(4*scale)), fill=(32,116,164))
        draw.ellipse((x-int(scale),y-int(2*scale),
                      x+int(scale),y+int(2*scale)), fill=(20,25,35))

    if facing_right:
        mx, my = P(19 + head_tilt + head_shift, -143+gy)
        draw.arc((mx-int(7*scale),my-int(5*scale),
                  mx+int(5*scale),my+int(6*scale)),
                 5, 155, fill=(150,55,65), width=max(2,int(2*scale)))
    else:
        mx, my = P(head_tilt, -143+gy)
        draw.arc((mx-int(11*scale),my-int(6*scale),
                  mx+int(11*scale),my+int(8*scale)),
                 10, 165, fill=(150,55,65), width=max(2,int(2*scale)))

def frame_position(frame, total_frames, movement, width):
    p = frame / max(1, total_frames-1)
    if movement in ("walk", "march", "run", "skip"):
        margin = 0.18
        return width * (margin + 0.64*p)
    if movement == "crawl":
        return width * (0.18 + 0.60*p)
    return width * 0.5

def make_frame(path, width, height, frame, total_frames, fps, movement, background):
    if background == "sky":
        image = Image.new("RGB", (width, height), (218,244,255))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0,int(height*.82),width,height), fill=(226,239,207))
    else:
        image = Image.new("RGB", (width,height), "white")
        draw = ImageDraw.Draw(image)

    t = (frame / max(1, fps)) * 1.35
    cx = frame_position(frame, total_frames, movement, width)
    # Larger framing than the previous version: character is easier to see.
    scale = min(width/360, height/680)
    ground = height*.72
    if movement in ("sit", "crouch", "squat", "crawl"):
        ground = height*.75
    if movement == "jump":
        ground = height*.76

    shadow_w = 85*scale
    shadow_y = ground + 5*scale
    draw.ellipse((int(cx-shadow_w), int(shadow_y-5*scale),
                  int(cx+shadow_w), int(shadow_y+8*scale)),
                 fill=(210,210,210))
    draw_person(draw, cx, ground, scale, t, movement, width, height)
    image.save(path, quality=94)

@router.post("/stickman-animation")
async def stickman_animation(req: AnimationRequest):
    sizes = {
        "9:16": (720,1280),
        "16:9": (1280,720),
        "1:1": (900,900),
        "4:5": (864,1080)
    }
    width, height = sizes[req.aspect_ratio]
    job = uuid.uuid4().hex
    frame_dir = MEDIA / f"frames_{job}"
    frame_dir.mkdir(parents=True, exist_ok=True)
    output = MEDIA / f"jn_stickman_animation_{job}.mp4"
    total_frames = req.duration * req.fps

    try:
        for frame in range(total_frames):
            make_frame(frame_dir / f"frame_{frame:05d}.jpg",
                       width, height, frame, total_frames, req.fps,
                       req.movement, req.background)

        command = [
            "ffmpeg","-y","-framerate",str(req.fps),
            "-i",str(frame_dir/"frame_%05d.jpg"),
            "-c:v","libx264","-preset","veryfast",
            "-pix_fmt","yuv420p","-movflags","+faststart",
            "-t",str(req.duration),str(output)
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
        if result.returncode != 0 or not output.exists():
            raise HTTPException(500, "Animation render failed: " + result.stderr[-1200:])
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Animation render timed out.")
    finally:
        for file in frame_dir.glob("*"):
            file.unlink(missing_ok=True)
        frame_dir.rmdir()

    base = os.getenv("PUBLIC_BASE_URL","https://jn-ai-studio.onrender.com").rstrip("/")
    video_url = f"{base}/media/{output.name}"
    return {
        "status":"success",
        "video_url":video_url,
        "url":video_url,
        "duration":req.duration,
        "resolution":f"{width}x{height}",
        "fps":req.fps,
        "movement":req.movement,
        "supported_movements":[
            "walk","run","jump","wave","bounce","idle","dance","clap",
            "point","sit","stand","crouch","kick","punch","stretch",
            "nod","shake_head","celebrate","fall","crawl","skip","march",
            "turn","spin","squat","push","pull","thumbs_up"
        ],
        "animation_type":"procedural_2d_stickman_animation",
        "note":"Creates a new animated JN-style cartoon character. It does not animate an uploaded image."
    }
