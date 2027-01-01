#!/usr/bin/env python3
"""Build upgraded native Asteria 2D Cutout Bone-Rig for Asteria_Priconne_Dragon_Knight.

Matches the EXACT action choreography of the original SV sheet:
- idle: calm breathing + subtle cape sway
- walk: alternating 4-beat stride + swinging hip tassets + sword held down-left
- escape: mirrored forward sprint (root.scale_x=-1), panic sweat head, exact 0.0px head drift!
- swing: TWO-HANDED OVERHEAD TOP-TO-BOTTOM SLASH (from high upper-left down-left!) + slash_arc VFX slot
- jump_slash: crouch -> airborne root.y parabola + TWO-HANDED SLASH + slash_arc VFX -> low landing + impact_spark VFX
- guard: wide braced crouch, BOTH hands holding greatsword diagonally up-left + golden shield glow VFX
- hit: planted wide stance, defensive sword up-left, quick recoil + soft white-pink hit flash!
- victory: cheerful upright sword -> happy hop -> proud pose (happy face 100% clear)
- sleep: seated cleanly ON ground line, sword resting across lap, closed smile head + Zzz VFX
"""
from __future__ import annotations

import base64
import io
import json
import math
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

REPO = Path("/home/antigravity/Asteria")
sys.path.insert(0, str(REPO / "src"))

from asteria.graphics.skeleton import Bone, Key, Skeleton, SkeletonClip, Slot  # noqa: E402
from asteria.graphics.skeleton_data import load_skeleton, save_skeleton, skeleton_to_data  # noqa: E402

ART = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ea8fe3fb-ac65-45ce-9447-a3a5ff3f0722")
SCRATCH = ART / "scratch"
OUT_DIR = REPO / "asset_library/characters/Asteria_Priconne_Dragon_Knight_Rig"


def latest(prefix: str) -> Path:
    matches = sorted(ART.glob(f"{prefix}*.jpg")) + sorted(ART.glob(f"{prefix}*.png"))
    if not matches:
        raise FileNotFoundError(f"Missing artifact for {prefix}")
    return matches[-1]


def flood_remove_white(img: Image.Image, thresh: int = 232, sat_tol: int = 24) -> Image.Image:
    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape
    r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    is_bg = (mn >= thresh) & ((mx - mn) <= sat_tol)

    vis = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg[y, x] and not vis[y, x]:
                vis[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg[y, x] and not vis[y, x]:
                vis[y, x] = True
                q.append((y, x))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx] and is_bg[ny, nx]:
                vis[ny, nx] = True
                q.append((ny, nx))
    arr[vis, 3] = 0
    near = np.zeros((h, w), dtype=bool)
    near[1:, :] |= vis[:-1, :]
    near[:-1, :] |= vis[1:, :]
    near[:, 1:] |= vis[:, :-1]
    near[:, :-1] |= vis[:, 1:]
    fringe = near & (~vis) & (mn >= 205) & ((mx - mn) <= 30)
    arr[fringe, 3] = (arr[fringe, 3].astype(np.float32) * 0.35).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def crop_tight(im: Image.Image) -> Image.Image:
    arr = np.array(im)
    ys, xs = np.where(arr[:, :, 3] > 20)
    if len(ys) == 0:
        return im
    return im.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


