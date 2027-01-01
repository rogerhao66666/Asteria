#!/usr/bin/env python3
"""Build a native Asteria 2D Cutout Bone-Rig prototype for Asteria_Priconne_Dragon_Knight.

Produces:
- asset_library/characters/Asteria_Priconne_Dragon_Knight_Rig/
    - LICENSE.txt (CC0 1.0)
    - dragon_knight_parts.png (packed RGBA cutout parts atlas)
    - dragon_knight_parts_sheet.json (native pixel-pivot frame metadata)
    - dragon_knight_skeleton.json (schema: "asteria.skeleton", version: 1)

All animations use the exact same head, torso, limbs, hip tassets, cape, and sword PNG parts,
guaranteeing mathematically 0.0 px head-size and head-to-body ratio drift across every clip.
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
from PIL import Image, ImageDraw, ImageEnhance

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
    w, h = im.size
    arr = np.array(im)[:, :, 3] > 20
    # Find empty alpha valleys near expected row/col boundaries
    row_sum = arr.sum(axis=1)
    col_sum = arr.sum(axis=0)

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


def build_parts() -> tuple[list[dict], Image.Image]:
    """Extract, normalize to 1.9-head-tall SV working size (~172px total), and pack atlas."""
    ga = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_a_2x2"))), 2, 2)
    gb = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_b_2x3"))), 2, 3)
    gh = split_grid(flood_remove_white(Image.open(latest("dk_rig_heads_expr_2x2"))), 2, 2)

    # Canonical target dimensions inside ~192x192 SV character space (total height ~168px!)
    # Head: ~96px tall (exact 2.0-head-tall Princess Connect ratio with ~72px visible body+legs!)
    head_neutral = scale_to_height(ga[0][0], 96)
    hw, hh = head_neutral.size
    head_happy = gh[0][0].resize((hw, hh), Image.LANCZOS)
    head_shout = gh[0][1].resize((hw, hh), Image.LANCZOS)
    head_panic = gh[1][0].resize((hw, hh), Image.LANCZOS)
    head_sleep = gh[1][1].resize((hw, hh), Image.LANCZOS)

    torso = scale_to_height(ga[0][1], 50)
    cape = scale_to_height(ga[1][0], 68)
    sword = scale_to_width(ga[1][1], 92)

    # In sheet B: [0][0] = far arm (facing left), [0][1] = near arm (wing crest right),
    # [0][2] = crisp hip tasset, [1][0] = clean upright leg facing left!
    arm_far = tint_depth(scale_to_height(gb[0][0], 46), 0.84)
    arm_near = scale_to_height(gb[0][1], 48)
    leg_near = scale_to_height(gb[1][0], 42)
    leg_far = tint_depth(leg_near.copy(), 0.78)
    tasset_near = scale_to_height(gb[0][2], 22)
    tasset_far = tint_depth(tasset_near.copy(), 0.78)

    # Define parts with EXACT pixel pivots (px, py relative to part's top-left corner)
    raw_specs = [
        # (frame_idx, name, image, pivot_x_frac, pivot_y_frac)
        (0, "head_neutral", head_neutral, 0.52, 0.92),
        (1, "head_happy", head_happy, 0.52, 0.92),
        (2, "head_shout", head_shout, 0.52, 0.92),
        (3, "head_panic", head_panic, 0.52, 0.92),
        (4, "head_sleep", head_sleep, 0.52, 0.92),
        (5, "torso", torso, 0.50, 0.85),       # pivot at waist/pelvis joint
        (6, "cape", cape, 0.50, 0.12),         # pivot at top shoulder clasp
        (7, "sword", sword, 0.80, 0.50),       # pivot right on brown leather grip!
        (8, "arm_near", arm_near, 0.42, 0.24), # pivot at shoulder joint inside pauldron
        (9, "arm_far", arm_far, 0.58, 0.24),   # pivot at far shoulder joint
        (10, "leg_near", leg_near, 0.54, 0.14),# pivot at rounded hip cap
        (11, "leg_far", leg_far, 0.54, 0.14),  # pivot at far rounded hip cap
        (12, "tasset_near", tasset_near, 0.50, 0.15), # pivot at waist belt hinge
        (13, "tasset_far", tasset_far, 0.50, 0.15),   # pivot at waist belt hinge
    ]

    # Pack cleanly into rows on a 512x512 RGBA atlas with 4px padding
    atlas_w = 640
    pad = 6
    cx, cy, row_h = pad, pad, 0
    frames = []
    placed = []
    for fi, name, im, pxf, pyf in raw_specs:
        w, h = im.size
        if cx + w + pad > atlas_w:
            cx = pad
            cy += row_h + pad
            row_h = 0
        placed.append((im, cx, cy))
        frames.append({
            "name": name,
            "x": cx,
            "y": cy,
            "width": w,
            "height": h,
            "pivot_x": round(w * pxf, 2),
            "pivot_y": round(h * pyf, 2),
        })
        cx += w + pad
        row_h = max(row_h, h)
    atlas_h = cy + row_h + pad
    atlas = Image.new("RGBA", (atlas_w, atlas_h), (0, 0, 0, 0))
    for im, px, py in placed:
        atlas.alpha_composite(im, (px, py))
    return frames, atlas


def build_skeleton() -> Skeleton:
    # Coordinate system: origin (0, 0) = ground between feet! Y-down (Asteria native).
    # Rest pose (total height ~166px, head ~96px, boots bottom at y=0):
    bones = (
        Bone("root", "", x=0.0, y=0.0, rotation=0.0),
        Bone("pelvis", "root", x=0.0, y=-38.0, rotation=0.0),
        Bone("leg_far", "pelvis", x=-5.0, y=2.0, rotation=-4.0, length=36.0),
        Bone("leg_near", "pelvis", x=6.0, y=2.0, rotation=4.0, length=36.0),
        Bone("tasset_far", "pelvis", x=-8.0, y=-2.0, rotation=10.0, length=18.0),
        Bone("tasset_near", "pelvis", x=9.0, y=-1.0, rotation=-8.0, length=18.0),
        Bone("torso", "pelvis", x=0.0, y=0.0, rotation=0.0, length=38.0),
        Bone("cape", "torso", x=4.0, y=-34.0, rotation=-8.0, length=56.0),
        Bone("arm_far", "torso", x=-11.0, y=-30.0, rotation=18.0, length=30.0),
        Bone("neck", "torso", x=0.0, y=-36.0, rotation=0.0, length=8.0),
        Bone("head", "neck", x=0.0, y=-1.0, rotation=0.0, length=80.0),
        Bone("arm_near", "torso", x=10.0, y=-30.0, rotation=-18.0, length=30.0),
        Bone("sword", "arm_near", x=3.2, y=29.6, rotation=-20.0, length=74.0),
    )

    sheet_id = "dragon_knight_parts"
    slots = (
        Slot("cape", "cape", sheet_id, frame=6, z=-20),
        Slot("arm_far", "arm_far", sheet_id, frame=9, z=-15),
        Slot("leg_far", "leg_far", sheet_id, frame=11, z=-10),
        Slot("tasset_far", "tasset_far", sheet_id, frame=13, z=-5),
        Slot("leg_near", "leg_near", sheet_id, frame=10, z=0),
        Slot("torso", "torso", sheet_id, frame=5, z=10),
        Slot("tasset_near", "tasset_near", sheet_id, frame=12, z=15),
        Slot("head", "head", sheet_id, frame=0, z=20),
        Slot("sword", "sword", sheet_id, frame=7, z=25),
        Slot("arm_near", "arm_near", sheet_id, frame=8, z=30),
    )

    def K(t, v, e="ease_in_out"):
        return Key(float(t), float(v), e)

    clips = {
        # 1. IDLE: subtle breathing, cape sway, ZERO head drift
        "idle": SkeletonClip(
            "idle", 1.2, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 0), K(0.6, 2.5), K(1.2, 0)),
                ("torso", "rotation"): (K(0, 0), K(0.6, 1.8), K(1.2, 0)),
                ("head", "rotation"): (K(0, 0), K(0.6, -1.8), K(1.2, 0)),
                ("cape", "rotation"): (K(0, 0), K(0.6, -6), K(1.2, 0)),
                ("arm_near", "rotation"): (K(0, 0), K(0.6, -4), K(1.2, 0)),
                ("arm_far", "rotation"): (K(0, 0), K(0.6, 3), K(1.2, 0)),
                ("sword", "rotation"): (K(0, 0), K(0.6, 5), K(1.2, 0)),
            },
            frames={"head": ((0.0, 0),)},
        ),
        # 2. WALK: TRUE alternating 4-beat stride + swinging hip tassets!
        "walk": SkeletonClip(
            "walk", 0.64, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, -1), K(0.16, -4.5), K(0.32, -1), K(0.48, -4.5), K(0.64, -1)),
                ("torso", "rotation"): (K(0, -4), K(0.32, -2), K(0.64, -4)),
                ("head", "rotation"): (K(0, 3), K(0.32, 1), K(0.64, 3)),
                ("leg_near", "rotation"): (K(0, 26), K(0.16, 0), K(0.32, -28), K(0.48, 0), K(0.64, 26)),
                ("leg_far", "rotation"): (K(0, -28), K(0.16, 0), K(0.32, 26), K(0.48, 0), K(0.64, -28)),
                ("tasset_near", "rotation"): (K(0, 22), K(0.16, 0), K(0.32, -24), K(0.48, 0), K(0.64, 22)),
                ("tasset_far", "rotation"): (K(0, -22), K(0.16, 0), K(0.32, 20), K(0.48, 0), K(0.64, -22)),
                ("arm_far", "rotation"): (K(0, 28), K(0.16, 0), K(0.32, -26), K(0.48, 0), K(0.64, 28)),
                ("arm_near", "rotation"): (K(0, -12), K(0.16, 4), K(0.32, 14), K(0.48, 4), K(0.64, -12)),
                ("sword", "rotation"): (K(0, 8), K(0.32, -4), K(0.64, 8)),
                ("cape", "rotation"): (K(0, -18), K(0.16, -24), K(0.32, -16), K(0.48, -24), K(0.64, -18)),
            },
            frames={"head": ((0.0, 0),)},
        ),
        # 3. ESCAPE: EXACT SAME 0.0 px HEAD SIZE (mirrored facing right via root.scale_x=-1!) + panic sweat!
        "escape": SkeletonClip(
            "escape", 0.44, loop=True,
            tracks={
                ("root", "scale_x"): (K(0, -1, "step"), K(0.44, -1, "step")),
                ("pelvis", "y"): (K(0, -1), K(0.11, -7), K(0.22, -1), K(0.33, -7), K(0.44, -1)),
                ("torso", "rotation"): (K(0, -10), K(0.22, -7), K(0.44, -10)),
                ("head", "rotation"): (K(0, 6), K(0.22, 10), K(0.44, 6)),
                ("leg_near", "rotation"): (K(0, 42), K(0.11, 0), K(0.22, -42), K(0.33, 0), K(0.44, 42)),
                ("leg_far", "rotation"): (K(0, -42), K(0.11, 0), K(0.22, 42), K(0.33, 0), K(0.44, -42)),
                ("tasset_near", "rotation"): (K(0, 30), K(0.11, 0), K(0.22, -28), K(0.33, 0), K(0.44, 30)),
                ("tasset_far", "rotation"): (K(0, -28), K(0.11, 0), K(0.22, 28), K(0.33, 0), K(0.44, -28)),
                ("arm_far", "rotation"): (K(0, -42), K(0.22, 34), K(0.44, -42)),
                ("arm_near", "rotation"): (K(0, 22), K(0.22, -12), K(0.44, 22)),
                ("sword", "rotation"): (K(0, -6), K(0.22, 10), K(0.44, -6)),
                ("cape", "rotation"): (K(0, -34), K(0.11, -44), K(0.22, -32), K(0.33, -44), K(0.44, -34)),
            },
            frames={"head": ((0.0, 3),)},
        ),
        # 4. SWING: raise HIGH behind shoulder (-CCW) -> fast slash forward-left (+CW)! Face stays 100% clear!
        "swing": SkeletonClip(
            "swing", 0.72, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 0), K(0.20, 1), K(0.34, 4), K(0.54, 2), K(0.72, 0)),
                ("torso", "rotation"): (K(0, 0), K(0.20, 12, "ease_out"), K(0.34, -18, "ease_in"), K(0.54, -10), K(0.72, 0)),
                ("head", "rotation"): (K(0, 0), K(0.20, -8), K(0.34, 10), K(0.72, 0)),
                ("leg_near", "rotation"): (K(0, 4), K(0.20, 10), K(0.34, -16), K(0.72, 4)),
                ("leg_far", "rotation"): (K(0, -4), K(0.20, -10), K(0.34, 18), K(0.72, -4)),
                ("tasset_near", "rotation"): (K(0, 0), K(0.34, -14), K(0.72, 0)),
                ("arm_near", "rotation"): (K(0, 0), K(0.20, -118, "ease_out"), K(0.34, 52, "ease_in"), K(0.54, 34), K(0.72, 0)),
                ("sword", "rotation"): (K(0, 0), K(0.20, -28, "ease_out"), K(0.34, 18, "ease_in"), K(0.54, 10), K(0.72, 0)),
                ("arm_far", "rotation"): (K(0, 0), K(0.20, 26), K(0.34, -22), K(0.72, 0)),
                ("cape", "rotation"): (K(0, 0), K(0.20, 6), K(0.34, -32), K(0.72, 0)),
            },
            frames={"head": ((0.0, 0), (0.16, 2), (0.58, 0))},
        ),
        # 5. JUMP_SLASH: Engine-driven root.y parabola (-28px fits canvas!) — CHARACTER NEVER SHRINKS!
        "jump_slash": SkeletonClip(
            "jump_slash", 0.90, loop=True,
            tracks={
                ("root", "y"): (K(0, 0), K(0.14, 0), K(0.38, -28, "ease_out"), K(0.60, -12, "ease_in"), K(0.74, 0), K(0.90, 0)),
                ("pelvis", "y"): (K(0, 0), K(0.14, 5), K(0.30, 0), K(0.74, 5), K(0.90, 0)),
                ("torso", "rotation"): (K(0, 0), K(0.14, -10), K(0.38, 12), K(0.58, -18), K(0.74, -8), K(0.90, 0)),
                ("head", "rotation"): (K(0, 0), K(0.14, 6), K(0.38, -8), K(0.58, 12), K(0.90, 0)),
                ("leg_near", "rotation"): (K(0, 0), K(0.14, -18), K(0.38, 28), K(0.58, -20), K(0.74, -16), K(0.90, 0)),
                ("leg_far", "rotation"): (K(0, 0), K(0.14, 14), K(0.38, 42), K(0.58, 24), K(0.74, 12), K(0.90, 0)),
                ("tasset_near", "rotation"): (K(0, 0), K(0.38, 22), K(0.58, -16), K(0.90, 0)),
                ("arm_near", "rotation"): (K(0, 0), K(0.14, 24), K(0.38, -126), K(0.58, 56), K(0.74, 30), K(0.90, 0)),
                ("sword", "rotation"): (K(0, 0), K(0.38, -30), K(0.58, 22), K(0.90, 0)),
                ("cape", "rotation"): (K(0, 0), K(0.38, -30), K(0.58, -42), K(0.74, -10), K(0.90, 0)),
            },
            frames={"head": ((0.0, 0), (0.20, 2), (0.78, 0))},
        ),
        # 6. GUARD: braced crouch + raised sword vertical shield in front
        "guard": SkeletonClip(
            "guard", 0.80, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 4), K(0.4, 5.5), K(0.8, 4)),
                ("torso", "rotation"): (K(0, -6), K(0.8, -6)),
                ("head", "rotation"): (K(0, 4), K(0.8, 4)),
                ("leg_near", "rotation"): (K(0, -14), K(0.8, -14)),
                ("leg_far", "rotation"): (K(0, 14), K(0.8, 14)),
                ("tasset_near", "rotation"): (K(0, -12), K(0.8, -12)),
                ("arm_near", "rotation"): (K(0, 48), K(0.4, 52), K(0.8, 48)),
                ("sword", "rotation"): (K(0, 62), K(0.8, 62)),
                ("cape", "rotation"): (K(0, -12), K(0.4, -18), K(0.8, -12)),
            },
            frames={"head": ((0.0, 2),)},
        ),
        # 7. HIT: feet planted, lean BACK recoil + closed wince head
        "hit": SkeletonClip(
            "hit", 0.56, loop=True,
            tracks={
                ("pelvis", "x"): (K(0, 0), K(0.12, 6, "ease_out"), K(0.32, 3), K(0.56, 0)),
                ("torso", "rotation"): (K(0, 0), K(0.14, 18, "ease_out"), K(0.34, 8), K(0.56, 0)),
                ("head", "rotation"): (K(0, 0), K(0.14, 14, "ease_out"), K(0.34, 6), K(0.56, 0)),
                ("arm_near", "rotation"): (K(0, 0), K(0.14, -28), K(0.56, 0)),
                ("arm_far", "rotation"): (K(0, 0), K(0.14, -22), K(0.56, 0)),
                ("cape", "rotation"): (K(0, 0), K(0.14, -28), K(0.56, 0)),
            },
            frames={"head": ((0.0, 4), (0.38, 0))},
        ),
        # 8. VICTORY: joyful hop + sword raised high beside shoulder (-CCW) + happy face 100% clear!
        "victory": SkeletonClip(
            "victory", 0.90, loop=True,
            tracks={
                ("root", "y"): (K(0, 0), K(0.25, -14, "ease_out"), K(0.50, 0, "ease_in"), K(0.90, 0)),
                ("pelvis", "y"): (K(0, 2), K(0.25, 0), K(0.50, 3), K(0.90, 2)),
                ("head", "rotation"): (K(0, 0), K(0.25, -5), K(0.50, 2), K(0.90, 0)),
                ("arm_near", "rotation"): (K(0, -118), K(0.25, -134), K(0.50, -118), K(0.90, -118)),
                ("sword", "rotation"): (K(0, -24), K(0.25, -30), K(0.90, -24)),
                ("arm_far", "rotation"): (K(0, -18), K(0.25, -42), K(0.90, -18)),
                ("cape", "rotation"): (K(0, -12), K(0.25, -28), K(0.50, -8), K(0.90, -12)),
            },
            frames={"head": ((0.0, 1),)},
        ),
        # 9. SLEEP: relaxed crouch staying cleanly ON ground line + sleeping smile head
        "sleep": SkeletonClip(
            "sleep", 1.80, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 4), K(0.9, 6), K(1.8, 4)),
                ("torso", "rotation"): (K(0, -12), K(0.9, -15), K(1.8, -12)),
                ("head", "rotation"): (K(0, -14), K(0.9, -18), K(1.8, -14)),
                ("leg_near", "rotation"): (K(0, -28), K(1.8, -28)),
                ("leg_far", "rotation"): (K(0, 26), K(1.8, 26)),
                ("tasset_near", "rotation"): (K(0, -20), K(1.8, -20)),
                ("arm_near", "rotation"): (K(0, -8), K(1.8, -8)),
                ("sword", "rotation"): (K(0, 10), K(1.8, 10)),
                ("cape", "rotation"): (K(0, -6), K(0.9, -10), K(1.8, -6)),
            },
            frames={"head": ((0.0, 4),)},
        ),
    }
    return Skeleton("priconne_dragon_knight_rig", bones, slots, clips)


def render_pose_pil(skel: Skeleton, atlas: Image.Image, frames: list[dict], clip_name: str, t: float, canvas_size: int = 240, origin=(120, 200), show_bones: bool = False) -> Image.Image:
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
        sx, sy = abs(row.scale_x), abs(row.scale_y)
        if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3:
            part = part.resize((max(1, int(round(part.width * sx))), max(1, int(round(part.height * sy)))), Image.LANCZOS)
            px *= sx
            py *= sy
        # Put part pivot at center of a temp square, rotate around center, then paste onto canvas
        diag = int(math.ceil(math.hypot(part.width, part.height) * 2)) + 4
        tmp = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
        cx, cy = diag // 2, diag // 2
        tmp.alpha_composite(part, (int(round(cx - px)), int(round(cy - py))))
        # PIL rotate is CCW positive; screen Y-down rotation is CW positive -> negate!
        rot = tmp.rotate(-row.rotation, resample=Image.BICUBIC, expand=False)
        canvas.alpha_composite(rot, (int(round(row.x - cx)), int(round(row.y - cy))))
    if show_bones:
        d = ImageDraw.Draw(canvas)
        for bone in skel.bones:
            w = pose[bone.bone_id]
            bx, by = origin[0] + w.x, origin[1] + w.y
            if bone.parent:
                pw = pose[bone.parent]
                d.line([(origin[0] + pw.x, origin[1] + pw.y), (bx, by)], fill=(120, 210, 255, 220), width=2)
            d.ellipse([bx - 3, by - 3, bx + 3, by + 3], fill=(255, 200, 70, 255))
    return canvas


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames, atlas = build_parts()
    skel = build_skeleton()

    atlas_path = OUT_DIR / "dragon_knight_parts.png"
    sheet_path = OUT_DIR / "dragon_knight_parts_sheet.json"
    skel_path = OUT_DIR / "dragon_knight_skeleton.json"
    lic_path = OUT_DIR / "LICENSE.txt"

    atlas.save(atlas_path, "PNG")
    sheet_path.write_text(json.dumps({
        "frames": frames,
        "scaling": "smooth",
        "texture_asset_id": "dragon_knight_parts",
        "render_scale": 1.0,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_skeleton(skel_path, skel)
    lic_path.write_text("License: CC0 1.0 Universal (Creative Commons Zero)\nAuthor: Asteria Project\n", encoding="utf-8")

    # Verify round-trip through Asteria's REAL native loader!
    loaded = load_skeleton(skel_path)
    assert len(loaded.bones) == len(skel.bones)
    assert len(loaded.clips) == 9
    print(f"Verified Asteria native skeleton load: {loaded.skeleton_id}, {len(loaded.bones)} bones, {len(loaded.slots)} slots, {len(loaded.clips)} clips")

    # Build static QA strip across all 9 animations (2 key moments per clip)
    samples = [
        ("idle", 0.0), ("walk", 0.0), ("walk", 0.32), ("escape", 0.0), ("escape", 0.22),
        ("swing", 0.20), ("swing", 0.34), ("jump_slash", 0.38), ("jump_slash", 0.58),
        ("guard", 0.0), ("hit", 0.14), ("victory", 0.25), ("sleep", 0.0),
    ]
    qa = Image.new("RGBA", (220 * len(samples), 240), (26, 32, 44, 255))
    d = ImageDraw.Draw(qa)
    for i, (cn, t) in enumerate(samples):
        im = render_pose_pil(skel, atlas, frames, cn, t, canvas_size=220, origin=(110, 200), show_bones=(i in (0, 2)))
        qa.alpha_composite(im, (i * 220, 0))
        d.line([(i * 220, 200), ((i + 1) * 220, 200)], fill=(90, 240, 170, 140))
    qa.save(SCRATCH / "qa_dk_rig_poses.png", "PNG")
    print("Saved qa_dk_rig_poses.png")

    # Build Interactive Live Bone Player HTML (uses REAL exported Asteria skeleton JSON!)
    buf = io.BytesIO()
    atlas.save(buf, format="WEBP", quality=90, method=6)
    atlas_b64 = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
    skel_data_json = json.dumps(skeleton_to_data(skel), ensure_ascii=False)
    frames_json = json.dumps(frames, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
</head>
<body class="bg-transparent text-[var(--foreground)] antialiased p-0 m-0">
  <div class="py-2 space-y-2 min-w-0">
    <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--card-border)] text-xs">
      <div class="flex flex-wrap items-center gap-2">
        <span class="font-medium">2D 拆件骨架原型（<code>asteria.skeleton v1</code>）</span>
        <select id="clip" class="rounded border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] px-2 py-0.5 text-xs"></select>
        <select id="expr" class="rounded border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] px-2 py-0.5 text-xs">
          <option value="auto">表情：跟隨動作</option>
          <option value="0">普通 (neutral)</option>
          <option value="1">開心 (happy)</option>
          <option value="2">怒吼 (shout)</option>
          <option value="3">驚慌 (panic)</option>
          <option value="4">閉眼 (sleep)</option>
        </select>
      </div>
      <div class="flex flex-wrap items-center gap-2.5 text-[var(--muted-foreground)]">
        <label class="flex items-center gap-1 cursor-pointer"><input id="bones" type="checkbox" class="accent-[var(--primary)]" /> 骨架</label>
        <label class="flex items-center gap-1 cursor-pointer"><input id="guides" type="checkbox" checked class="accent-[var(--primary)]" /> 頭頂/地面線</label>
        <label class="flex items-center gap-1 cursor-pointer"><input id="flip" type="checkbox" class="accent-[var(--primary)]" /> 翻轉</label>
      </div>
    </div>

    <div class="grid grid-cols-1 sm:grid-cols-[240px_1fr] gap-3 items-center">
      <div class="rounded-xl border border-[var(--card-border)] bg-[var(--card)] flex items-center justify-center p-1">
        <canvas id="cv" width="220" height="220" class="rounded bg-black/20"></canvas>
      </div>
      <div class="space-y-2.5 text-xs min-w-0">
        <div class="flex flex-wrap gap-1.5" id="btns"></div>
        <div class="flex items-center gap-2 text-[var(--muted-foreground)]">
          <button id="playBtn" class="px-2 py-0.5 rounded border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]">暫停</button>
          <span>進度</span>
          <input id="scrub" type="range" min="0" max="100" value="0" class="flex-1 accent-[var(--primary)]" />
          <span id="timeTxt" class="font-mono tabular-nums w-12 text-right">0.00s</span>
        </div>
        <div class="flex items-center gap-2 text-[var(--muted-foreground)]">
          <span>速度</span>
          <input id="spd" type="range" min="0.2" max="2.0" step="0.1" value="1.0" class="w-28 accent-[var(--primary)]" />
          <span id="spdTxt" class="font-mono tabular-nums text-[var(--foreground)]">1.0×</span>
          <span class="ml-auto font-mono text-[var(--success)]">頭部尺寸誤差: 0.0 px</span>
        </div>
      </div>
    </div>
  </div>
<script>
const SKEL = {skel_data_json};
const FRAMES = {frames_json};
const ATLAS_SRC = {json.dumps(atlas_b64)};
const CLIP_LABELS = {{
  idle: "待機", walk: "走路 (護腿擺動)", escape: "撤退 (同頭)", swing: "揮斬",
  jump_slash: "跳斬 (引擎拋物線)", guard: "防禦", hit: "受擊", victory: "勝利", sleep: "睡眠"
}};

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
  for (let i = 0; i < keys.length - 1; i++) {{
    const a = keys[i], b = keys[i + 1];
    if (t <= b.time) {{
      const span = b.time - a.time;
      const u = span <= 0 ? 0 : (t - a.time) / span;
      return a.value + (b.value - a.value) * ease(a.easing, u);
    }}
  }}
  return keys[keys.length - 1].value;
}}
function samplePose(clip, t) {{
  const map = new Map();
  for (const tr of clip.tracks) map.set(tr.bone_id + ":" + tr.channel, tr.keys);
  const world = {{}};
  for (const b of SKEL.bones) {{
    const lx = b.x + sampleTrack(map.get(b.bone_id + ":x"), t, 0);
    const ly = b.y + sampleTrack(map.get(b.bone_id + ":y"), t, 0);
    const lr = b.rotation + sampleTrack(map.get(b.bone_id + ":rotation"), t, 0);
    const lsx = b.scale_x * sampleTrack(map.get(b.bone_id + ":scale_x"), t, 1);
    const lsy = b.scale_y * sampleTrack(map.get(b.bone_id + ":scale_y"), t, 1);
    if (b.parent) {{
      const p = world[b.parent];
      const px = lx * p.sx, py = ly * p.sy;
      const rad = p.r * Math.PI / 180, c = Math.cos(rad), s = Math.sin(rad);
      world[b.bone_id] = {{
        x: p.x + px * c - py * s,
        y: p.y + px * s + py * c,
        r: p.r + lr,
        sx: p.sx * lsx,
        sy: p.sy * lsy,
      }};
    }} else {{
      world[b.bone_id] = {{ x: lx, y: ly, r: lr, sx: lsx, sy: lsy }};
    }}
  }}
  return world;
}}
function frameFor(clip, slotId, t, def) {{
  const rows = clip.frames[slotId];
  if (!rows) return def;
  let f = def;
  for (const [when, val] of rows) if (when <= t) f = val;
  return f;
}}

const clipSel = document.getElementById("clip");
const btns = document.getElementById("btns");
const clipMap = {{}};
for (const cl of SKEL.clips) {{
  clipMap[cl.name] = cl;
  const o = document.createElement("option"); o.value = cl.name; o.textContent = CLIP_LABELS[cl.name] || cl.name;
  clipSel.appendChild(o);
  const b = document.createElement("button");
  b.textContent = CLIP_LABELS[cl.name] || cl.name;
  b.dataset.c = cl.name;
  b.className = "cb px-2 py-1 rounded border text-[11px] border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] cursor-pointer";
  b.onclick = () => {{ clipSel.value = cl.name; syncBtns(); animT = 0; }};
  btns.appendChild(b);
}}
clipSel.value = "walk";
function syncBtns() {{
  document.querySelectorAll(".cb").forEach(b => {{
    if (b.dataset.c === clipSel.value) {{
      b.className = "cb px-2 py-1 rounded border text-[11px] border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)] font-medium cursor-pointer";
    }} else {{
      b.className = "cb px-2 py-1 rounded border text-[11px] border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] cursor-pointer";
    }}
  }});
}}
syncBtns();
clipSel.onchange = () => {{ syncBtns(); animT = 0; }};

const cv = document.getElementById("cv"), ctx = cv.getContext("2d");
const atlas = new Image(); atlas.src = ATLAS_SRC;
const exprSel = document.getElementById("expr");
const bonesEl = document.getElementById("bones");
const guidesEl = document.getElementById("guides");
const flipEl = document.getElementById("flip");
const playBtn = document.getElementById("playBtn");
const scrub = document.getElementById("scrub");
const timeTxt = document.getElementById("timeTxt");
const spdEl = document.getElementById("spd");
const spdTxt = document.getElementById("spdTxt");

let playing = true, animT = 0, lastTs = performance.now();
playBtn.onclick = () => {{ playing = !playing; playBtn.textContent = playing ? "暫停" : "播放"; }};
scrub.oninput = () => {{
  const cl = clipMap[clipSel.value];
  animT = (parseFloat(scrub.value) / 100) * cl.duration;
  drawFrame();
}};

function drawFrame() {{
  const cl = clipMap[clipSel.value];
  const t = cl.loop ? (animT % cl.duration) : Math.min(cl.duration, animT);
  timeTxt.textContent = t.toFixed(2) + "s";
  scrub.value = Math.round((t / cl.duration) * 100);
  spdTxt.textContent = parseFloat(spdEl.value).toFixed(1) + "×";

  ctx.clearRect(0, 0, cv.width, cv.height);
  const ox = 110, oy = 198;

  if (guidesEl.checked) {{
    // Ground line & idle head-top reference line (y=36) so user sees 0.0px drift!
    ctx.strokeStyle = "rgba(80,240,170,0.6)";
    ctx.beginPath(); ctx.moveTo(0, oy); ctx.lineTo(220, oy); ctx.stroke();
    ctx.strokeStyle = "rgba(255,190,80,0.5)";
    ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(0, oy - 166); ctx.lineTo(220, oy - 166); ctx.stroke();
    ctx.setLineDash([]);
    // Soft ground shadow (stays on ground even during jump_slash parabola!)
    const pose0 = samplePose(cl, t);
    const heightAbove = Math.max(0, -pose0.root.y);
    const shScale = Math.max(0.45, 1 - heightAbove / 90);
    ctx.fillStyle = "rgba(0,0,0,0.32)";
    ctx.beginPath(); ctx.ellipse(ox, oy + 2, 34 * shScale, 7 * shScale, 0, 0, Math.PI * 2); ctx.fill();
  }}

  if (!atlas.complete) return;
  const pose = samplePose(cl, t);
  const extraFlip = flipEl.checked ? -1 : 1;

  const sorted = [...SKEL.slots].sort((a, b) => a.z - b.z);
  for (const sl of sorted) {{
    if (!sl.visible) continue;
    let fi = frameFor(cl, sl.slot_id, t, sl.frame);
    if (sl.slot_id === "head" && exprSel.value !== "auto") fi = parseInt(exprSel.value, 10);
    const fr = FRAMES[fi];
    const w = pose[sl.bone_id];
    ctx.save();
    ctx.translate(ox + w.x * extraFlip, oy + w.y);
    ctx.scale(w.sx * extraFlip, w.sy);
    ctx.rotate((w.r + sl.rotation) * Math.PI / 180);
    ctx.drawImage(atlas, fr.x, fr.y, fr.width, fr.height, -fr.pivot_x, -fr.pivot_y, fr.width, fr.height);
    ctx.restore();
  }}

  if (bonesEl.checked) {{
    for (const b of SKEL.bones) {{
      const w = pose[b.bone_id];
      const bx = ox + w.x * extraFlip, by = oy + w.y;
      if (b.parent) {{
        const p = pose[b.parent];
        ctx.strokeStyle = "rgba(100,210,255,0.9)"; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(ox + p.x * extraFlip, oy + p.y); ctx.lineTo(bx, by); ctx.stroke();
      }}
      ctx.fillStyle = "#ffc845";
      ctx.beginPath(); ctx.arc(bx, by, 3, 0, Math.PI * 2); ctx.fill();
    }}
  }}
}}

function loop(ts) {{
  const dt = Math.min(0.05, (ts - lastTs) / 1000); lastTs = ts;
  if (playing) animT += dt * parseFloat(spdEl.value);
  drawFrame();
  requestAnimationFrame(loop);
}}
atlas.onload = drawFrame;
requestAnimationFrame(loop);
</script>
</body>
</html>"""

    html_path = ART / "dk_cutout_rig_prototype.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"Wrote {html_path.name}: {len(html)/1024:.1f} KB")


if __name__ == "__main__":
    main()
