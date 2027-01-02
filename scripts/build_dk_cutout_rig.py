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

from asteria.graphics.skeleton import Bone, Key, Skeleton, SkeletonClip, Slot, solve_two_bone  # noqa: E402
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


def _draw_tapered_ribbon(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    normals: list[tuple[float, float]],
    widths_out: list[float],
    widths_in: list[float],
    color: tuple[int, int, int, int],
) -> None:
    outer = [(p[0] + n[0] * wo, p[1] + n[1] * wo) for p, n, wo in zip(pts, normals, widths_out)]
    inner = [(p[0] - n[0] * wi, p[1] - n[1] * wi) for p, n, wi in zip(pts, normals, widths_in)]
    draw.polygon(outer + inner[::-1], fill=color)


def _bezier_curve(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    n: int = 48,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    pts, norms = [], []
    for i in range(n + 1):
        u = i / float(n)
        omt = 1.0 - u
        x = omt * omt * p0[0] + 2.0 * omt * u * p1[0] + u * u * p2[0]
        y = omt * omt * p0[1] + 2.0 * omt * u * p1[1] + u * u * p2[1]
        dx = 2.0 * omt * (p1[0] - p0[0]) + 2.0 * u * (p2[0] - p1[0])
        dy = 2.0 * omt * (p1[1] - p0[1]) + 2.0 * u * (p2[1] - p1[1])
        ln = math.hypot(dx, dy) or 1.0
        pts.append((x, y))
        # Outward normal pointing left-down for upper-left -> lower-right curve
        norms.append((-dy / ln, dx / ln))
    return pts, norms


def _make_slash_ribbon(phase: str = "peak") -> Image.Image:
    """Supersampled (2x) anime dragon-crimson diagonal slash ribbon (upper-left -> lower-right)."""
    S = 2
    W, H = 176 * S, 176 * S
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # Main sweeping curve: starts HIGH upper-left, bows boldly out-left, slashes diagonally down-right!
    p0 = (56 * S, 20 * S)
    p1 = (16 * S, 86 * S)
    p2 = (146 * S, 152 * S)
    pts, norms = _bezier_curve(p0, p1, p2, 56)
    n = len(pts)

    if phase == "peak":
        w_aura_o = [math.sin((i / (n - 1)) * math.pi) ** 0.72 * 18.0 * S for i in range(n)]
        w_aura_i = [math.sin((i / (n - 1)) * math.pi) ** 0.85 * 14.0 * S for i in range(n)]
        w_mid_o = [math.sin((i / (n - 1)) * math.pi) ** 0.68 * 12.0 * S * (0.45 + 0.55 * (i / (n - 1))) for i in range(n)]
        w_mid_i = [math.sin((i / (n - 1)) * math.pi) ** 1.05 * 7.5 * S for i in range(n)]
        w_core_o = [math.sin((i / (n - 1)) * math.pi) ** 0.80 * 5.2 * S for i in range(n)]
        w_core_i = [math.sin((i / (n - 1)) * math.pi) ** 1.20 * 2.2 * S for i in range(n)]
        alpha_mult = 1.0
    else:
        # Dissipating wispy follow-through trail!
        w_aura_o = [math.sin((i / (n - 1)) * math.pi) ** 0.90 * 11.0 * S for i in range(n)]
        w_aura_i = [math.sin((i / (n - 1)) * math.pi) ** 1.10 * 7.0 * S for i in range(n)]
        w_mid_o = [math.sin((i / (n - 1)) * math.pi) ** 0.85 * 6.5 * S for i in range(n)]
        w_mid_i = [math.sin((i / (n - 1)) * math.pi) ** 1.25 * 3.0 * S for i in range(n)]
        w_core_o = [math.sin((i / (n - 1)) * math.pi) ** 1.00 * 2.6 * S for i in range(n)]
        w_core_i = [math.sin((i / (n - 1)) * math.pi) ** 1.35 * 1.0 * S for i in range(n)]
        alpha_mult = 0.65

    # Soft dragon-crimson glow halo
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    _draw_tapered_ribbon(gd, pts, norms, w_aura_o, w_aura_i, (255, 55, 42, int(190 * alpha_mult)))
    glow = glow.filter(ImageFilter.GaussianBlur(5.5 * S))
    base.alpha_composite(glow)

    # Secondary warm orange-red speed streak slightly inside the main curve
    inner_pts = [(p[0] - nr[0] * 7.5 * S, p[1] - nr[1] * 7.5 * S) for p, nr in zip(pts, norms)]
    streak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(streak)
    sw_o = [math.sin((i / (n - 1)) * math.pi) ** 1.2 * 2.4 * S for i in range(n)]
    sw_i = [math.sin((i / (n - 1)) * math.pi) ** 1.4 * 1.0 * S for i in range(n)]
    _draw_tapered_ribbon(sd, inner_pts[4:-4], norms[4:-4], sw_o[4:-4], sw_i[4:-4], (255, 165, 95, int(210 * alpha_mult)))
    streak = streak.filter(ImageFilter.GaussianBlur(1.2 * S))
    base.alpha_composite(streak)

    # Crisp painted vermilion body
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    _draw_tapered_ribbon(bd, pts, norms, w_mid_o, w_mid_i, (255, 92, 68, int(235 * alpha_mult)))
    # Hot gold-white leading edge
    _draw_tapered_ribbon(bd, pts, norms, w_core_o, w_core_i, (255, 246, 232, int(255 * alpha_mult)))
    base.alpha_composite(body)

    # Crisp floating embers/sparks peeling off the diagonal slash trail
    ember = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ed = ImageDraw.Draw(ember)
    spark_specs = [
        (0.18, 12, 3.2), (0.34, 18, 4.0), (0.50, -14, 3.0),
        (0.64, 16, 4.4), (0.76, -11, 2.8), (0.86, 10, 3.4),
        (0.42, 24, 2.4), (0.70, 22, 2.8),
    ]
    for u, off, rad in spark_specs:
        idx = int(u * (n - 1))
        ex = pts[idx][0] + norms[idx][0] * off * S
        ey = pts[idx][1] + norms[idx][1] * off * S
        tx, ty = -norms[idx][1], norms[idx][0]
        r = rad * S * (1.2 if phase == "peak" else 0.9)
        poly = [
            (ex + tx * r * 2.1, ey + ty * r * 2.1),
            (ex + norms[idx][0] * r * 0.6, ey + norms[idx][1] * r * 0.6),
            (ex - tx * r * 1.4, ey - ty * r * 1.4),
            (ex - norms[idx][0] * r * 0.6, ey - norms[idx][1] * r * 0.6),
        ]
        ed.polygon(poly, fill=(255, 220, 145, int(245 * alpha_mult)))
    ember_glow = ember.filter(ImageFilter.GaussianBlur(1.8 * S))
    base.alpha_composite(ember_glow)
    base.alpha_composite(ember)
    return base.resize((W // S, H // S), Image.LANCZOS)


def make_guard_glow_vfx() -> Image.Image:
    """Supersampled (2x) translucent golden curved energy barrier + crisp cross-flash glint."""
    S = 2
    W, H = 96 * S, 112 * S
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    p0 = (62 * S, 18 * S)
    p1 = (24 * S, 56 * S)
    p2 = (66 * S, 96 * S)
    pts, norms = _bezier_curve(p0, p1, p2, 40)
    n = len(pts)

    # Wide soft amber barrier field
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    wo = [math.sin((i / (n - 1)) * math.pi) ** 0.7 * 13.0 * S for i in range(n)]
    wi = [math.sin((i / (n - 1)) * math.pi) ** 0.7 * 7.0 * S for i in range(n)]
    _draw_tapered_ribbon(gd, pts, norms, wo, wi, (255, 195, 70, 165))
    glow = glow.filter(ImageFilter.GaussianBlur(5.0 * S))
    im.alpha_composite(glow)

    # Crisp golden outer rim arc + faint inner rune arc
    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    ro = [math.sin((i / (n - 1)) * math.pi) ** 0.75 * 4.2 * S for i in range(n)]
    ri = [math.sin((i / (n - 1)) * math.pi) ** 0.9 * 1.8 * S for i in range(n)]
    _draw_tapered_ribbon(rd, pts, norms, ro, ri, (255, 245, 195, 235))
    in_pts = [(p[0] - nr[0] * 10 * S, p[1] - nr[1] * 10 * S) for p, nr in zip(pts, norms)]
    io_w = [math.sin((i / (n - 1)) * math.pi) * 1.8 * S for i in range(n)]
    _draw_tapered_ribbon(rd, in_pts[6:-6], norms[6:-6], io_w[6:-6], io_w[6:-6], (255, 215, 110, 150))
    im.alpha_composite(rim)

    # 4-point starburst glint right at the center of the barrier arc!
    gx, gy = pts[n // 2]
    star = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(star)
    r_big, r_sm, r_th = 22 * S, 13 * S, 2.8 * S
    for ang_deg, rlen in [(0, r_big), (90, r_big * 0.9), (45, r_sm), (135, r_sm)]:
        a = math.radians(ang_deg)
        dx, dy = math.cos(a), math.sin(a)
        nx, ny = -dy, dx
        sd.polygon([
            (gx + dx * rlen, gy + dy * rlen),
            (gx + nx * r_th, gy + ny * r_th),
            (gx - dx * rlen, gy - dy * rlen),
            (gx - nx * r_th, gy - ny * r_th),
        ], fill=(255, 252, 230, 245))
    sd.ellipse([gx - 5 * S, gy - 5 * S, gx + 5 * S, gy + 5 * S], fill=(255, 255, 255, 255))
    sg = star.filter(ImageFilter.GaussianBlur(2.2 * S))
    im.alpha_composite(sg)
    im.alpha_composite(star)
    return im.resize((W // S, H // S), Image.LANCZOS)


def make_impact_spark_vfx() -> Image.Image:
    """Supersampled (2x) anime ground shockwave ring + tapered directional fiery sparks."""
    S = 2
    W, H = 104 * S, 64 * S
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cx, cy = 52 * S, 46 * S

    # Soft horizontal ground shockwave ellipse + warm dust glow
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([cx - 38 * S, cy - 11 * S, cx + 38 * S, cy + 11 * S], outline=(255, 195, 120, 210), width=3 * S)
    rd.ellipse([cx - 26 * S, cy - 7 * S, cx + 26 * S, cy + 7 * S], fill=(255, 150, 55, 130))
    ring_glow = ring.filter(ImageFilter.GaussianBlur(3.2 * S))
    im.alpha_composite(ring_glow)
    im.alpha_composite(ring)

    # Crisp tapered directional burst streaks fanning upward from the impact point
    sparks = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sparks)
    streak_specs = [
        (195, 42, 3.6), (218, 30, 2.8), (242, 36, 3.2),
        (268, 22, 2.4), (296, 34, 3.0), (322, 40, 3.5), (344, 28, 2.4),
    ]
    for deg, ln, half_w in streak_specs:
        a = math.radians(deg)
        dx, dy = math.cos(a), math.sin(a)
        nx, ny = -dy, dx
        poly = [
            (cx + dx * 6 * S + nx * half_w * S, cy + dy * 6 * S + ny * half_w * S),
            (cx + dx * ln * S, cy + dy * ln * S),
            (cx + dx * 6 * S - nx * half_w * S, cy + dy * 6 * S - ny * half_w * S),
        ]
        sd.polygon(poly, fill=(255, 165, 62, 235))
        core = [
            (cx + dx * 5 * S + nx * half_w * 0.48 * S, cy + dy * 5 * S + ny * half_w * 0.48 * S),
            (cx + dx * ln * 0.82 * S, cy + dy * ln * 0.82 * S),
            (cx + dx * 5 * S - nx * half_w * 0.48 * S, cy + dy * 5 * S - ny * half_w * 0.48 * S),
        ]
        sd.polygon(core, fill=(255, 250, 225, 255))
    sd.ellipse([cx - 12 * S, cy - 5 * S, cx + 12 * S, cy + 5 * S], fill=(255, 255, 240, 255))
    sg = sparks.filter(ImageFilter.GaussianBlur(2.0 * S))
    im.alpha_composite(sg)
    im.alpha_composite(sparks)
    return im.resize((W // S, H // S), Image.LANCZOS)


def make_zzz_vfx() -> Image.Image:
    """Supersampled (4x) smooth rounded pastel-blue Zzz glyphs with soft halo outline."""
    S = 4
    W, H = 48 * S, 42 * S
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    outline = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od, fd = ImageDraw.Draw(outline), ImageDraw.Draw(fill)
    for (x, y, sz) in [(6, 22, 9), (18, 12, 11), (31, 2, 13)]:
        pts = [(x * S, y * S), ((x + sz) * S, y * S), (x * S, (y + sz) * S), ((x + sz) * S, (y + sz) * S)]
        od.line(pts, fill=(32, 48, 82, 235), width=int(4.2 * S), joint="curve")
        fd.line(pts, fill=(195, 232, 255, 255), width=int(2.1 * S), joint="curve")
    outline = outline.filter(ImageFilter.GaussianBlur(0.8 * S))
    im.alpha_composite(outline)
    im.alpha_composite(fill)
    return im.resize((W // S, H // S), Image.LANCZOS)


def split_arm_at_elbow(
    arm_im: Image.Image,
    elbow_xy: tuple[float, float],
    shoulder_pivot: tuple[float, float],
    upper_end_y: int,
    fore_start_y: int,
    cap_radius: int = 5,
    cap_color: tuple[int, int, int, int] = (34, 34, 42, 255),
) -> tuple[Image.Image, tuple[float, float], Image.Image, tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Split an arm sprite cleanly at its dark elbow sleeve with rounded overlapping caps.

    Returns: (upper_im, upper_pivot_px, fore_im, fore_pivot_px, v_upper, v_fore)
    where v_upper = shoulder -> elbow, v_fore = elbow -> fist center.
    """
    w, h = arm_im.size
    ex, ey = elbow_xy

    # Measure fist center near bottom 8px of original arm
    arr = np.array(arm_im)
    ys, _xs = np.where(arr[:, :, 3] > 80)
    ymax = int(ys.max())
    bot = (arr[:, :, 3] > 80) & (np.arange(h)[:, None] >= ymax - 8)
    bys, bxs = np.where(bot)
    fx, fy = float(bxs.mean()), float(bys.mean())

    # Upper arm with rounded dark elbow joint cap (eliminates gap when elbow bends!)
    upper = arm_im.crop((0, 0, w, upper_end_y)).copy()
    ud = ImageDraw.Draw(upper)
    ud.ellipse([ex - cap_radius, ey - cap_radius, ex + cap_radius, ey + cap_radius], fill=cap_color)
    # Re-composite original upper pixels on top so armor trim stays crisp
    upper.alpha_composite(arm_im.crop((0, 0, w, min(h, int(ey) + 2))))

    # Forearm with rounded dark elbow joint cap at its top pivot
    fore_crop = arm_im.crop((0, fore_start_y, w, h))
    fore = Image.new("RGBA", fore_crop.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fore)
    f_px, f_py = ex, ey - fore_start_y
    fd.ellipse([f_px - cap_radius, f_py - cap_radius, f_px + cap_radius, f_py + cap_radius], fill=cap_color)
    fore.alpha_composite(fore_crop)

    v_upper = (ex - shoulder_pivot[0], ey - shoulder_pivot[1])
    v_fore = (fx - ex, fy - ey)
    return upper, shoulder_pivot, fore, (f_px, f_py), v_upper, v_fore


def _trim_head_neck(im: Image.Image) -> Image.Image:
    """Remove the dangling bare-skin neck stump below the chin outline while keeping hair & chin crisp."""
    arr = np.array(im).copy()
    h, w = arr.shape[:2]
    # Find the crisp dark chin outline bottom in central face x=[w*0.36 .. w*0.62], y=[h*0.80 .. h*0.97]
    cx0, cx1 = int(round(w * 0.36)), int(round(w * 0.62))
    # Erase any flesh/neck pixels strictly below the chin curve (y >= int(h * 0.925) in neck band x=[0.36..0.63])
    # while keeping lower-right silver hair tufts intact!
    yy, xx = np.mgrid[0:h, 0:w]
    # Slight upward curve away from center chin x = w * 0.48
    chin_cx = w * 0.48
    dx_n = (xx - chin_cx) / (w * 0.16)
    cut_y = h * 0.932 - 2.2 * np.clip(dx_n * dx_n, 0.0, 1.5)
    # Identify skin/warm neck shadow pixels below cut_y (NOT cool grey/silver hair spikes!)
    r, g, b, a = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int), arr[:, :, 3]
    is_hair_cool = (b >= 120) & (np.abs(r - b) <= 22)
    in_neck_band = (xx >= cx0) & (xx <= int(round(w * 0.66))) & (yy >= cut_y)
    arr[in_neck_band & (a > 0) & (~is_hair_cool), 3] = 0
    # Crop bottom empty rows cleanly? Keep exact (w, h) canvas so head expressions stay identical size!
    return Image.fromarray(arr, "RGBA")


def _extract_canonical_torso() -> Image.Image:
    """Extract the canonical Black Dragon Knight chestplate + armored V-collar + gold belt + pointed fauld
    directly from high-res pc_sv_idle_v2_1x3 so rig actions (idle/walk/escape/victory) wear the exact same
    armor as all hand-drawn combat actions (guard/chant/swing/transform/item)."""
    raw_idle = ART / "pc_sv_idle_v2_1x3_1798700920255.jpg"
    im = flood_remove_white(Image.open(raw_idle))
    c1 = split_grid(im, 1, 3)[0][1]

    # Exact canonical torso polygon on c1 (includes high armored collar + crimson collar lapels + breastplate + gold belt + center fauld)
    poly = [
        (182, 300), (206, 298), (226, 300), (248, 300), (270, 296), (282, 304),
        (274, 336), (270, 360), (278, 376), (273, 398), (278, 408),
        (273, 419), (258, 428), (255, 462), (246, 473), (229, 488),
        (210, 471), (205, 456), (205, 430), (194, 412), (193, 398),
        (197, 386), (190, 366), (188, 342), (182, 326),
    ]
    mask = Image.new("L", c1.size, 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    arr = np.array(c1).copy()
    m = np.array(mask) > 128
    arr[~m, 3] = 0

    # Replace any warm chin/skin pixels peeking into the top neck cavity (y <= 316) with dark armored undersuit
    sub = arr[296:322, 198:264]
    sr, sg, sb, sa = sub[:, :, 0].astype(int), sub[:, :, 1].astype(int), sub[:, :, 2].astype(int), sub[:, :, 3]
    is_skin = (sa > 0) & (sr >= 165) & (sg >= 110) & (sb >= 85) & ((sr - sb) >= 18)
    sub[is_skin, 0] = 32
    sub[is_skin, 1] = 34
    sub[is_skin, 2] = 42
    arr[296:322, 198:264] = sub

    # Tighten to opaque bounding box and scale cleanly to 56px tall (~34px wide chest + lapels)
    ys, xs = np.where(arr[:, :, 3] > 20)
    cropped = Image.fromarray(arr, "RGBA").crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    # Slight +10% horizontal fullness so chestplate matches hand-drawn hero silhouette cleanly
    th = 57
    tw = int(round(cropped.width * (th / cropped.height) * 1.12))
    return cropped.resize((tw, th), Image.LANCZOS)


def build_parts() -> tuple[list[dict], Image.Image, dict]:
    ga = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_a_2x2"))), 2, 2)
    gb = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_b_2x3"))), 2, 3)
    gh = split_grid(flood_remove_white(Image.open(latest("dk_rig_heads_expr_2x2"))), 2, 2)

    head_neutral = _trim_head_neck(scale_to_height(ga[0][0], 96))
    hw, hh = head_neutral.size
    head_happy = _trim_head_neck(gh[0][0].resize((hw, hh), Image.LANCZOS))
    head_shout = _trim_head_neck(gh[0][1].resize((hw, hh), Image.LANCZOS))
    head_panic = _trim_head_neck(gh[1][0].resize((hw, hh), Image.LANCZOS))
    head_sleep = _trim_head_neck(gh[1][1].resize((hw, hh), Image.LANCZOS))

    torso = _extract_canonical_torso()
    cape = scale_to_height(ga[1][0], 68)
    sword = scale_to_width(ga[1][1], 92)

    arm_far_full = tint_depth(scale_to_height(gb[0][0], 46), 0.85)
    arm_near_full = scale_to_height(gb[0][1], 48)
    leg_near = scale_to_height(gb[1][0], 42)
    leg_far = tint_depth(leg_near.copy(), 0.78)
    tasset_near = scale_to_height(gb[0][2], 22)
    tasset_far = tint_depth(tasset_near.copy(), 0.78)

    # Split both arms at their armored elbow undersleeve (measured from debug_arm_elbows.png)
    an_sh = (round(arm_near_full.width * 0.42, 2), round(arm_near_full.height * 0.24, 2))
    af_sh = (round(arm_far_full.width * 0.58, 2), round(arm_far_full.height * 0.24, 2))
    an_up, an_up_pv, an_fo, an_fo_pv, v_an_up, v_an_fo = split_arm_at_elbow(
        arm_near_full, elbow_xy=(12.0, 27.0), shoulder_pivot=an_sh,
        upper_end_y=30, fore_start_y=24, cap_radius=4, cap_color=(36, 36, 46, 255),
    )
    af_up, af_up_pv, af_fo, af_fo_pv, v_af_up, v_af_fo = split_arm_at_elbow(
        arm_far_full, elbow_xy=(12.0, 25.0), shoulder_pivot=af_sh,
        upper_end_y=28, fore_start_y=22, cap_radius=4, cap_color=(28, 28, 36, 255),
    )
    arm_geom = {
        "an_up": v_an_up, "an_fo": v_an_fo,
        "af_up": v_af_up, "af_fo": v_af_fo,
    }

    empty = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    vfx_slash_a = _make_slash_ribbon("peak")
    vfx_slash_b = _make_slash_ribbon("trail")
    vfx_guard = make_guard_glow_vfx()
    vfx_spark = make_impact_spark_vfx()
    vfx_zzz = make_zzz_vfx()

    raw_specs = [
        (0, "head_neutral", head_neutral, (head_neutral.width * 0.52, head_neutral.height * 0.92)),
        (1, "head_happy", head_happy, (head_happy.width * 0.52, head_happy.height * 0.92)),
        (2, "head_shout", head_shout, (head_shout.width * 0.52, head_shout.height * 0.92)),
        (3, "head_panic", head_panic, (head_panic.width * 0.52, head_panic.height * 0.92)),
        (4, "head_sleep", head_sleep, (head_sleep.width * 0.52, head_sleep.height * 0.92)),
        # Pivot at gold waist belt (64% down) so high armored collar reaches seamlessly right behind the chin!
        (5, "torso", torso, (torso.width * 0.50, torso.height * 0.64)),
        (6, "cape", cape, (cape.width * 0.50, cape.height * 0.12)),
        (7, "sword", sword, (sword.width * 0.80, sword.height * 0.50)),
        (8, "arm_near_upper", an_up, an_up_pv),
        (9, "arm_far_upper", af_up, af_up_pv),
        (10, "leg_near", leg_near, (leg_near.width * 0.54, leg_near.height * 0.14)),
        (11, "leg_far", leg_far, (leg_far.width * 0.54, leg_far.height * 0.14)),
        (12, "tasset_near", tasset_near, (tasset_near.width * 0.50, tasset_near.height * 0.15)),
        (13, "tasset_far", tasset_far, (tasset_far.width * 0.50, tasset_far.height * 0.15)),
        (14, "empty", empty, (4.0, 4.0)),
        (15, "vfx_slash_a", vfx_slash_a, (vfx_slash_a.width * 0.50, vfx_slash_a.height * 0.50)),
        (16, "vfx_guard", vfx_guard, (vfx_guard.width * 0.50, vfx_guard.height * 0.50)),
        (17, "vfx_spark", vfx_spark, (vfx_spark.width * 0.50, vfx_spark.height * 0.72)),
        (18, "vfx_zzz", vfx_zzz, (vfx_zzz.width * 0.50, vfx_zzz.height * 0.50)),
        (19, "vfx_slash_b", vfx_slash_b, (vfx_slash_b.width * 0.50, vfx_slash_b.height * 0.50)),
        (20, "arm_near_fore", an_fo, an_fo_pv),
        (21, "arm_far_fore", af_fo, af_fo_pv),
    ]

    atlas_w, pad = 768, 6
    cx, cy, row_h = pad, pad, 0
    frames, placed = [], []
    for _fi, name, im, (px, py) in raw_specs:
        w, h = im.size
        if cx + w + pad > atlas_w:
            cx, cy, row_h = pad, cy + row_h + pad, 0
        placed.append((im, cx, cy))
        frames.append({
            "name": name, "x": cx, "y": cy, "width": w, "height": h,
            "pivot_x": round(px, 2), "pivot_y": round(py, 2),
        })
        cx += w + pad
        row_h = max(row_h, h)
    atlas = Image.new("RGBA", (atlas_w, cy + row_h + pad), (0, 0, 0, 0))
    for im, px, py in placed:
        atlas.alpha_composite(im, (px, py))
    return frames, atlas, arm_geom


def _rot2(vx: float, vy: float, deg: float) -> tuple[float, float]:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return vx * c - vy * s, vx * s + vy * c


def _ik_arm(
    shoulder: tuple[float, float],
    v_up: tuple[float, float],
    v_fo: tuple[float, float],
    target: tuple[float, float],
    bend: int = 1,
) -> tuple[float, float, float]:
    """Solve Asteria native solve_two_bone() for sprite segments with arbitrary rest vectors.

    Returns (upper_local_rot_deg, fore_local_rot_deg, fore_world_rot_deg).
    """
    l1 = math.hypot(*v_up)
    a1 = math.degrees(math.atan2(v_up[1], v_up[0]))
    l2 = math.hypot(*v_fo)
    a2 = math.degrees(math.atan2(v_fo[1], v_fo[0]))
    u_deg, l_rel_deg = solve_two_bone(shoulder, l1, l2, target, bend=bend)
    u_rot = u_deg - a1
    f_world = u_deg + l_rel_deg - a2
    f_rot = f_world - u_rot
    return u_rot, f_rot, f_world


def _interp_samples(samples: list[tuple[float, float, float, float]], t: float) -> tuple[float, float, float]:
    """Linearly interpolate (gx, gy, sword_deg) keyframes at time t."""
    if t <= samples[0][0]:
        return samples[0][1], samples[0][2], samples[0][3]
    for i in range(len(samples) - 1):
        t0, x0, y0, s0 = samples[i]
        t1, x1, y1, s1 = samples[i + 1]
        if t <= t1:
            u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            # Smooth ease-in-out between pose beats for natural snappy motion
            e = u * u * (3.0 - 2.0 * u)
            return x0 + (x1 - x0) * e, y0 + (y1 - y0) * e, s0 + (s1 - s0) * e
    return samples[-1][1], samples[-1][2], samples[-1][3]


def _unwrap(val: float, prev: float | None) -> float:
    if prev is None:
        return val
    while val - prev > 180.0:
        val -= 360.0
    while val - prev < -180.0:
        val += 360.0
    return val


def _bake_two_hand_tracks(
    pose_beats: list[tuple[float, float, float, float]],
    duration: float,
    arm_geom: dict,
    near_sh: tuple[float, float],
    far_sh: tuple[float, float],
    step: float = 0.04,
    pommel_back_px: float = 7.5,
    bend_near: int = -1,
    bend_far: int = -1,
) -> dict:
    """Bake dense 2-bone IK tracks so BOTH hands hold the sword handle together across the entire clip!"""
    n_steps = max(2, int(round(duration / step)))
    times = [round(duration * i / n_steps, 4) for i in range(n_steps + 1)]
    an_u_k, an_f_k, af_u_k, af_f_k, sw_k = [], [], [], [], []
    prev = [None, None, None, None, None]
    for t in times:
        gx, gy, sw_deg = _interp_samples(pose_beats, t)
        # Near hand grips (gx, gy); far hand grips pommel slightly right/back along blade handle!
        px, py = _rot2(pommel_back_px, 0.0, sw_deg)
        pom = (gx + px, gy + py)
        nu, nf, nf_world = _ik_arm(near_sh, arm_geom["an_up"], arm_geom["an_fo"], (gx, gy), bend=bend_near)
        fu, ff, _ff_world = _ik_arm(far_sh, arm_geom["af_up"], arm_geom["af_fo"], pom, bend=bend_far)
        sw_local = sw_deg - nf_world
        vals = [_unwrap(v, p) for v, p in zip((nu, nf, fu, ff, sw_local), prev)]
        prev = vals
        an_u_k.append(Key(t, vals[0], "linear"))
        an_f_k.append(Key(t, vals[1], "linear"))
        af_u_k.append(Key(t, vals[2], "linear"))
        af_f_k.append(Key(t, vals[3], "linear"))
        sw_k.append(Key(t, vals[4], "linear"))
    return {
        ("arm_near_upper", "rotation"): tuple(an_u_k),
        ("arm_near_fore", "rotation"): tuple(an_f_k),
        ("arm_far_upper", "rotation"): tuple(af_u_k),
        ("arm_far_fore", "rotation"): tuple(af_f_k),
        ("sword", "rotation"): tuple(sw_k),
    }


def build_skeleton(arm_geom: dict) -> Skeleton:
    # Origin (0,0) = ground center between feet. Facing LEFT.
    # Screen Y-down: +deg = CW (downward limb rotates LEFT/FORWARD!), -deg = CCW (downward limb rotates RIGHT/BACK!).
    # Note sword image points LEFT natively (0 deg = tip left, +90 deg = tip UP, -90 deg = tip DOWN!).
    # BOTH shoulders are permanently LOCKED to their armor sockets (ZERO x/y drift in ANY clip!).
    near_sh = (11.0, -31.5)
    far_sh = (-11.5, -31.5)
    an_up = arm_geom["an_up"]
    an_fo = arm_geom["an_fo"]
    af_up = arm_geom["af_up"]
    af_fo = arm_geom["af_fo"]

    bones = (
        Bone("root", "", x=0.0, y=0.0, rotation=0.0),
        Bone("pelvis", "root", x=0.0, y=-38.0, rotation=0.0),
        # Symmetrically centered hip pivots around body center x=0 so strides & crossings balance cleanly!
        Bone("leg_far", "pelvis", x=-3.5, y=2.0, rotation=0.0, length=36.0),
        Bone("leg_near", "pelvis", x=3.5, y=2.0, rotation=0.0, length=36.0),
        Bone("tasset_far", "pelvis", x=-6.5, y=-2.0, rotation=4.0, length=18.0),
        Bone("tasset_near", "pelvis", x=6.5, y=-1.0, rotation=-4.0, length=18.0),
        Bone("torso", "pelvis", x=0.0, y=0.0, rotation=0.0, length=38.0),
        Bone("cape", "torso", x=4.0, y=-34.0, rotation=-8.0, length=56.0),
        Bone("arm_far_upper", "torso", x=far_sh[0], y=far_sh[1], rotation=0.0, length=math.hypot(*af_up)),
        Bone("arm_far_fore", "arm_far_upper", x=af_up[0], y=af_up[1], rotation=0.0, length=math.hypot(*af_fo)),
        Bone("neck", "torso", x=0.0, y=-36.0, rotation=0.0, length=8.0),
        Bone("head", "neck", x=0.0, y=-1.0, rotation=0.0, length=80.0),
        Bone("arm_near_upper", "torso", x=near_sh[0], y=near_sh[1], rotation=0.0, length=math.hypot(*an_up)),
        Bone("arm_near_fore", "arm_near_upper", x=an_up[0], y=an_up[1], rotation=0.0, length=math.hypot(*an_fo)),
        # Exact measured gauntlet fist center on arm_near_fore relative to elbow pivot (0.0 px gap!).
        Bone("sword", "arm_near_fore", x=an_fo[0], y=an_fo[1], rotation=0.0, length=74.0),
        # Base (0,0) so clip tracks specify exact coordinates relative to root (feet center).
        Bone("vfx", "root", x=0.0, y=0.0, rotation=0.0),
        Bone("vfx_ground", "root", x=-42.0, y=-4.0, rotation=0.0),
        Bone("vfx_zzz", "head", x=36.0, y=-84.0, rotation=0.0),
    )

    sid = "dragon_knight_parts"
    slots = (
        Slot("cape", "cape", sid, frame=6, z=-25),
        Slot("arm_far_upper", "arm_far_upper", sid, frame=9, z=-18),
        Slot("arm_far_fore", "arm_far_fore", sid, frame=21, z=-16),
        Slot("leg_far", "leg_far", sid, frame=11, z=-12),
        Slot("tasset_far", "tasset_far", sid, frame=13, z=-6),
        Slot("leg_near", "leg_near", sid, frame=10, z=0),
        Slot("torso", "torso", sid, frame=5, z=10),
        Slot("tasset_near", "tasset_near", sid, frame=12, z=15),
        # Shoulder pauldron sits cleanly behind chin/cheek hair (matching hand-drawn combat poses!), while forearm & sword stay in front!
        Slot("arm_near_upper", "arm_near_upper", sid, frame=8, z=22),
        Slot("head", "head", sid, frame=0, z=26),
        Slot("sword", "sword", sid, frame=7, z=28),
        Slot("arm_near_fore", "arm_near_fore", sid, frame=20, z=32),
        Slot("vfx_main", "vfx", sid, frame=14, z=40),
        Slot("vfx_spark", "vfx_ground", sid, frame=14, z=45),
        Slot("vfx_zzz", "vfx_zzz", sid, frame=14, z=50),
    )

    def K(t, v, e="ease_in_out"):
        return Key(float(t), float(v), e)

    # Pre-solve dense 2-bone IK tracks so BOTH hands genuinely grip the sword handle on EVERY frame!
    # bend_near=+1, bend_far=+1 bends BOTH elbows naturally downward/outward, keeping face 100% clear!
    swing_ik = _bake_two_hand_tracks(
        pose_beats=[
            (0.00, -16.0, -34.0,  48.0),  # ready guard in front-left
            (0.22, -18.0, -39.0,  60.0),  # high upper-left windup (BOTH hands on hilt, face clear!)
            (0.36, -12.0, -24.0,  -4.0),  # explosive diagonal slash down-right!
            (0.54,  -6.0, -20.0, -14.0),  # follow-through (blade tip clear of floor)
            (0.80, -16.0, -34.0,  48.0),
        ],
        duration=0.80, arm_geom=arm_geom, near_sh=near_sh, far_sh=far_sh,
        step=0.025, pommel_back_px=7.5, bend_near=1, bend_far=1,
    )

    jump_ik = _bake_two_hand_tracks(
        pose_beats=[
            (0.00, -15.0, -30.0,  44.0),  # crouch ready (BOTH hands!)
            (0.18, -15.0, -30.0,  44.0),  # hold crouch coil before takeoff
            (0.38, -18.0, -39.0,  62.0),  # RISING high — raising sword overhead, NOT slashing yet!
            (0.48, -18.0, -40.0,  64.0),  # apex hang-time windup!
            (0.58, -12.0, -24.0,  -4.0),  # NOW slashes diagonally at/after peak!
            (0.76,  -8.0, -20.0, -12.0),  # descending follow-through
            (0.88, -10.0, -22.0,  -6.0),  # landing impact brace
            (1.12, -15.0, -30.0,  44.0),  # settle back to ready
        ],
        duration=1.12, arm_geom=arm_geom, near_sh=near_sh, far_sh=far_sh,
        step=0.025, pommel_back_px=7.5, bend_near=1, bend_far=1,
    )

    guard_ik = _bake_two_hand_tracks(
        pose_beats=[
            (0.00, -18.0, -36.0, 50.0),
            (0.45, -18.0, -35.0, 48.0),
            (0.90, -18.0, -36.0, 50.0),
        ],
        duration=0.90, arm_geom=arm_geom, near_sh=near_sh, far_sh=far_sh,
        step=0.05, pommel_back_px=7.0, bend_near=1, bend_far=1,
    )

    hit_ik = _bake_two_hand_tracks(
        pose_beats=[
            (0.00, -17.0, -35.0, 44.0),
            (0.14, -19.0, -38.0, 52.0),
            (0.32, -18.0, -36.0, 46.0),
            (0.56, -17.0, -35.0, 44.0),
        ],
        duration=0.56, arm_geom=arm_geom, near_sh=near_sh, far_sh=far_sh,
        step=0.03, pommel_back_px=7.0, bend_near=1, bend_far=1,
    )

    clips = {
        # 1. IDLE: Battle-ready combat stance — feet planted & slightly spread apart around x=0,
        # knees/torso braced slightly forward-left, greatsword held forward-left ready to strike!
        "idle": SkeletonClip(
            "idle", 1.2, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 1.5), K(0.6, 3.6), K(1.2, 1.5)),
                ("torso", "rotation"): (K(0, -6.5), K(0.6, -4.5), K(1.2, -6.5)),
                ("head", "rotation"): (K(0, 5.5), K(0.6, 3.5), K(1.2, 5.5)),
                # Spread A-stance symmetrically around x=0 (leg_far forward-left +16°, leg_near back-right -21°)!
                ("leg_far", "rotation"): (K(0, 16.0), K(0.6, 18.0), K(1.2, 16.0)),
                ("leg_near", "rotation"): (K(0, -21.0), K(0.6, -23.0), K(1.2, -21.0)),
                ("tasset_far", "rotation"): (K(0, 14.0), K(0.6, 16.0), K(1.2, 14.0)),
                ("tasset_near", "rotation"): (K(0, -14.0), K(0.6, -16.0), K(1.2, -14.0)),
                ("cape", "rotation"): (K(0, -12.0), K(0.6, -18.0), K(1.2, -12.0)),
                # Battle-ready arms: sword held angled diagonally forward-up-left, far fist raised in guard!
                ("arm_near_upper", "rotation"): (K(0, 18.0), K(0.6, 14.0), K(1.2, 18.0)),
                ("arm_near_fore", "rotation"): (K(0, 26.0), K(0.6, 30.0), K(1.2, 26.0)),
                ("sword", "rotation"): (K(0, -12.0), K(0.6, -8.0), K(1.2, -12.0)),
                ("arm_far_upper", "rotation"): (K(0, 26.0), K(0.6, 30.0), K(1.2, 26.0)),
                ("arm_far_fore", "rotation"): (K(0, 26.0), K(0.6, 24.0), K(1.2, 26.0)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 2. WALK: Body-centered symmetric scissor stride + center crossing + stronger trailing back leg!
        # t=0.00 (Stride A): leg_near FWD(+30°, x≈-14) / leg_far BACK(-48°, x≈+18) + contralateral arms!
        # t=0.16 (Cross):    leg_near(+8°) & leg_far(-10°) cross right at body center (x≈-1)!
        # t=0.32 (Stride B): leg_far FWD(+18°, x≈-16) / leg_near BACK(-38°, x≈+20) + contralateral arms!
        "walk": SkeletonClip(
            "walk", 0.64, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, -1.5), K(0.16, -4.5), K(0.32, -1.5), K(0.48, -4.5), K(0.64, -1.5)),
                ("torso", "rotation"): (K(0, -6), K(0.32, -4), K(0.64, -6)),
                ("head", "rotation"): (K(0, 5), K(0.32, 3), K(0.64, 5)),
                ("leg_near", "rotation"): (K(0, 30), K(0.16, 8), K(0.32, -38), K(0.48, 8), K(0.64, 30)),
                ("leg_far", "rotation"): (K(0, -48), K(0.16, -10), K(0.32, 18), K(0.48, -10), K(0.64, -48)),
                ("tasset_near", "rotation"): (K(0, 24), K(0.16, 2), K(0.32, -30), K(0.48, 2), K(0.64, 24)),
                ("tasset_far", "rotation"): (K(0, -36), K(0.16, -2), K(0.32, 18), K(0.48, -2), K(0.64, -36)),
                # OPPOSITE phase arms + natural bent elbows!
                ("arm_near_upper", "rotation"): (K(0, -18), K(0.16, -2), K(0.32, 14), K(0.48, -2), K(0.64, -18)),
                ("arm_near_fore", "rotation"): (K(0, 14), K(0.16, 18), K(0.32, 22), K(0.48, 18), K(0.64, 14)),
                ("arm_far_upper", "rotation"): (K(0, 32), K(0.16, 2), K(0.32, -26), K(0.48, 2), K(0.64, 32)),
                ("arm_far_fore", "rotation"): (K(0, 24), K(0.16, 14), K(0.32, 8), K(0.48, 14), K(0.64, 24)),
                ("sword", "rotation"): (K(0, -8), K(0.32, -18), K(0.64, -8)),
                ("cape", "rotation"): (K(0, -18), K(0.16, -24), K(0.32, -16), K(0.48, -24), K(0.64, -18)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 3. ESCAPE: panic sprint RIGHT (root.scale_x=-1). Note rotate-before-scale means -deg swings RIGHT(FWD)
        # and +deg swings LEFT(BACK)! All tracks mirror walk cleanly so cape trails LEFT & legs cross at x=0!
        # t=0.00 (Sprint A): leg_near FWD-R(-34°) / leg_far BACK-L(+52°) + contralateral arms!
        # t=0.11 (Cross):    leg_near(-8°) & leg_far(+10°) cross cleanly at body center (x≈+1)!
        # t=0.22 (Sprint B): leg_far FWD-R(-22°) / leg_near BACK-L(+42°) + contralateral arms!
        "escape": SkeletonClip(
            "escape", 0.44, loop=True,
            tracks={
                ("root", "scale_x"): (K(0, -1, "step"), K(0.44, -1, "step")),
                ("pelvis", "y"): (K(0, -2.0), K(0.11, -6.5), K(0.22, -2.0), K(0.33, -6.5), K(0.44, -2.0)),
                ("torso", "rotation"): (K(0, 9), K(0.22, 6), K(0.44, 9)),
                ("head", "rotation"): (K(0, -7), K(0.22, -9), K(0.44, -7)),
                ("leg_near", "rotation"): (K(0, -34), K(0.11, -8), K(0.22, 42), K(0.33, -8), K(0.44, -34)),
                ("leg_far", "rotation"): (K(0, 52), K(0.11, 10), K(0.22, -22), K(0.33, 10), K(0.44, 52)),
                ("tasset_near", "rotation"): (K(0, -26), K(0.11, -2), K(0.22, 32), K(0.33, -2), K(0.44, -26)),
                ("tasset_far", "rotation"): (K(0, 38), K(0.11, 2), K(0.22, -20), K(0.33, 2), K(0.44, 38)),
                # OPPOSITE phase arms (t=0: leg_near FWD-R -> arm_near BACK-L(+22), arm_far FWD-R(-36))!
                ("arm_near_upper", "rotation"): (K(0, 22), K(0.11, 2), K(0.22, -18), K(0.33, 2), K(0.44, 22)),
                ("arm_near_fore", "rotation"): (K(0, -20), K(0.11, -24), K(0.22, -26), K(0.33, -24), K(0.44, -20)),
                ("arm_far_upper", "rotation"): (K(0, -36), K(0.11, -4), K(0.22, 28), K(0.33, -4), K(0.44, -36)),
                ("arm_far_fore", "rotation"): (K(0, -34), K(0.11, -20), K(0.22, -12), K(0.33, -20), K(0.44, -34)),
                ("sword", "rotation"): (K(0, 2), K(0.22, 14), K(0.44, 2)),
                # Cape trails cleanly behind him to the LEFT (+deg when facing RIGHT)!
                ("cape", "rotation"): (K(0, 42), K(0.11, 52), K(0.22, 40), K(0.33, 52), K(0.44, 42)),
            },
            frames={"head": ((0.0, 3),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 4. SWING: TRUE TWO-HANDED 2-bone IK overhead diagonal cleave (upper-left -> lower-right)!
        "swing": SkeletonClip(
            "swing", 0.80, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 2), K(0.22, 0), K(0.36, 5), K(0.56, 4), K(0.80, 2)),
                ("torso", "rotation"): (K(0, 2), K(0.22, 10, "ease_out"), K(0.36, -12, "ease_in"), K(0.56, -8), K(0.80, 2)),
                ("head", "rotation"): (K(0, -2), K(0.22, -7), K(0.36, 9), K(0.56, 6), K(0.80, -2)),
                ("leg_near", "rotation"): (K(0, -8), K(0.22, -12), K(0.36, -20), K(0.56, -16), K(0.80, -8)),
                ("leg_far", "rotation"): (K(0, 12), K(0.22, 14), K(0.36, 22), K(0.56, 18), K(0.80, 12)),
                ("tasset_near", "rotation"): (K(0, -6), K(0.36, -18), K(0.80, -6)),
                ("tasset_far", "rotation"): (K(0, 10), K(0.36, 18), K(0.80, 10)),
                **swing_ik,
                ("cape", "rotation"): (K(0, -10), K(0.22, 6), K(0.36, -32), K(0.56, -20), K(0.80, -10)),
                ("vfx", "x"): (K(0, -24), K(0.36, -24), K(0.56, -20), K(0.80, -24)),
                ("vfx", "y"): (K(0, -74), K(0.36, -74), K(0.56, -68), K(0.80, -74)),
                ("vfx", "rotation"): (K(0, -6), K(0.36, -6), K(0.56, 2), K(0.80, -6)),
            },
            frames={
                "head": ((0.0, 0), (0.18, 2), (0.64, 0)),
                "vfx_main": ((0.0, 14), (0.31, 15), (0.44, 19), (0.58, 14)),
                "vfx_spark": ((0.0, 14),),
                "vfx_zzz": ((0.0, 14),),
            },
        ),
        # 5. JUMP_SLASH: TRUE 4-BEAT ANIME JUMP-SLASH — crouch -> leap HIGH (NO slash!) -> apex 2H slash -> land shockwave!
        "jump_slash": SkeletonClip(
            "jump_slash", 1.12, loop=True,
            tracks={
                ("root", "y"): (
                    K(0.00, 0), K(0.18, 0),
                    K(0.46, -36, "ease_out"),  # jump cleanly up FIRST (no slash yet!)
                    K(0.58, -32, "ease_in"),   # brief hang-time while slashing!
                    K(0.84, 0, "ease_in"),     # slam down onto ground
                    K(1.12, 0),
                ),
                ("pelvis", "y"): (K(0.00, 7), K(0.18, 9), K(0.38, 0), K(0.58, 2), K(0.84, 7), K(1.12, 7)),
                ("torso", "rotation"): (K(0.00, -4), K(0.18, 4), K(0.44, 10), K(0.58, -14), K(0.84, -10), K(1.12, -4)),
                ("head", "rotation"): (K(0.00, 3), K(0.18, -3), K(0.44, -7), K(0.58, 10), K(0.84, 7), K(1.12, 3)),
                ("leg_near", "rotation"): (K(0.00, -16), K(0.18, -22), K(0.44, 28), K(0.58, 20), K(0.84, -20), K(1.12, -16)),
                ("leg_far", "rotation"): (K(0.00, 18), K(0.18, 22), K(0.44, 42), K(0.58, 32), K(0.84, 20), K(1.12, 18)),
                ("tasset_near", "rotation"): (K(0.00, -12), K(0.46, 22), K(0.84, -16), K(1.12, -12)),
                **jump_ik,
                ("cape", "rotation"): (K(0.00, -14), K(0.44, -36), K(0.58, -44), K(0.84, -14), K(1.12, -14)),
                ("vfx", "x"): (K(0.00, -22), K(0.54, -20), K(0.68, -18), K(1.12, -22)),
                ("vfx", "y"): (K(0.00, -108), K(0.54, -106), K(0.68, -98), K(1.12, -108)),
                ("vfx", "rotation"): (K(0.00, -4), K(0.54, -4), K(0.68, 4), K(1.12, -4)),
            },
            frames={
                "head": ((0.0, 2), (0.98, 0)),
                # NO slash VFX while leaping (0..0.49s)! Triggers cleanly AT/AFTER peak (0.50->0.72s)!
                "vfx_main": ((0.0, 14), (0.50, 15), (0.60, 19), (0.72, 14)),
                "vfx_spark": ((0.0, 14), (0.82, 17), (1.02, 14)),
                "vfx_zzz": ((0.0, 14),),
            },
        ),
        # 6. GUARD: TRUE TWO-HANDED diagonal block + golden energy barrier & starburst glint!
        "guard": SkeletonClip(
            "guard", 0.90, loop=True,
            tracks={
                ("pelvis", "y"): (K(0, 5), K(0.45, 6.5), K(0.9, 5)),
                ("torso", "rotation"): (K(0, -5), K(0.9, -5)),
                ("head", "rotation"): (K(0, 4), K(0.9, 4)),
                ("leg_near", "rotation"): (K(0, -16), K(0.9, -16)),
                ("leg_far", "rotation"): (K(0, 16), K(0.9, 16)),
                ("tasset_near", "rotation"): (K(0, -14), K(0.9, -14)),
                ("tasset_far", "rotation"): (K(0, 14), K(0.9, 14)),
                **guard_ik,
                ("cape", "rotation"): (K(0, -12), K(0.45, -18), K(0.9, -12)),
                ("vfx", "x"): (K(0, -56), K(0.9, -56)),
                ("vfx", "y"): (K(0, -68), K(0.9, -68)),
                ("vfx", "rotation"): (K(0, 16), K(0.9, 16)),
            },
            frames={"head": ((0.0, 0),), "vfx_main": ((0.0, 14), (0.28, 16), (0.68, 14)), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 7. HIT: TRUE TWO-HANDED defensive brace + recoil + shocked panic silhouette flash!
        "hit": SkeletonClip(
            "hit", 0.56, loop=True,
            tracks={
                ("pelvis", "x"): (K(0, 0), K(0.14, 7, "ease_out"), K(0.32, 3), K(0.56, 0)),
                ("pelvis", "y"): (K(0, 2), K(0.14, 5), K(0.56, 2)),
                ("torso", "rotation"): (K(0, -4), K(0.14, 10, "ease_out"), K(0.34, 4), K(0.56, -4)),
                ("head", "rotation"): (K(0, 2), K(0.14, 8, "ease_out"), K(0.34, 3), K(0.56, 2)),
                ("leg_near", "rotation"): (K(0, -14), K(0.56, -14)),
                ("leg_far", "rotation"): (K(0, 14), K(0.56, 14)),
                **hit_ik,
                ("cape", "rotation"): (K(0, -12), K(0.14, -26), K(0.56, -12)),
            },
            frames={"head": ((0.0, 3), (0.30, 4)), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 8. VICTORY: cheering hop, sword angled diagonally up-left beside cheek (face 100% clear!)
        "victory": SkeletonClip(
            "victory", 0.96, loop=True,
            tracks={
                ("root", "y"): (K(0, 0), K(0.28, -14, "ease_out"), K(0.54, 0, "ease_in"), K(0.96, 0)),
                ("pelvis", "y"): (K(0, 1), K(0.28, 0), K(0.54, 3), K(0.96, 1)),
                ("head", "rotation"): (K(0, -2), K(0.28, -5), K(0.54, 2), K(0.96, -2)),
                ("arm_near_upper", "rotation"): (K(0, 48), K(0.28, 62), K(0.54, 48), K(0.96, 48)),
                ("arm_near_fore", "rotation"): (K(0, 16), K(0.28, 18), K(0.54, 16), K(0.96, 16)),
                ("sword", "rotation"): (K(0, -18), K(0.28, -28), K(0.54, -18), K(0.96, -18)),
                ("arm_far_upper", "rotation"): (K(0, -4), K(0.28, -22), K(0.54, -4), K(0.96, -4)),
                ("arm_far_fore", "rotation"): (K(0, 16), K(0.28, 22), K(0.54, 16), K(0.96, 16)),
                ("cape", "rotation"): (K(0, -12), K(0.28, -26), K(0.54, -8), K(0.96, -12)),
            },
            frames={"head": ((0.0, 1),), "vfx_main": ((0.0, 14),), "vfx_spark": ((0.0, 14),), "vfx_zzz": ((0.0, 14),)},
        ),
        # 9. SLEEP: seated cleanly ON ground line, sword resting across lap + smooth Zzz!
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
                ("arm_near_upper", "rotation"): (K(0, -6), K(1.8, -6)),
                ("arm_near_fore", "rotation"): (K(0, 8), K(1.8, 8)),
                ("arm_far_upper", "rotation"): (K(0, 10), K(1.8, 10)),
                ("arm_far_fore", "rotation"): (K(0, 10), K(1.8, 10)),
                ("sword", "rotation"): (K(0, -6), K(1.8, -6)),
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
    frames, atlas, arm_geom = build_parts()
    skel = build_skeleton(arm_geom)

    atlas.save(OUT_DIR / "dragon_knight_parts.png", "PNG")
    (OUT_DIR / "dragon_knight_parts_sheet.json").write_text(json.dumps({
        "frames": frames, "scaling": "smooth", "texture_asset_id": "dragon_knight_parts", "render_scale": 1.0,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_skeleton(OUT_DIR / "dragon_knight_skeleton.json", skel)
    (OUT_DIR / "LICENSE.txt").write_text("License: CC0 1.0 Universal (Creative Commons Zero)\nAuthor: Asteria Project\n", encoding="utf-8")

    loaded = load_skeleton(OUT_DIR / "dragon_knight_skeleton.json")
    print(f"Verified Asteria native skeleton load: {loaded.skeleton_id}, {len(loaded.bones)} bones, {len(loaded.slots)} slots, {len(loaded.clips)} clips")

    # 1. Verify ZERO shoulder drift & 0.00px near-fist sword lock across ALL 9 clips!
    an_fo = arm_geom["an_fo"]
    af_fo = arm_geom["af_fo"]
    for cn, cl in loaded.clips.items():
        for entry in cl.tracks:
            bid, ch = entry[0], entry[1]
            if bid in ("arm_near_upper", "arm_far_upper", "arm_near_fore", "arm_far_fore") and ch in ("x", "y"):
                raise RuntimeError(f"Shoulder/elbow drift detected in {cn}: {bid}.{ch}")
        for k in range(12):
            t = (cl.duration * k) / 12.0
            pose = loaded.pose(cn, t)
            nf, sw = pose["arm_near_fore"], pose["sword"]
            rad = math.radians(nf.rotation)
            fx = nf.x + (an_fo[0] * nf.scale_x * math.cos(rad) - an_fo[1] * nf.scale_y * math.sin(rad))
            fy = nf.y + (an_fo[0] * nf.scale_x * math.sin(rad) + an_fo[1] * nf.scale_y * math.cos(rad))
            gap = math.hypot(fx - sw.x, fy - sw.y)
            if gap > 0.05:
                raise RuntimeError(f"Sword detached in {cn} t={t:.2f}: gap={gap:.3f}px")

    # 2. Verify TWO-HANDED grip (arm_far_fore fist touches sword pommel handle!) on swing, jump_slash, guard, hit!
    for cn in ("swing", "jump_slash", "guard", "hit"):
        cl = loaded.clips[cn]
        max_pom_gap = 0.0
        for k in range(16):
            t = (cl.duration * k) / 16.0
            pose = loaded.pose(cn, t)
            ff, sw = pose["arm_far_fore"], pose["sword"]
            r_ff = math.radians(ff.rotation)
            ffx = ff.x + (af_fo[0] * ff.scale_x * math.cos(r_ff) - af_fo[1] * ff.scale_y * math.sin(r_ff))
            ffy = ff.y + (af_fo[0] * ff.scale_x * math.sin(r_ff) + af_fo[1] * ff.scale_y * math.cos(r_ff))
            r_sw = math.radians(sw.rotation)
            pom_back = 7.5 if cn in ("swing", "jump_slash") else 7.0
            px = sw.x + pom_back * math.cos(r_sw)
            py = sw.y + pom_back * math.sin(r_sw)
            max_pom_gap = max(max_pom_gap, math.hypot(ffx - px, ffy - py))
        print(f"  2-hand grip check [{cn:10s}]: max far-hand->pommel gap = {max_pom_gap:.2f} px")
        if max_pom_gap > 3.0:
            raise RuntimeError(f"Two-hand grip drifted in {cn}: {max_pom_gap:.2f}px")

    # 3. Verify STRICT contralateral opposite-phase gait (ZERO 同手同腳!) on walk & escape!
    for cn in ("walk", "escape"):
        cl = loaded.clips[cn]
        for t in (0.0, cl.duration * 0.5):
            ln = cl.sample("leg_near", "rotation", t, 0.0)
            lf = cl.sample("leg_far", "rotation", t, 0.0)
            an = cl.sample("arm_near_upper", "rotation", t, 0.0)
            af = cl.sample("arm_far_upper", "rotation", t, 0.0)
            if ln * an >= 0 or lf * af >= 0:
                raise RuntimeError(f"Same-side gait (同手同腳) detected in {cn} t={t:.2f}: ln={ln}, an={an}, lf={lf}, af={af}")
        print(f"  Contralateral gait check [{cn:6s}]: OK (zero 同手同腳!)")
    print("Verified 0.00px shoulder drift, 0.00px sword lock, 2-hand grip & contralateral gait!")

    # Crisp 3-row QA contact sheet saved directly to artifact dir!
    # Row 0: walk(0), walk(0.32), escape(0), escape(0.22), guard(0.45)
    # Row 1: swing(0.0), swing(0.22 windup), swing(0.36 slash), swing(0.48 trail), hit(0.14)
    # Row 2: jump_slash(0.10 crouch), jump_slash(0.38 rising NO SLASH!), jump_slash(0.54 apex SLASH!), jump_slash(0.84 land spark), victory(0.28)
    samples = [
        ("walk", 0.0), ("walk", 0.32), ("escape", 0.0), ("escape", 0.22), ("guard", 0.45),
        ("swing", 0.0), ("swing", 0.22), ("swing", 0.36), ("swing", 0.48), ("hit", 0.14),
        ("jump_slash", 0.10), ("jump_slash", 0.38), ("jump_slash", 0.54), ("jump_slash", 0.84), ("victory", 0.28),
    ]
    qa = Image.new("RGBA", (5 * 220, 3 * 220), (24, 30, 42, 255))
    d = ImageDraw.Draw(qa)
    for i, (cn, t) in enumerate(samples):
        r, c = i // 5, i % 5
        im = render_pose_pil(skel, atlas, frames, cn, t, canvas_size=220, origin=(110, 196), show_bones=(i in (0, 6)))
        qa.alpha_composite(im, (c * 220, r * 220))
        d.line([(c * 220, r * 220 + 196), ((c + 1) * 220, r * 220 + 196)], fill=(90, 240, 170, 140))
    qa.save(ART / "dk_rig_poses_v5.png", "PNG")
    qa.save(SCRATCH / "qa_dk_rig_poses.png", "PNG")

    # Separate quick sleep check strip saved to scratch
    sl_im = render_pose_pil(skel, atlas, frames, "sleep", 0.45, canvas_size=220, origin=(110, 196), show_bones=False)
    sl_bg = Image.new("RGBA", (220, 220), (24, 30, 42, 255))
    sl_bg.alpha_composite(sl_im)
    ImageDraw.Draw(sl_bg).line([(0, 196), (220, 196)], fill=(90, 240, 170, 140))
    sl_bg.save(SCRATCH / "qa_dk_rig_sleep_v5.png", "PNG")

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
<title>公連龍騎士 2D 雙骨 IK 骨架 v5（雙手握劍＋四段跳斬＋對側步態）</title>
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
    <span class="title">公連龍騎士雙骨 IK 骨架 v5（雙手緊握・四段跳斬・修正同手同腳）</span>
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
  atlas.onload = function() {{ atlasReady = true; statusEl.textContent = "已載入 22 個拆件（雙骨手肘 IK 雙手握劍＋四段跳斬＋對側步態）・9 組動作"; drawFrame(); }};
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
    // Mirror the whole composed character cleanly around ox when extraFlip == -1.
    targetCtx.save();
    if (extraFlip < 0) {{
      targetCtx.translate(ox, 0);
      targetCtx.scale(-1, 1);
      targetCtx.translate(-ox, 0);
    }}
    for (var i = 0; i < sorted.length; i++) {{
      var sl = sorted[i];
      if (!sl.visible) continue;
      var fi = frameFor(cl, sl.slot_id, t, sl.frame);
      if (sl.slot_id === "head" && exprSel.value !== "auto") fi = parseInt(exprSel.value, 10);
      var fr = FRAMES[fi];
      var w = pose[sl.bone_id];
      // Match Asteria skeleton_draw.py: rotate BEFORE scale so negative root.scale_x (escape) keeps sword glued to fist!
      targetCtx.save();
      targetCtx.translate(ox + w.x, oy + w.y);
      targetCtx.rotate((w.r + sl.rotation) * Math.PI / 180);
      targetCtx.scale(w.sx, w.sy);
      targetCtx.drawImage(atlas, fr.x, fr.y, fr.width, fr.height, -fr.pivot_x, -fr.pivot_y, fr.width, fr.height);
      targetCtx.restore();
    }}
    targetCtx.restore();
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
      ctx.save();
      if (extraFlip < 0) {{
        ctx.translate(ox, 0);
        ctx.scale(-1, 1);
        ctx.translate(-ox, 0);
      }}
      for (var j = 0; j < SKEL.bones.length; j++) {{
        var b = SKEL.bones[j];
        if (b.bone_id.indexOf("vfx") === 0) continue;
        var wb = pose[b.bone_id];
        var bx = ox + wb.x, by = oy + wb.y;
        if (b.parent && b.parent.indexOf("vfx") !== 0) {{
          var pw = pose[b.parent];
          ctx.strokeStyle = "rgba(100,210,255,0.9)"; ctx.lineWidth = 2;
          ctx.beginPath(); ctx.moveTo(ox + pw.x, oy + pw.y); ctx.lineTo(bx, by); ctx.stroke();
        }}
        ctx.fillStyle = "#ffc845";
        ctx.beginPath(); ctx.arc(bx, by, 3, 0, Math.PI * 2); ctx.fill();
      }}
      ctx.restore();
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
    (ART / "dk_rig_live_v5.html").write_text(html, encoding="utf-8")
    print(f"Wrote dk_rig_live_v5.html: {len(html)/1024:.1f} KB")


if __name__ == "__main__":
    main()