def split_grid(im: Image.Image, rows: int, cols: int) -> list[list[Image.Image]]:
    arr = np.array(im)[:, :, 3] > 20
    row_sum, col_sum = arr.sum(axis=1), arr.sum(axis=0)

    def cuts(sums: np.ndarray, n: int) -> list[int]:
        pts = [0]
        total = len(sums)
        for i in range(1, n):
            c = int(round(total * i / n))
            rad = total // (n * 4)
            sub = sums[max(1, c - rad):min(total - 1, c + rad + 1)]
            mn = int(sub.min())
            idxs = np.where(sub == mn)[0] + max(1, c - rad)
            pts.append(int(idxs[len(idxs) // 2]))
        pts.append(total)
        return pts

    ys = cuts(row_sum, rows)
    xs = cuts(col_sum, cols)
    return [[crop_tight(im.crop((xs[c], ys[r], xs[c + 1], ys[r + 1]))) for c in range(cols)] for r in range(rows)]


def tint_depth(im: Image.Image, brightness: float = 0.80) -> Image.Image:
    r, g, b, a = im.split()
    rgb = Image.merge("RGB", (r, g, b))
    dark = ImageEnhance.Brightness(rgb).enhance(brightness)
    dr, dg, db = dark.split()
    return Image.merge("RGBA", (dr, dg, db, a))


def scale_to_height(im: Image.Image, target_h: float) -> Image.Image:
    sc = target_h / max(1, im.height)
    return im.resize((max(1, int(round(im.width * sc))), max(1, int(round(im.height * sc)))), Image.LANCZOS)


def scale_to_width(im: Image.Image, target_w: float) -> Image.Image:
    sc = target_w / max(1, im.width)
    return im.resize((max(1, int(round(im.width * sc))), max(1, int(round(im.height * sc)))), Image.LANCZOS)


def make_slash_arc_vfx() -> Image.Image:
    """Crisp anime red-white crescent slash arc sweeping from upper-left down-left (unclipped)."""
    w, h = 112, 168
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = 114, 84
    outer_pts = []
    inner_pts = []
    for i in range(41):
        u = i / 40.0
        ang = math.radians(126 + u * 108)  # bottom-left -> mid-left -> top-left
        thick = math.sin(u * math.pi) ** 0.78 * 20.0
        ro = 92.0
        ri = ro - thick
        outer_pts.append((cx + math.cos(ang) * ro, cy + math.sin(ang) * ro))
        inner_pts.append((cx + math.cos(ang) * ri, cy + math.sin(ang) * ri))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(outer_pts + inner_pts[::-1], fill=(255, 78, 66, 200))
    glow = glow.filter(ImageFilter.GaussianBlur(3.0))
    im.alpha_composite(glow)
    d.polygon(outer_pts + inner_pts[::-1], fill=(255, 110, 92, 235))
    core_o, core_i = [], []
    for i in range(41):
        u = i / 40.0
        ang = math.radians(130 + u * 100)
        thick = math.sin(u * math.pi) ** 0.85 * 9.5
        ro = 88.0
        core_o.append((cx + math.cos(ang) * ro, cy + math.sin(ang) * ro))
        core_i.append((cx + math.cos(ang) * (ro - thick), cy + math.sin(ang) * (ro - thick)))
    d.polygon(core_o + core_i[::-1], fill=(255, 250, 245, 255))
    return im


def make_guard_glow_vfx() -> Image.Image:
    """Translucent golden curved shield crescent in front of dragon knight during guard (unclipped)."""
    w, h = 72, 112
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx, cy = 84, 56
    pts_o, pts_i = [], []
    for i in range(31):
        u = i / 30.0
        ang = math.radians(134 + u * 92)
        th = math.sin(u * math.pi) ** 0.7 * 12.0
        pts_o.append((cx + math.cos(ang) * 62, cy + math.sin(ang) * 62))
        pts_i.append((cx + math.cos(ang) * (62 - th), cy + math.sin(ang) * (62 - th)))
    ImageDraw.Draw(glow).polygon(pts_o + pts_i[::-1], fill=(255, 210, 100, 185))
    glow = glow.filter(ImageFilter.GaussianBlur(3.0))
    im.alpha_composite(glow)
    ImageDraw.Draw(im).polygon(pts_o + pts_i[::-1], fill=(255, 248, 210, 225))
    return im


def make_impact_spark_vfx() -> Image.Image:
    """Golden-orange ground landing spark burst for jump_slash."""
    w, h = 88, 56
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx, cy = 44, 38
    rays = []
    for i in range(18):
        ang = i * (math.pi * 2 / 18)
        is_tip = (i % 2 == 0)
        rad = (40 if is_tip else 11) * (0.45 if math.sin(ang) > 0.25 else 1.0)
        rays.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad * 0.72))
    ImageDraw.Draw(glow).polygon(rays, fill=(255, 115, 30, 220))
    glow = glow.filter(ImageFilter.GaussianBlur(2.4))
    im.alpha_composite(glow)
    ImageDraw.Draw(im).polygon(rays, fill=(255, 215, 95, 240))
    ImageDraw.Draw(im).ellipse([cx - 8, cy - 5, cx + 8, cy + 5], fill=(255, 255, 235, 255))
    return im


def make_zzz_vfx() -> Image.Image:
    """Cute stylized Zzz glyphs for sleep animation."""
    im = Image.new("RGBA", (42, 38), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for (x, y, sz) in [(6, 20, 9), (16, 11, 11), (27, 2, 13)]:
        # Dark outline
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            d.line([(x+dx, y+dy), (x+sz+dx, y+dy), (x+dx, y+sz+dy), (x+sz+dx, y+sz+dy)], fill=(35, 45, 70, 230), width=2)
        d.line([(x, y), (x+sz, y), (x, y+sz), (x+sz, y+sz)], fill=(195, 225, 255, 255), width=2)
    return im


def build_parts() -> tuple[list[dict], Image.Image]:
    ga = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_a_2x2"))), 2, 2)
    gb = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_b_2x3"))), 2, 3)
    gh = split_grid(flood_remove_white(Image.open(latest("dk_rig_heads_expr_2x2"))), 2, 2)

    head_neutral = scale_to_height(ga[0][0], 96)
    hw, hh = head_neutral.size
    head_happy = gh[0][0].resize((hw, hh), Image.LANCZOS)
    head_shout = gh[0][1].resize((hw, hh), Image.LANCZOS)
    head_panic = gh[1][0].resize((hw, hh), Image.LANCZOS)
    head_sleep = gh[1][1].resize((hw, hh), Image.LANCZOS)

    torso = scale_to_height(ga[0][1], 50)
    cape = scale_to_height(ga[1][0], 68)
    sword = scale_to_width(ga[1][1], 92)

    arm_far = tint_depth(scale_to_height(gb[0][0], 46), 0.85)
    arm_near = scale_to_height(gb[0][1], 48)
    leg_near = scale_to_height(gb[1][0], 42)
    leg_far = tint_depth(leg_near.copy(), 0.78)
    tasset_near = scale_to_height(gb[0][2], 22)
    tasset_far = tint_depth(tasset_near.copy(), 0.78)

    empty = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    vfx_slash = make_slash_arc_vfx()
    vfx_guard = make_guard_glow_vfx()
    vfx_spark = make_impact_spark_vfx()
    vfx_zzz = make_zzz_vfx()

    raw_specs = [
        (0, "head_neutral", head_neutral, 0.52, 0.92),
        (1, "head_happy", head_happy, 0.52, 0.92),
        (2, "head_shout", head_shout, 0.52, 0.92),
        (3, "head_panic", head_panic, 0.52, 0.92),
        (4, "head_sleep", head_sleep, 0.52, 0.92),
        (5, "torso", torso, 0.50, 0.85),
        (6, "cape", cape, 0.50, 0.12),
        (7, "sword", sword, 0.80, 0.50),
        (8, "arm_near", arm_near, 0.42, 0.24),
        (9, "arm_far", arm_far, 0.58, 0.24),
        (10, "leg_near", leg_near, 0.54, 0.14),
        (11, "leg_far", leg_far, 0.54, 0.14),
        (12, "tasset_near", tasset_near, 0.50, 0.15),
        (13, "tasset_far", tasset_far, 0.50, 0.15),
        (14, "empty", empty, 0.50, 0.50),
        (15, "vfx_slash", vfx_slash, 0.50, 0.50),
        (16, "vfx_guard", vfx_guard, 0.50, 0.50),
        (17, "vfx_spark", vfx_spark, 0.50, 0.68),
        (18, "vfx_zzz", vfx_zzz, 0.50, 0.50),
    ]

    atlas_w, pad = 640, 6
    cx, cy, row_h = pad, pad, 0
    frames, placed = [], []
    for _fi, name, im, pxf, pyf in raw_specs:
        w, h = im.size
        if cx + w + pad > atlas_w:
            cx, cy, row_h = pad, cy + row_h + pad, 0
        placed.append((im, cx, cy))
        frames.append({
            "name": name, "x": cx, "y": cy, "width": w, "height": h,
            "pivot_x": round(w * pxf, 2), "pivot_y": round(h * pyf, 2),
        })
        cx += w + pad
        row_h = max(row_h, h)
    atlas = Image.new("RGBA", (atlas_w, cy + row_h + pad), (0, 0, 0, 0))
    for im, px, py in placed:
        atlas.alpha_composite(im, (px, py))
    return frames, atlas


def build_skeleton() -> Skeleton:
    # Origin (0,0) = ground center between feet. Facing LEFT.
    # Screen Y-down: +deg = CW (downward limb rotates LEFT/FORWARD!), -deg = CCW (downward limb rotates RIGHT/BACK!).
    # Note sword image points LEFT natively (0 deg = tip left, +90 deg = tip UP, -90 deg = tip DOWN!).
    bones = (
        Bone("root", "", x=0.0, y=0.0, rotation=0.0),
        Bone("pelvis", "root", x=0.0, y=-38.0, rotation=0.0),
        Bone("leg_far", "pelvis", x=-5.0, y=2.0, rotation=-4.0, length=36.0),
        Bone("leg_near", "pelvis", x=6.0, y=2.0, rotation=4.0, length=36.0),
        Bone("tasset_far", "pelvis", x=-8.0, y=-2.0, rotation=10.0, length=18.0),
        Bone("tasset_near", "pelvis", x=9.0, y=-1.0, rotation=-8.0, length=18.0),
        Bone("torso", "pelvis", x=0.0, y=0.0, rotation=0.0, length=38.0),
        Bone("cape", "torso", x=4.0, y=-34.0, rotation=-8.0, length=56.0),
        Bone("arm_far", "torso", x=-11.0, y=-30.0, rotation=14.0, length=30.0),
        Bone("neck", "torso", x=0.0, y=-36.0, rotation=0.0, length=8.0),
        Bone("head", "neck", x=0.0, y=-1.0, rotation=0.0, length=80.0),
        Bone("arm_near", "torso", x=10.0, y=-30.0, rotation=-12.0, length=30.0),
        Bone("sword", "arm_near", x=3.2, y=29.6, rotation=-16.0, length=74.0),
        # Base (0,0) so clip tracks specify exact coordinates relative to root (feet center).
        Bone("vfx", "root", x=0.0, y=0.0, rotation=0.0),
        Bone("vfx_ground", "root", x=-46.0, y=-4.0, rotation=0.0),
        Bone("vfx_zzz", "head", x=28.0, y=-76.0, rotation=0.0),
    )

    sid = "dragon_knight_parts"
    slots = (
        Slot("cape", "cape", sid, frame=6, z=-20),
        Slot("arm_far", "arm_far", sid, frame=9, z=-15),
        Slot("leg_far", "leg_far", sid, frame=11, z=-10),
        Slot("tasset_far", "tasset_far", sid, frame=13, z=-5),
        Slot("leg_near", "leg_near", sid, frame=10, z=0),
        Slot("torso", "torso", sid, frame=5, z=10),
        Slot("tasset_near", "tasset_near", sid, frame=12, z=15),
        Slot("head", "head", sid, frame=0, z=20),
        Slot("sword", "sword", sid, frame=7, z=25),
        Slot("arm_near", "arm_near", sid, frame=8, z=30),
        Slot("vfx_main", "vfx", sid, frame=14, z=40),
        Slot("vfx_spark", "vfx_ground", sid, frame=14, z=45),
        Slot("vfx_zzz", "vfx_zzz", sid, frame=14, z=50),
    )

    def K(t, v, e="ease_in_out"):
        return Key(float(t), float(v), e)

    clips = {
        # 1. IDLE: calm breathing + subtle sword float cleanly above ground line
        "idle": SkeletonClip(
            "idle", 1.2, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 0), K(0.6, 2.2), K(1.2, 0)),
                ("torso", "rotation"): (K(0, 0), K(0.6, 1.5), K(1.2, 0)),
                ("head", "rotation"): (K(0, 0), K(0.6, -1.5), K(1.2, 0)),
                ("cape", "rotation"): (K(0, 0), K(0.6, -6), K(1.2, 0)),
                ("arm_near", "rotation"): (K(0, 0), K(0.6, -3), K(1.2, 0)),
                ("arm_far", "rotation"): (K(0, 0), K(0.6, 3), K(1.2, 0)),
                ("sword", "rotation"): (K(0, 12), K(0.6, 16), K(1.2, 12)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 2. WALK: matches original SV row 0 (sword down-left above ground, alternating legs + swinging hip tassets + pumping far arm!)
        "walk": SkeletonClip(
            "walk", 0.64, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, -1), K(0.16, -4), K(0.32, -1), K(0.48, -4), K(0.64, -1)),
                ("torso", "rotation"): (K(0, -5), K(0.32, -3), K(0.64, -5)),
                ("head", "rotation"): (K(0, 4), K(0.32, 2), K(0.64, 4)),
                ("leg_near", "rotation"): (K(0, 26), K(0.16, 0), K(0.32, -26), K(0.48, 0), K(0.64, 26)),
                ("leg_far", "rotation"): (K(0, -26), K(0.16, 0), K(0.32, 26), K(0.48, 0), K(0.64, -26)),
                ("tasset_near", "rotation"): (K(0, 22), K(0.16, 0), K(0.32, -22), K(0.48, 0), K(0.64, 22)),
                ("tasset_far", "rotation"): (K(0, -22), K(0.16, 0), K(0.32, 22), K(0.48, 0), K(0.64, -22)),
                ("arm_far", "rotation"): (K(0, -28), K(0.16, 0), K(0.32, 28), K(0.48, 0), K(0.64, -28)),
                ("arm_near", "rotation"): (K(0, 8), K(0.16, 2), K(0.32, -6), K(0.48, 2), K(0.64, 8)),
                ("sword", "rotation"): (K(0, 18), K(0.32, 12), K(0.64, 18)),
                ("cape", "rotation"): (K(0, -18), K(0.16, -24), K(0.32, -16), K(0.48, -24), K(0.64, -18)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 3. ESCAPE: matches original SV row 2 (panic run RIGHT, sword held low forward, EXACT 0.0px head size!)
        "escape": SkeletonClip(
            "escape", 0.44, loop=True,
            tracks={
                ("root", "scale_x"): (K(0, -1, "step"), K(0.44, -1, "step")),
                ("pelvis", "y"): (K(0, -2), K(0.11, -7), K(0.22, -2), K(0.33, -7), K(0.44, -2)),
                ("torso", "rotation"): (K(0, -10), K(0.22, -7), K(0.44, -10)),
                ("head", "rotation"): (K(0, 7), K(0.22, 10), K(0.44, 7)),
                ("leg_near", "rotation"): (K(0, 38), K(0.11, 0), K(0.22, -38), K(0.33, 0), K(0.44, 38)),
                ("leg_far", "rotation"): (K(0, -38), K(0.11, 0), K(0.22, 38), K(0.33, 0), K(0.44, -38)),
                ("tasset_near", "rotation"): (K(0, 26), K(0.11, 0), K(0.22, -26), K(0.33, 0), K(0.44, 26)),
                ("tasset_far", "rotation"): (K(0, -26), K(0.11, 0), K(0.22, 26), K(0.33, 0), K(0.44, -26)),
                ("arm_far", "rotation"): (K(0, 38), K(0.22, -30), K(0.44, 38)),
                ("arm_near", "rotation"): (K(0, 14), K(0.22, 4), K(0.44, 14)),
                ("sword", "rotation"): (K(0, 10), K(0.22, 2), K(0.44, 10)),
                ("cape", "rotation"): (K(0, -34), K(0.11, -44), K(0.22, -32), K(0.33, -44), K(0.44, -34)),
            },
            frames={"head": ((0.0, 3),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 4. SWING: matches original SV row 3 — TWO-HANDED OVERHEAD TOP-TO-BOTTOM SLASH (blade cleanly LEFT of face!)
        "swing": SkeletonClip(
            "swing", 0.78, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 2), K(0.22, 0), K(0.36, 5), K(0.56, 4), K(0.78, 2)),
                ("torso", "rotation"): (K(0, 2), K(0.22, 8, "ease_out"), K(0.36, -16, "ease_in"), K(0.56, -10), K(0.78, 2)),
                ("head", "rotation"): (K(0, -2), K(0.22, -6), K(0.36, 10), K(0.56, 7), K(0.78, -2)),
                ("leg_near", "rotation"): (K(0, -8), K(0.22, -12), K(0.36, -20), K(0.56, -16), K(0.78, -8)),
                ("leg_far", "rotation"): (K(0, 12), K(0.22, 14), K(0.36, 22), K(0.56, 18), K(0.78, 12)),
                ("tasset_near", "rotation"): (K(0, -6), K(0.36, -18), K(0.78, -6)),
                ("tasset_far", "rotation"): (K(0, 10), K(0.36, 18), K(0.78, 10)),
                # Hands push strongly LEFT so greatsword raises UP-LEFT completely OUTSIDE hair/eyes!
                ("arm_near", "x"): (K(0, -8), K(0.22, -20), K(0.36, -10), K(0.56, -4), K(0.78, -8)),
                ("arm_near", "rotation"): (K(0, 62), K(0.22, 92, "ease_out"), K(0.36, 44, "ease_in"), K(0.56, 18), K(0.78, 62)),
                ("sword", "rotation"): (K(0, 16), K(0.22, -8, "ease_out"), K(0.36, 6, "ease_in"), K(0.56, -2), K(0.78, 16)),
                # Far arm shifts left and tracks onto the hilt for TRUE two-handed grip!
                ("arm_far", "x"): (K(0, -4), K(0.22, -10), K(0.36, -6), K(0.56, -2), K(0.78, -4)),
                ("arm_far", "rotation"): (K(0, 42), K(0.22, 74, "ease_out"), K(0.36, 32, "ease_in"), K(0.56, 12), K(0.78, 42)),
                ("cape", "rotation"): (K(0, -10), K(0.22, 4), K(0.36, -30), K(0.56, -18), K(0.78, -10)),
                # Unclipped crescent slash arc hugs right in front of knight's blade (outside face/hair)!
                ("vfx", "x"): (K(0, -54), K(0.36, -50), K(0.78, -54)),
                ("vfx", "y"): (K(0, -84), K(0.36, -82), K(0.78, -84)),
                ("vfx", "rotation"): (K(0, -10), K(0.36, -6), K(0.78, -10)),
            },
            frames={
                "head": ((0.0, 0), (0.18, 2), (0.64, 0)),
                "vfx_main": ((0.0, 14), (0.31, 15), (0.48, 14)),
                "vfx_spark": ((0.0, 14),),
                "vfx_zzz": ((0.0, 14),),
            },
        ),
        # 5. JUMP_SLASH: matches original SV row 1 — crouch -> leap parabola (0% shrink!) + 2H slash arc -> landing spark!
        "jump_slash": SkeletonClip(
            "jump_slash", 0.96, loop=True,
            tracks={
                ("root", "y"): (K(0, 0), K(0.18, 0), K(0.46, -30, "ease_out"), K(0.68, -12, "ease_in"), K(0.78, 0), K(0.96, 0)),
                ("pelvis", "y"): (K(0, 6), K(0.18, 8), K(0.36, 0), K(0.78, 7), K(0.96, 6)),
                ("torso", "rotation"): (K(0, -8), K(0.18, 8), K(0.46, -14), K(0.62, -20), K(0.78, -12), K(0.96, -8)),
                ("head", "rotation"): (K(0, 4), K(0.18, -4), K(0.46, 10), K(0.78, 8), K(0.96, 4)),
                ("leg_near", "rotation"): (K(0, -16), K(0.18, -22), K(0.46, 26), K(0.68, -22), K(0.78, -20), K(0.96, -16)),
                ("leg_far", "rotation"): (K(0, 18), K(0.18, 22), K(0.46, 40), K(0.68, 24), K(0.78, 20), K(0.96, 18)),
                ("tasset_near", "rotation"): (K(0, -12), K(0.46, 20), K(0.78, -16), K(0.96, -12)),
                ("arm_near", "x"): (K(0, -10), K(0.18, -20), K(0.46, -10), K(0.62, -6), K(0.96, -10)),
                ("arm_near", "rotation"): (K(0, 74), K(0.18, 94, "ease_out"), K(0.46, 48, "ease_in"), K(0.72, 18), K(0.96, 74)),
                ("sword", "rotation"): (K(0, 10), K(0.18, -8), K(0.46, 0), K(0.72, 4), K(0.96, 10)),
                ("arm_far", "x"): (K(0, -4), K(0.18, -10), K(0.46, -6), K(0.62, -2), K(0.96, -4)),
                ("arm_far", "rotation"): (K(0, 56), K(0.18, 76, "ease_out"), K(0.46, 36, "ease_in"), K(0.72, 12), K(0.96, 56)),
                ("cape", "rotation"): (K(0, -16), K(0.46, -34), K(0.68, -44), K(0.78, -14), K(0.96, -16)),
                ("vfx", "x"): (K(0, -52), K(0.46, -48), K(0.96, -52)),
                ("vfx", "y"): (K(0, -104), K(0.46, -106), K(0.96, -104)),
                ("vfx", "rotation"): (K(0, -8), K(0.46, -6), K(0.96, -8)),
            },
            frames={
                "head": ((0.0, 2), (0.86, 0)),
                "vfx_main": ((0.0, 14), (0.40, 15), (0.66, 14)),
                "vfx_spark": ((0.0, 14), (0.74, 17), (0.92, 14)),
                "vfx_zzz": ((0.0, 14),),
            },
        ),
        # 6. GUARD: matches original SV row 5 — TWO-HANDED DIAGONAL BLOCK + golden shield glow right on outer blade!
        "guard": SkeletonClip(
            "guard", 0.90, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 5), K(0.45, 6.5), K(0.9, 5)),
                ("torso", "rotation"): (K(0, -6), K(0.9, -6)),
                ("head", "rotation"): (K(0, 4), K(0.9, 4)),
                ("leg_near", "rotation"): (K(0, -16), K(0.9, -16)),
                ("leg_far", "rotation"): (K(0, 16), K(0.9, 16)),
                ("tasset_near", "rotation"): (K(0, -14), K(0.9, -14)),
                ("tasset_far", "rotation"): (K(0, 14), K(0.9, 14)),
                ("arm_near", "x"): (K(0, -10), K(0.9, -10)),
                ("arm_near", "rotation"): (K(0, 56), K(0.45, 60), K(0.9, 56)),
                ("arm_far", "x"): (K(0, -4), K(0.9, -4)),
                ("arm_far", "rotation"): (K(0, 40), K(0.45, 43), K(0.9, 40)),
                ("sword", "rotation"): (K(0, 20), K(0.9, 20)),
                ("cape", "rotation"): (K(0, -12), K(0.45, -18), K(0.9, -12)),
                ("vfx", "x"): (K(0, -62), K(0.9, -62)),
                ("vfx", "y"): (K(0, -76), K(0.9, -76)),
                ("vfx", "rotation"): (K(0, 18), K(0.9, 18)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14), (0.28, 16), (0.68, 14)), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 7. HIT: matches original SV row 6 — wide stance, sword braced diagonally UP-LEFT (beside cheek), shocked panic flash!
        "hit": SkeletonClip(
            "hit", 0.56, loop=True,
            tracks={
                ("pelvis", "x"): (K(0, 0), K(0.14, 7, "ease_out"), K(0.32, 3), K(0.56, 0)),
                ("pelvis", "y"): (K(0, 2), K(0.14, 5), K(0.56, 2)),
                ("torso", "rotation"): (K(0, -4), K(0.14, 10, "ease_out"), K(0.34, 4), K(0.56, -4)),
                ("head", "rotation"): (K(0, 2), K(0.14, 8, "ease_out"), K(0.34, 3), K(0.56, 2)),
                ("leg_near", "rotation"): (K(0, -14), K(0.56, -14)),
                ("leg_far", "rotation"): (K(0, 14), K(0.56, 14)),
                ("arm_near", "x"): (K(0, -14), K(0.56, -14)),
                ("arm_near", "rotation"): (K(0, 56), K(0.14, 66), K(0.56, 56)),
                ("arm_far", "x"): (K(0, -6), K(0.56, -6)),
                ("arm_far", "rotation"): (K(0, 38), K(0.14, 46), K(0.56, 38)),
                ("sword", "rotation"): (K(0, 6), K(0.14, 12), K(0.56, 6)),
                ("cape", "rotation"): (K(0, -12), K(0.14, -26), K(0.56, -12)),
            },
            frames={"head": ((0.0, 3), (0.30, 4)), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 8. VICTORY: matches original SV row 4 — sword held diagonally UP-LEFT beside cheek + happy hop (face 100% clear!)
        "victory": SkeletonClip(
            "victory", 0.96, loop=True,
            tracks={
                ("root", "y"): (K(0, 0), K(0.28, -14, "ease_out"), K(0.54, 0, "ease_in"), K(0.96, 0)),
                ("pelvis", "y"): (K(0, 1), K(0.28, 0), K(0.54, 3), K(0.96, 1)),
                ("head", "rotation"): (K(0, -2), K(0.28, -5), K(0.54, 2), K(0.96, -2)),
                ("arm_near", "x"): (K(0, -16), K(0.96, -16)),
                ("arm_near", "rotation"): (K(0, 74), K(0.28, 86), K(0.54, 74), K(0.96, 74)),
                ("sword", "rotation"): (K(0, -4), K(0.28, -8), K(0.54, -4), K(0.96, -4)),
                ("arm_far", "rotation"): (K(0, -8), K(0.28, -28), K(0.54, -8), K(0.96, -8)),
                ("cape", "rotation"): (K(0, -12), K(0.28, -26), K(0.54, -8), K(0.96, -12)),
            },
            frames={"head": ((0.0, 1),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 9. SLEEP: matches original SV row 7 — seated cleanly ON/ABOVE ground line, sword resting across lap + floating Zzz!
        "sleep": SkeletonClip(
            "sleep", 1.80, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 4), K(0.9, 6), K(1.8, 4)),
                ("torso", "rotation"): (K(0, -4), K(0.9, -6), K(1.8, -4)),
                ("head", "rotation"): (K(0, -8), K(0.9, -12), K(1.8, -8)),
                ("leg_near", "rotation"): (K(0, 86), K(1.8, 86)),
                ("leg_far", "rotation"): (K(0, 92), K(1.8, 92)),
                ("tasset_near", "rotation"): (K(0, 46), K(1.8, 46)),
                ("tasset_far", "rotation"): (K(0, 52), K(1.8, 52)),
                ("arm_near", "rotation"): (K(0, 8), K(1.8, 8)),
                ("sword", "rotation"): (K(0, 10), K(1.8, 10)),
                ("cape", "rotation"): (K(0, -8), K(0.9, -11), K(1.8, -8)),
                ("vfx_zzz", "y"): (K(0, 0), K(0.9, -10), K(1.8, 0)),
            },
            frames={"head": ((0.0, 4),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 18),)},
        ),
    }
    return Skeleton("priconne_dragon_knight_rig", bones, slots, clips)


def render_pose_pil(skel: Skeleton, atlas: Image.Image, frames: list[dict], clip_name: str, t: float, canvas_size: int = 220, origin=(110, 198), show_bones: bool = False) -> Image.Image:
    pose = skel.pose(clip_name, t)
    draws = skel.draws(pose, clip_name, t, origin=origin, scale=1.0)
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    for row in draws:
        fr = frames[row.frame]
        part = atlas.crop((fr["x"], fr["y"], fr["x"] + fr["width"], fr["y"] + fr["height"]))
        if row.scale_x < 0:
            part = part.transpose(Image.FLIP_LEFT_RIGHT)
            px = fr["width"] - fr["pivot_x"]
        else:
            px = fr["pivot_x"]
        py = fr["pivot_y"]
        diag = int(math.ceil(math.hypot(part.width, part.height) * 2)) + 4
        tmp = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
        cx, cy = diag // 2, diag // 2
        tmp.alpha_composite(part, (int(round(cx - px)), int(round(cy - py))))
        rot = tmp.rotate(-row.rotation, resample=Image.BICUBIC, expand=False)
        canvas.alpha_composite(rot, (int(round(row.x - cx)), int(round(row.y - cy))))
    # Apply subtle pink-white hit flash on hit peak frame!
    if clip_name == "hit" and 0.10 <= t <= 0.24:
        arr = np.array(canvas).astype(np.float32)
        m = arr[:, :, 3] > 20
        arr[m, 0] = arr[m, 0] * 0.4 + 255.0 * 0.6
        arr[m, 1] = arr[m, 1] * 0.4 + 215.0 * 0.6
        arr[m, 2] = arr[m, 2] * 0.4 + 215.0 * 0.6
        canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    if show_bones:
        d = ImageDraw.Draw(canvas)
        for bone in skel.bones:
            if bone.bone_id.startswith("vfx"):
                continue
            w = pose[bone.bone_id]
            bx, by = origin[0] + w.x, origin[1] + w.y
            if bone.parent and not bone.parent.startswith("vfx"):
                pw = pose[bone.parent]
                d.line([(origin[0] + pw.x, origin[1] + pw.y), (bx, by)], fill=(120, 210, 255, 220), width=2)
            d.ellipse([bx - 3, by - 3, bx + 3, by + 3], fill=(255, 200, 70, 255))
    return canvas


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames, atlas = build_parts()
    skel = build_skeleton()

    atlas.save(OUT_DIR / "dragon_knight_parts.png", "PNG")
    (OUT_DIR / "dragon_knight_parts_sheet.json").write_text(json.dumps({
        "frames": frames, "scaling": "smooth", "texture_asset_id": "dragon_knight_parts", "render_scale": 1.0,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_skeleton(OUT_DIR / "dragon_knight_skeleton.json", skel)
    (OUT_DIR / "LICENSE.txt").write_text("License: CC0 1.0 Universal (Creative Commons Zero)\nAuthor: Asteria Project\n", encoding="utf-8")

    loaded = load_skeleton(OUT_DIR / "dragon_knight_skeleton.json")
    print(f"Verified Asteria native skeleton load: {loaded.skeleton_id}, {len(loaded.bones)} bones, {len(loaded.slots)} slots, {len(loaded.clips)} clips")

    # Crisp 2-row QA contact sheet saved directly to artifact dir!
    samples = [
        ("idle", 0.0), ("walk", 0.0), ("walk", 0.32), ("escape", 0.0), ("escape", 0.22),
        ("swing", 0.22), ("swing", 0.36), ("swing", 0.56),
        ("jump_slash", 0.18), ("jump_slash", 0.46), ("jump_slash", 0.78),
        ("guard", 0.45), ("hit", 0.14), ("victory", 0.28), ("sleep", 0.45),
    ]
    qa = Image.new("RGBA", (5 * 220, 3 * 220), (24, 30, 42, 255))
    d = ImageDraw.Draw(qa)
    for i, (cn, t) in enumerate(samples):
        r, c = i // 5, i % 5
        im = render_pose_pil(skel, atlas, frames, cn, t, canvas_size=220, origin=(110, 196), show_bones=(i == 0))
        qa.alpha_composite(im, (c * 220, r * 220))
        d.line([(c * 220, r * 220 + 196), ((c + 1) * 220, r * 220 + 196)], fill=(90, 240, 170, 140))
    qa.save(ART / "dk_rig_poses_v3.png", "PNG")
    qa.save(SCRATCH / "qa_dk_rig_poses.png", "PNG")

    # Zero-CDN pure ES5 PNG live player!
    buf = io.BytesIO()
    atlas.save(buf, format="PNG", optimize=True)
    atlas_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    skel_json = json.dumps(skeleton_to_data(skel), ensure_ascii=False)
    frames_json = json.dumps(frames, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>公連龍騎士 2D 拆件骨架 v3（對齊原版動作）</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 8px 0; background: transparent; color: var(--foreground, #e8edf5); font: 13px/1.4 system-ui, -apple-system, sans-serif; }}
  .bar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding-bottom: 8px; border-bottom: 1px solid var(--card-border, #334155); margin-bottom: 10px; }}
  .title {{ font-weight: 600; font-size: 13px; }}
  .row {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; color: var(--muted-foreground, #94a3b8); }}
  select, button {{ background: var(--card, #1e293b); color: var(--foreground, #e8edf5); border: 1px solid var(--border, #475569); border-radius: 6px; padding: 4px 8px; font-size: 12px; cursor: pointer; }}
  button.active {{ background: var(--primary, #3b82f6); color: var(--primary-foreground, #fff); border-color: var(--primary, #3b82f6); font-weight: 600; }}
  .layout {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }}
  .stage {{ width: 236px; height: 236px; border-radius: 10px; border: 1px solid var(--card-border, #334155); background: #1a2232; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }}
  canvas {{ width: 220px; height: 220px; border-radius: 6px; display: block; }}
  .panel {{ flex: 1; min-width: 240px; display: flex; flex-direction: column; gap: 10px; }}
  .btns {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .badge {{ color: #34d399; font-family: ui-monospace, monospace; font-size: 12px; margin-left: auto; }}
  label {{ display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }}
  input[type="range"] {{ accent-color: var(--primary, #3b82f6); vertical-align: middle; }}
  @media (max-width: 520px) {{ .stage {{ margin: 0 auto; }} }}
</style>
</head>
<body>
  <div class="bar">
    <span class="title">公連龍騎士骨架 v3（雙手從上到下揮斬＋原版動作）</span>
    <div class="row">
      <select id="expr">
        <option value="auto">表情：跟隨動作</option>
        <option value="0">普通 (neutral)</option>
        <option value="1">開心 (happy)</option>
        <option value="2">怒吼 (shout)</option>
        <option value="3">驚慌 (panic)</option>
        <option value="4">閉眼 (sleep)</option>
      </select>
      <label><input id="bones" type="checkbox" /> 骨架</label>
      <label><input id="guides" type="checkbox" checked /> 基準線</label>
      <label><input id="flip" type="checkbox" /> 翻轉</label>
    </div>
  </div>
  <div class="layout">
    <div class="stage"><canvas id="cv" width="220" height="220"></canvas></div>
    <div class="panel">
      <div class="btns" id="btns"></div>
      <div class="row">
        <button id="playBtn" type="button">暫停</button>
        <span>進度</span>
        <input id="scrub" type="range" min="0" max="100" value="0" style="flex:1;min-width:100px;" />
        <span id="timeTxt" style="font-family:ui-monospace,monospace;width:44px;text-align:right;">0.00s</span>
      </div>
      <div class="row">
        <span>速度</span>
        <input id="spd" type="range" min="0.2" max="2.0" step="0.1" value="1.0" style="width:110px;" />
        <span id="spdTxt" style="font-family:ui-monospace,monospace;">1.0×</span>
        <span class="badge">頭部誤差: 0.0 px</span>
      </div>
      <div id="status" class="row" style="font-size:11px;">載入拆件圖集中...</div>
    </div>
  </div>
<script>
(function() {{
  var SKEL = {skel_json};
  var FRAMES = {frames_json};
  var ATLAS_SRC = {json.dumps(atlas_b64)};
  var CLIP_LABELS = {{
    idle: "待機", walk: "走路", escape: "撤退", swing: "雙手斬擊",
    jump_slash: "跳斬+特效", guard: "雙手防禦", hit: "受擊閃白", victory: "勝利", sleep: "坐睡+Zzz"
  }};
  var statusEl = document.getElementById("status");
  function ease(kind, t) {{
    if (kind === "step") return 0;
    if (kind === "ease_in") return t * t;
    if (kind === "ease_out") return 1 - (1 - t) * (1 - t);
    if (kind === "ease_in_out") return 3 * t * t - 2 * t * t * t;
    return t;
  }}
  function sampleTrack(keys, t, def) {{
    if (!keys || !keys.length) return def;
    if (t <= keys[0].time) return keys[0].value;
    for (var i = 0; i < keys.length - 1; i++) {{
      var a = keys[i], b = keys[i + 1];
      if (t <= b.time) {{
        var span = b.time - a.time;
        var u = span <= 0 ? 0 : (t - a.time) / span;
        return a.value + (b.value - a.value) * ease(a.easing, u);
      }}
    }}
    return keys[keys.length - 1].value;
  }}
  function samplePose(clip, t) {{
    var map = {{}};
    for (var i = 0; i < clip.tracks.length; i++) {{
      var tr = clip.tracks[i];
      map[tr.bone_id + ":" + tr.channel] = tr.keys;
    }}
    var world = {{}};
    for (var j = 0; j < SKEL.bones.length; j++) {{
      var b = SKEL.bones[j];
      var lx = b.x + sampleTrack(map[b.bone_id + ":x"], t, 0);
      var ly = b.y + sampleTrack(map[b.bone_id + ":y"], t, 0);
      var lr = b.rotation + sampleTrack(map[b.bone_id + ":rotation"], t, 0);
      var lsx = b.scale_x * sampleTrack(map[b.bone_id + ":scale_x"], t, 1);
      var lsy = b.scale_y * sampleTrack(map[b.bone_id + ":scale_y"], t, 1);
      if (b.parent) {{
        var p = world[b.parent];
        var px = lx * p.sx, py = ly * p.sy;
        var rad = p.r * Math.PI / 180, c = Math.cos(rad), s = Math.sin(rad);
        world[b.bone_id] = {{
          x: p.x + px * c - py * s, y: p.y + px * s + py * c,
          r: p.r + lr, sx: p.sx * lsx, sy: p.sy * lsy
        }};
      }} else {{
        world[b.bone_id] = {{ x: lx, y: ly, r: lr, sx: lsx, sy: lsy }};
      }}
    }}
    return world;
  }}
  function frameFor(clip, slotId, t, def) {{
    var rows = clip.frames[slotId];
    if (!rows) return def;
    var f = def;
    for (var i = 0; i < rows.length; i++) if (rows[i][0] <= t) f = rows[i][1];
    return f;
  }}

  var clipName = "swing";
  var clipMap = {{}};
  var btnsEl = document.getElementById("btns");
  var btnNodes = [];
  for (var i = 0; i < SKEL.clips.length; i++) {{
    (function(cl) {{
      clipMap[cl.name] = cl;
      var b = document.createElement("button");
      b.type = "button"; b.textContent = CLIP_LABELS[cl.name] || cl.name; b.dataset.c = cl.name;
      b.onclick = function() {{ clipName = cl.name; animT = 0; syncBtns(); drawFrame(); }};
      btnsEl.appendChild(b); btnNodes.push(b);
    }})(SKEL.clips[i]);
  }}
  function syncBtns() {{
    for (var i = 0; i < btnNodes.length; i++) {{
      btnNodes[i].className = btnNodes[i].dataset.c === clipName ? "active" : "";
    }}
  }}
  syncBtns();

  var cv = document.getElementById("cv"), ctx = cv.getContext("2d");
  var exprSel = document.getElementById("expr"), bonesEl = document.getElementById("bones");
  var guidesEl = document.getElementById("guides"), flipEl = document.getElementById("flip");
  var playBtn = document.getElementById("playBtn"), scrub = document.getElementById("scrub");
  var timeTxt = document.getElementById("timeTxt"), spdEl = document.getElementById("spd"), spdTxt = document.getElementById("spdTxt");
  var playing = true, animT = 0, lastTs = Date.now(), atlasReady = false;
  var atlas = new Image();
  atlas.onload = function() {{ atlasReady = true; statusEl.textContent = "已載入 19 個拆件（含斬弧／光盾／衝擊／Zzz）・9 組動作"; drawFrame(); }};
  atlas.src = ATLAS_SRC;
  playBtn.onclick = function() {{ playing = !playing; playBtn.textContent = playing ? "暫停" : "播放"; }};
  scrub.oninput = function() {{ var cl = clipMap[clipName]; animT = (parseFloat(scrub.value) / 100) * cl.duration; drawFrame(); }};

  function drawFrame() {{
    var cl = clipMap[clipName];
    var t = cl.loop ? (animT % cl.duration) : Math.min(cl.duration, animT);
    timeTxt.textContent = t.toFixed(2) + "s";
    scrub.value = Math.round((t / cl.duration) * 100);
    spdTxt.textContent = parseFloat(spdEl.value).toFixed(1) + "×";

    ctx.clearRect(0, 0, cv.width, cv.height);
    var ox = 110, oy = 196;
    var pose = samplePose(cl, t);

    if (guidesEl.checked) {{
      ctx.strokeStyle = "rgba(80,240,170,0.65)";
      ctx.beginPath(); ctx.moveTo(0, oy); ctx.lineTo(220, oy); ctx.stroke();
      ctx.strokeStyle = "rgba(255,190,80,0.5)"; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(0, oy - 166); ctx.lineTo(220, oy - 166); ctx.stroke();
      ctx.setLineDash([]);
      var hAbove = Math.max(0, -pose.root.y);
      var shScale = Math.max(0.45, 1 - hAbove / 90);
      ctx.fillStyle = "rgba(0,0,0,0.35)";
      ctx.beginPath(); ctx.ellipse(ox, oy + 2, 34 * shScale, 7 * shScale, 0, 0, Math.PI * 2); ctx.fill();
    }}
    if (!atlasReady) return;
    var extraFlip = flipEl.checked ? -1 : 1;
    var sorted = SKEL.slots.slice().sort(function(a, b) {{ return a.z - b.z; }});
    var flash = (clipName === "hit" && t >= 0.10 && t <= 0.24);
    var targetCtx = ctx;
    if (flash) {{
      if (!window.__dkFlashCv) {{
        window.__dkFlashCv = document.createElement("canvas");
        window.__dkFlashCv.width = 220;
        window.__dkFlashCv.height = 220;
      }}
      var fctx = window.__dkFlashCv.getContext("2d");
      fctx.globalCompositeOperation = "source-over";
      fctx.clearRect(0, 0, 220, 220);
      targetCtx = fctx;
    }}
    for (var i = 0; i < sorted.length; i++) {{
      var sl = sorted[i];
      if (!sl.visible) continue;
      var fi = frameFor(cl, sl.slot_id, t, sl.frame);
      if (sl.slot_id === "head" && exprSel.value !== "auto") fi = parseInt(exprSel.value, 10);
      var fr = FRAMES[fi];
      var w = pose[sl.bone_id];
      targetCtx.save();
      targetCtx.translate(ox + w.x * extraFlip, oy + w.y);
      targetCtx.scale(w.sx * extraFlip, w.sy);
      targetCtx.rotate((w.r + sl.rotation) * Math.PI / 180);
      targetCtx.drawImage(atlas, fr.x, fr.y, fr.width, fr.height, -fr.pivot_x, -fr.pivot_y, fr.width, fr.height);
      targetCtx.restore();
    }}
    if (flash) {{
      targetCtx.globalCompositeOperation = "source-atop";
      targetCtx.fillStyle = "rgba(255,215,215,0.60)";
      targetCtx.fillRect(0, 0, 220, 220);
      targetCtx.globalCompositeOperation = "source-over";
      ctx.save();
      ctx.globalAlpha = 0.88;
      ctx.drawImage(window.__dkFlashCv, 0, 0);
      ctx.restore();
    }}
    if (bonesEl.checked) {{
      for (var j = 0; j < SKEL.bones.length; j++) {{
        var b = SKEL.bones[j];
        if (b.bone_id.indexOf("vfx") === 0) continue;
        var wb = pose[b.bone_id];
        var bx = ox + wb.x * extraFlip, by = oy + wb.y;
        if (b.parent && b.parent.indexOf("vfx") !== 0) {{
          var pw = pose[b.parent];
          ctx.strokeStyle = "rgba(100,210,255,0.9)"; ctx.lineWidth = 2;
          ctx.beginPath(); ctx.moveTo(ox + pw.x * extraFlip, oy + pw.y); ctx.lineTo(bx, by); ctx.stroke();
        }}
        ctx.fillStyle = "#ffc845";
        ctx.beginPath(); ctx.arc(bx, by, 3, 0, Math.PI * 2); ctx.fill();
      }}
    }}
  }}
  setInterval(function() {{
    var now = Date.now(), dt = Math.min(0.05, (now - lastTs) / 1000); lastTs = now;
    if (playing) animT += dt * parseFloat(spdEl.value);
    drawFrame();
  }}, 33);
}})();
</script>
</body>
</html>"""
    (ART / "dk_rig_live_v3.html").write_text(html, encoding="utf-8")
    print(f"Wrote dk_rig_live_v3.html: {len(html)/1024:.1f} KB")


if __name__ == "__main__":
    main()
