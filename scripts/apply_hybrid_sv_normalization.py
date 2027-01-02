#!/usr/bin/env python3
"""Apply Hybrid SV normalization (gradient head-scale template matching + optional
2-bone IK rig loop frames) to Priconne SV 9x6 (1728x1152) battle sheets.

Modes:
  - Dragon Knight: Hybrid — bakes verified 2-bone IK rig v5 frames into
    walk (0-2), escape (6-8), idle (9-11), victory (15-17), and gradient-normalizes
    ALL remaining hand-drawn action/status frames to the exact same head scale!
  - Astral Mage & Flame Mage: Gradient head-scale normalizes all 51 used frames
    against each mage's own idle (fi=9) head template.

Regenerates companion OpenGL Y-up normal maps (*_battle_normal.png) via
scripts/sprite_forge/normals.py:generate_sprite_normal_map.
"""
from __future__ import annotations

import argparse
from collections import deque
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path("/home/antigravity/Asteria")
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from asteria.graphics.skeleton_data import load_skeleton  # noqa: E402
from scripts.build_dk_cutout_rig import render_pose_pil  # noqa: E402
from scripts.sprite_forge.normals import generate_sprite_normal_map  # noqa: E402

ART = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ea8fe3fb-ac65-45ce-9447-a3a5ff3f0722")
SCRATCH = ART / "scratch"
RIG_DIR = REPO / "asset_library/characters/Asteria_Priconne_Dragon_Knight_Rig"

CW, CH = 192, 192
COLS, ROWS = 9, 6
BASELINE_Y = 178


def _grad_mag(img: Image.Image) -> np.ndarray:
    arr = np.array(img).astype(np.float32)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    a = (arr[:, :, 3] > 60).astype(np.float32)
    lum *= a
    gx = np.zeros_like(lum)
    gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1, :] = lum[2:, :] - lum[:-2, :]
    return np.hypot(gx, gy) * a


def _match_head(
    im: Image.Image,
    tpl_grad: np.ndarray,
    tpl_w: int,
    tpl_h: int,
    scale_lo: float = 0.86,
    scale_hi: float = 1.18,
    search_h_frac: float = 0.78,
) -> tuple[float, float, float, float]:
    """Return (sv_to_target_scale, head_cx, head_top_y, ncc_score)."""
    src = im.crop((0, 0, CW, int(CH * search_h_frac)))
    src_g = _grad_mag(src)
    s_small = np.array(
        Image.fromarray(src_g.astype(np.float32)).resize(
            (max(1, src_g.shape[1] // 2), max(1, src_g.shape[0] // 2)), Image.BILINEAR
        )
    )
    best_score = -1.0
    best = (1.0, CW * 0.5, 16.0)
    for sv_to_target in np.linspace(scale_lo, scale_hi, 17):
        k = 1.0 / sv_to_target
        tw = max(12, int(round((tpl_w * k) / 2)))
        th = max(12, int(round((tpl_h * k) / 2)))
        if th >= s_small.shape[0] or tw >= s_small.shape[1]:
            continue
        t_sm = np.array(Image.fromarray(tpl_grad.astype(np.float32)).resize((tw, th), Image.BILINEAR))
        t_norm = float(np.linalg.norm(t_sm)) + 1e-6
        t_flat = t_sm / t_norm
        sh, sw = s_small.shape
        for y in range(0, sh - th + 1, 2):
            for x in range(0, sw - tw + 1, 2):
                win = s_small[y:y + th, x:x + tw]
                wn = float(np.linalg.norm(win))
                if wn < 1e-3:
                    continue
                sc = float(np.sum(win * t_flat) / wn)
                if sc > best_score:
                    best_score = sc
                    best = (float(sv_to_target), (x + tw * 0.5) * 2.0, y * 2.0)
    return best[0], best[1], best[2], best_score


def _extract_idle_head_template(sheet: Image.Image, fi: int = 9) -> Image.Image:
    r, c = fi // COLS, fi % COLS
    cell = sheet.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH)).convert("RGBA")
    arr = np.array(cell)
    a = arr[:, :, 3] > 60
    ys, xs = np.where(a)
    y0, y1 = int(ys.min()), int(ys.max())
    # Upper 52% of idle body captures hair + face cleanly (ignores staff/weapon tip if wide)
    hy1 = int(y0 + (y1 - y0) * 0.52)
    head_band = arr[y0:hy1, :, 3] > 60
    _, bxs = np.where(head_band)
    # Trim extreme horizontal weapon fringes using percentiles
    hx0 = max(0, int(np.percentile(bxs, 4)) - 2)
    hx1 = min(CW, int(np.percentile(bxs, 96)) + 2)
    return cell.crop((hx0, y0, hx1, hy1)).copy()


def _place_scaled_cell(
    cell: Image.Image,
    scale: float,
    hcx: float,
    anchor_feet: bool = True,
    htop: float = 12.0,
    target_htop: float = 12.0,
    target_hcx: float = 96.0,
) -> Image.Image:
    """Scale cell uniformly, align baseline/head center, and gently clamp inside 192x192 to avoid clipping."""
    arr = np.array(cell)
    a = arr[:, :, 3] > 30
    ys, xs = np.where(a)
    if len(ys) == 0:
        return Image.new("RGBA", (CW, CH), (0, 0, 0, 0))

    nw = max(1, int(round(cell.width * scale)))
    nh = max(1, int(round(cell.height * scale)))
    # Check scaled opaque bounds so we never lose a huge slash arc or head spike unnecessarily
    scaled = cell.resize((nw, nh), Image.LANCZOS)
    sarr = np.array(scaled)
    sa = sarr[:, :, 3] > 20
    sys_, sxs_ = np.where(sa)
    sx0, sx1 = int(sxs_.min()), int(sxs_.max())
    sy0, sy1 = int(sys_.min()), int(sys_.max())
    sw_op, sh_op = sx1 - sx0 + 1, sy1 - sy0 + 1

    # If scaled foreground is wider/taller than 192x192, fit cleanly while preserving max head scale!
    fit = 1.0
    if sw_op > CW - 2:
        fit = min(fit, (CW - 2) / float(sw_op))
    if sh_op > CH - 2:
        fit = min(fit, (CH - 2) / float(sh_op))
    if fit < 1.0:
        scale *= fit
        nw = max(1, int(round(cell.width * scale)))
        nh = max(1, int(round(cell.height * scale)))
        scaled = cell.resize((nw, nh), Image.LANCZOS)
        sa = np.array(scaled)[:, :, 3] > 20
        sys_, sxs_ = np.where(sa)
        sx0, sx1 = int(sxs_.min()), int(sxs_.max())
        sy0, sy1 = int(sys_.min()), int(sys_.max())

    dx = int(round(target_hcx - hcx * scale))
    # Clamp horizontal shift so opaque foreground never clips past 0..191 if it fits!
    if dx + sx0 < 0:
        dx = -sx0
    if dx + sx1 >= CW:
        dx = (CW - 1) - sx1

    if anchor_feet:
        dy = int(round(BASELINE_Y - sy1))
    else:
        dy = int(round(target_htop - htop * scale))
    # Clamp vertical shift inside 0..191
    if dy + sy0 < 0:
        dy = -sy0
    if dy + sy1 >= CH:
        dy = (CH - 1) - sy1

    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(scaled, (dx, dy))
    return out


TARGET_HAIR_TOP = 22
TARGET_CHIN_Y = 111.0
TARGET_STAND_H = float(BASELINE_Y - TARGET_HAIR_TOP)  # 156.0 px uniform standing height (22px headroom!)
TARGET_HEAD_H = float(TARGET_CHIN_Y - TARGET_HAIR_TOP)  # 89.0 px uniform head height (~57%, 1.75 head-body ratio)
TARGET_BODY_H = float(BASELINE_Y - TARGET_CHIN_Y)       # 67.0 px uniform body height (~43%)


def _connected_component(cand: np.ndarray, sy: int, sx: int) -> np.ndarray:
    h, w = cand.shape
    mask = np.zeros_like(cand)
    if not cand[sy, sx]:
        ys, xs = np.where(cand[max(0, sy - 10):min(h, sy + 11), max(0, sx - 10):min(w, sx + 11)])
        if not len(ys):
            return cand
        sy = max(0, sy - 10) + int(ys[0])
        sx = max(0, sx - 10) + int(xs[0])
    q = deque([(sy, sx)])
    mask[sy, sx] = True
    while q:
        y, x = q.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and cand[ny, nx] and not mask[ny, nx]:
                mask[ny, nx] = True
                q.append((ny, nx))
    return mask


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill any interior holes inside a boolean mask via border floodfill."""
    h, w = mask.shape
    inv = ~mask
    vis = np.zeros_like(mask)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if inv[0, x]:
            vis[0, x] = True
            q.append((0, x))
        if inv[h - 1, x]:
            vis[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if inv[y, 0]:
            vis[y, 0] = True
            q.append((y, 0))
        if inv[y, w - 1]:
            vis[y, w - 1] = True
            q.append((y, w - 1))
    while q:
        y, x = q.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and inv[ny, nx] and not vis[ny, nx]:
                vis[ny, nx] = True
                q.append((ny, nx))
    return ~vis


def _dilate(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    out = mask.copy()
    for _ in range(iters):
        m = out.copy()
        out[1:, :] |= m[:-1, :]
        out[:-1, :] |= m[1:, :]
        out[:, 1:] |= m[:, :-1]
        out[:, :-1] |= m[:, 1:]
    return out


def _detect_face_chin(arr: np.ndarray, hcx: float, crown: float, est_tw: float, fallback_chin: float) -> float:
    """Detect exact face chin y via peach skin pixels inside central face column (immune to side flames)."""
    h, w = arr.shape[:2]
    fx0 = max(0, int(round(hcx - est_tw * 0.14)))
    fx1 = min(w, int(round(hcx + est_tw * 0.14)))
    fy0 = max(0, int(round(crown + 36)))
    fy1 = min(h, int(round(crown + 106)))
    fa = arr[fy0:fy1, fx0:fx1, 3] > 40
    rgb = arr[fy0:fy1, fx0:fx1, :3].astype(int)
    skin = (
        fa
        & (rgb[:, :, 0] >= 195)
        & (rgb[:, :, 1] >= 145)
        & (rgb[:, :, 2] >= 115)
        & ((rgb[:, :, 0] - rgb[:, :, 2]) >= 12)
        & ((rgb[:, :, 0] - rgb[:, :, 2]) <= 95)
    )
    good = np.where(skin.sum(axis=1) >= 3)[0]
    if len(good):
        return float(fy0 + int(good.max()) + 2)
    return float(fallback_chin)


def _build_head_mask(
    arr: np.ndarray,
    hcx: float,
    crown: float,
    chin: float,
    *,
    s_factor: float = 1.0,
    right_clip_dx: float | None = None,
    protect_flames: bool = True,
) -> np.ndarray:
    """Build 100% solid (hole-free) head mask excluding detached swirls, outer orange flames, and optional right sword."""
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    a = arr[:, :, 3] > 18
    dx_n = (xx - hcx) / (48.0 * s_factor)
    jaw_y = chin + 1.5 - 5.5 * np.clip(dx_n * dx_n, 0.0, 1.6)
    head_half_w = 60.0 * s_factor
    head_cy = (crown + chin) * 0.50
    head_ry = (chin - crown) * 0.54 + 5.0
    in_oval = (((xx - hcx) / head_half_w) ** 2 + ((yy - head_cy) / head_ry) ** 2) <= 1.38
    cand = a & (yy <= jaw_y) & in_oval

    if right_clip_dx is not None:
        sword_cut_x = hcx + right_clip_dx * s_factor + np.clip(
            (crown + 30.0 * s_factor - yy) * 0.35, -14.0 * s_factor, 14.0 * s_factor
        )
        cand = cand & (xx <= sword_cut_x)

    if protect_flames:
        r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
        in_face_safe = (
            ((xx - hcx) / (36.0 * s_factor)) ** 2
            + ((yy - (crown + (chin - crown) * 0.56)) / (40.0 * s_factor)) ** 2
        ) <= 1.0
        is_fire = (~in_face_safe) & (r >= 200) & (b <= 105) & ((r - b) >= 95)
        is_swirl = (~in_face_safe) & (b >= 120) & ((b - g) >= 24) & (yy < crown + 30.0 * s_factor)
        cand = cand & (~is_fire) & (~is_swirl)

    sy = int(np.clip(round(crown + (chin - crown) * 0.55), 0, h - 1))
    sx = int(np.clip(round(hcx), 0, w - 1))
    comp = _connected_component(cand, sy, sx)
    solid = _fill_holes(comp) & a & (yy <= jaw_y + 1.0)
    return _dilate(solid, 1) & a & (yy <= jaw_y + 1.5)


def _reproportion_head_body(
    cell: Image.Image,
    tpl_grad: np.ndarray,
    tw: int,
    th: int,
    *,
    s_head: float,
    s_body: float,
    right_clip_dx: float | None = None,
) -> Image.Image:
    """Re-proportion head vs body cleanly in 2 seamless layers (body scaled by s_body + head scaled by s_head)."""
    crown, boot, hcx, sc, _ncc = _measure_hair_top_and_boot_bot(cell, tpl_grad, tw, th)
    arr = np.array(cell)
    est_tw = tw / max(0.5, sc)
    chin = _detect_face_chin(arr, hcx, crown, est_tw, crown + th / max(0.5, sc))

    # Layer 1: Body scaled by s_body, anchored at (hcx, BASELINE_Y=178)
    bw, bh = max(1, int(round(CW * s_body))), max(1, int(round(CH * s_body)))
    body_scaled = cell.resize((bw, bh), Image.LANCZOS)
    b_arr = np.array(body_scaled).copy()
    b_crown, b_chin, b_hcx = crown * s_body, chin * s_body, hcx * s_body
    old_head = _build_head_mask(
        b_arr, b_hcx, b_crown, b_chin - 5.0, s_factor=s_body, right_clip_dx=right_clip_dx, protect_flames=True
    )
    yy_b = np.arange(bh)[:, None]
    erase_b = _dilate(old_head, 2) & (yy_b < b_chin - 4.0)
    if right_clip_dx is not None:
        xx_b = np.arange(bw)[None, :]
        sword_cut_xb = b_hcx + right_clip_dx * s_body + np.clip(
            (b_crown + 30.0 * s_body - yy_b) * 0.35, -14.0 * s_body, 14.0 * s_body
        )
        erase_b = erase_b & (xx_b <= sword_cut_xb)
    b_arr[erase_b, 3] = 0
    body_clean = Image.fromarray(b_arr, "RGBA")

    dx_b = int(round(hcx - b_hcx))
    dy_b = int(round(BASELINE_Y - boot * s_body))
    _bys, bxs = np.where(b_arr[:, :, 3] > 20)
    if len(bxs):
        if dx_b + int(bxs.min()) < 1:
            dx_b = 1 - int(bxs.min())
        if dx_b + int(bxs.max()) >= CW - 1:
            dx_b = (CW - 2) - int(bxs.max())
    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(body_clean, (dx_b, dy_b))

    # Layer 2: Crisp Head scaled by s_head, aligned to body center & TARGET_HAIR_TOP=22
    head_mask = _build_head_mask(
        arr, hcx, crown, chin + 1.0, s_factor=1.0, right_clip_dx=right_clip_dx, protect_flames=True
    )
    h_arr = arr.copy()
    h_arr[~head_mask, 3] = 0
    head_only = Image.fromarray(h_arr, "RGBA")
    hw, hh = max(1, int(round(CW * s_head))), max(1, int(round(CH * s_head)))
    head_scaled = head_only.resize((hw, hh), Image.LANCZOS)

    placed_hcx = dx_b + b_hcx
    dx_h = int(round(placed_hcx - hcx * s_head))
    dy_h = int(round(TARGET_HAIR_TOP - crown * s_head))
    out.alpha_composite(head_scaled, (dx_h, dy_h))
    return out


def _find_crown_top_in_box(arr: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> float | None:
    """Find exact topmost hair-silhouette pixel (silver/pink hair + contiguous <=4px dark outline)."""
    sub_a = arr[y0:y1, x0:x1, 3] > 40
    sub_rgb = arr[y0:y1, x0:x1, :3].astype(int)
    mx = sub_rgb.max(axis=2)
    mn = sub_rgb.min(axis=2)
    # Bright neutral silver hair OR pink hit-flash hair
    hair_px = sub_a & (mx >= 160) & (mn >= 115) & ((mx - mn) <= 80)
    hys, hxs = np.where(hair_px)
    if len(hys) < 4:
        return None
    top_rel = int(hys.min())
    top_xs = hxs[hys <= top_rel + 2]
    cx_lo = max(0, int(top_xs.min()) - 3)
    cx_hi = min(x1 - x0, int(top_xs.max()) + 4)
    # Walk upward at most 4px through contiguous dark outline right above the topmost hair pixel
    crown_rel = top_rel
    for step in range(1, 5):
        ry = top_rel - step
        if ry < 0:
            break
        if np.any(sub_a[ry, cx_lo:cx_hi]):
            crown_rel = ry
        else:
            break
    return float(y0 + crown_rel)


def _measure_hair_top_and_boot_bot(
    cell: Image.Image,
    tpl_grad: np.ndarray,
    tw: int,
    th: int,
) -> tuple[float, float, float, float, float]:
    """Measure exact (crown_top_y, boot_bot_y, head_cx, head_scale, ncc) inside a 192x192 cell.

    Uses template match to locate the head region, then finds the exact topmost silver-hair
    silhouette pixel (plus contiguous <=4px dark outline) inside the central head crown strip
    (completely immune to overhead swords, flame auras, dizziness swirls, Zzz, or wing tips).
    """
    arr = np.array(cell)
    a = arr[:, :, 3] > 35
    ys, _xs = np.where(a)
    if len(ys) == 0:
        return (float(TARGET_HAIR_TOP), float(BASELINE_Y), 96.0, 1.0, 0.0)
    boot_bot = float(ys.max())
    sc, hcx, htop, ncc = _match_head(cell, tpl_grad, tw, th, scale_lo=0.72, scale_hi=1.25, search_h_frac=0.86)
    est_tw = tw / max(0.5, sc)
    x0 = max(0, int(round(hcx - est_tw * 0.34)))
    x1 = min(CW, int(round(hcx + est_tw * 0.34)))
    y0 = max(0, int(round(htop - 28)))
    y1 = min(CH, int(round(htop + 48)))
    crown_top = _find_crown_top_in_box(arr, x0, x1, y0, y1)
    if crown_top is None:
        oys, _oxs = np.where(arr[y0:y1, x0:x1, 3] > 40)
        crown_top = float(y0 + int(oys.min())) if len(oys) else float(htop)
    return crown_top, boot_bot, hcx, sc, ncc


def _render_rig_cell(
    skel,
    atlas: Image.Image,
    frames: list[dict],
    clip: str,
    t: float,
    *,
    rig_scale: float = 1.0,
    foot_y: int = BASELINE_Y,
    anchor_feet: bool = True,
) -> Image.Image:
    im = render_pose_pil(skel, atlas, frames, clip, t, canvas_size=220, origin=(110, 196), show_bones=False)
    if abs(rig_scale - 1.0) > 1e-4:
        nw = int(round(220 * rig_scale))
        nh = int(round(220 * rig_scale))
        im = im.resize((nw, nh), Image.LANCZOS)
    arr = np.array(im)
    a = arr[:, :, 3] > 30
    ys, _xs = np.where(a)
    if anchor_feet and len(ys) > 0:
        dy = int(round(foot_y - int(ys.max())))
    else:
        dy = int(round(foot_y - 196 * rig_scale))
    dx = (CW - im.width) // 2
    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(im, (dx, dy))
    return out


def _build_unclipped_dk_swing_12(head_tpl: Image.Image) -> Image.Image:
    """Reconstruct Dragon Knight swing windup (fi=12) at EXACT y=22..111..178 (head=89px, body=67px) with unclipped sword."""
    from scripts.build_dk_cutout_rig import flood_remove_white, latest, split_grid

    raw_swing = ART / "pc_sv_swing_v3_1x3_1798700924318.jpg"
    im = flood_remove_white(Image.open(raw_swing))
    c0 = split_grid(im, 1, 3)[0][0]

    arr = np.array(c0).copy()
    # 1. Clean enclosed white triangle trapped between hands and cheek
    sub = arr[222:308, 55:118]
    r, g, b, a = sub[:, :, 0].astype(int), sub[:, :, 1].astype(int), sub[:, :, 2].astype(int), sub[:, :, 3]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sub[(a > 0) & (mn >= 235) & ((mx - mn) <= 18), 3] = 0
    arr[222:308, 55:118] = sub

    # 2. Erase ONLY the steep vertical old blade above top hand (keep hair, hands, pommel intact!)
    mask_im = Image.new("L", c0.size, 0)
    ImageDraw.Draw(mask_im).polygon([
        (0, 0), (172, 0), (172, 94), (138, 108), (118, 134), (100, 154),
        (82, 186), (76, 224), (0, 224),
    ], fill=255)
    m = np.array(mask_im) > 128
    rr, gg, bb = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    mn_all = np.minimum(np.minimum(rr, gg), bb)
    yy = np.arange(c0.height)[:, None]
    xx = np.arange(c0.width)[None, :]
    is_hair_protect = (yy >= 100) & (xx >= 106) & (mn_all >= 170)
    erase = m & (~is_hair_protect)
    erase[:100, :] = m[:100, :]
    erase[(yy < 138) & (xx < 126) & m] = True
    arr[erase, 3] = 0
    c0_body = Image.fromarray(arr, "RGBA")

    # Measure EXACT crown top, chin bottom, & boot bottom on high-res c0_body!
    barr = np.array(c0_body)
    bys, _bxs = np.where(barr[:, :, 3] > 40)
    raw_crown = _find_crown_top_in_box(barr, 100, 250, 50, 230)
    raw_hair_top = raw_crown if raw_crown is not None else float(bys.min())
    raw_boot_bot = float(bys.max())
    fa = barr[150:335, 130:200, 3] > 40
    frgb = barr[150:335, 130:200, :3].astype(int)
    fskin = (
        fa
        & (frgb[:, :, 0] >= 195)
        & (frgb[:, :, 1] >= 145)
        & (frgb[:, :, 2] >= 115)
        & ((frgb[:, :, 0] - frgb[:, :, 2]) >= 12)
        & ((frgb[:, :, 0] - frgb[:, :, 2]) <= 95)
    )
    good = np.where(fskin.sum(axis=1) >= 5)[0]
    raw_chin = float(150 + int(good.max()) + 4) if len(good) else (raw_hair_top + (raw_boot_bot - raw_hair_top) * 0.52)

    # Exact body scale -> 67px (y=111..178) & head scale -> 89px (y=22..111)!
    sc_body = TARGET_BODY_H / (raw_boot_bot - raw_chin)
    sc_head = TARGET_HEAD_H / (raw_chin - raw_hair_top)

    # 3. Composite unclipped greatsword BEHIND hands & hair at diagonal upper-left (-44°)
    ga = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_a_2x2"))), 2, 2)
    raw_sword = ga[1][1]
    sw_w = 235
    sw_h = int(round(raw_sword.height * (sw_w / raw_sword.width)))
    sword_hi = raw_sword.resize((sw_w, sw_h), Image.LANCZOS)

    pad_l, pad_t = 140, 60
    work_b = Image.new("RGBA", (c0.width + pad_l + 20, c0.height + pad_t), (0, 0, 0, 0))
    diag = int(np.ceil(np.hypot(sw_w, sw_h) * 2)) + 4
    tmp = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
    cx, cy = diag // 2, diag // 2
    tmp.alpha_composite(sword_hi, (int(round(cx - sw_w * 0.80)), int(round(cy - sw_h * 0.50))))
    rot_sw = tmp.rotate(-44.0, resample=Image.BICUBIC, expand=False)
    work_b.alpha_composite(rot_sw, (int(round(pad_l + 52 - cx)), int(round(pad_t + 236 - cy))))

    # Separate head cleanly while protecting the gloved hands (strictly below y=224 & left of x=102 — zero hair notch!)
    yy0, xx0 = np.mgrid[0:c0.height, 0:c0.width]
    is_gloves = (xx0 < 102) & (yy0 > 224)
    head_cand = (barr[:, :, 3] > 20) & (yy0 <= raw_chin + 4) & (~is_gloves) & (xx0 >= 76)
    head_mask = _fill_holes(_connected_component(head_cand, int((raw_hair_top + raw_chin) * 0.5), 166))
    head_mask = head_mask & (barr[:, :, 3] > 20) & (~is_gloves) & (yy0 <= raw_chin + 4)

    b_only = barr.copy()
    b_only[head_mask & (yy0 < raw_chin - 8), 3] = 0
    work_b.alpha_composite(Image.fromarray(b_only, "RGBA"), (pad_l, pad_t))

    sb = work_b.resize(
        (max(1, int(round(work_b.width * sc_body))), max(1, int(round(work_b.height * sc_body)))),
        Image.LANCZOS,
    )
    hcx_b = (pad_l + 166.0) * sc_body
    dx_b = int(round(100.0 - hcx_b))
    dy_b = int(round(BASELINE_Y - (pad_t + raw_boot_bot) * sc_body))
    sarr = np.array(sb)
    sys_, sxs_ = np.where(sarr[:, :, 3] > 20)
    if dx_b + int(sxs_.min()) < 2:
        dx_b = 2 - int(sxs_.min())
    if dy_b + int(sys_.min()) < 2:
        dy_b = 2 - int(sys_.min())

    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(sb, (dx_b, dy_b))

    # Composite crisp head scaled to exact 89px height (y=22..111) aligned with body center
    h_only = barr.copy()
    h_only[~head_mask, 3] = 0
    h_im = Image.fromarray(h_only, "RGBA")
    sh = h_im.resize(
        (max(1, int(round(h_im.width * sc_head))), max(1, int(round(h_im.height * sc_head)))),
        Image.LANCZOS,
    )
    placed_hcx = dx_b + hcx_b
    dx_h = int(round(placed_hcx - 166.0 * sc_head))
    dy_h = int(round(TARGET_HAIR_TOP - raw_hair_top * sc_head))
    out.alpha_composite(sh, (dx_h, dy_h))
    return out


def _build_canonical_dk_loop_rig():
    """Build a 100% canonical Dragon Knight SV loop rig (idle, walk, escape, victory)
    whose EVERY body part (head, torso, dragon pauldrons, arms, gold belt, hip tassets,
    chunky greaves, crimson-and-gold cape, greatsword) is sliced directly from high-res
    pc_sv_idle_v2_1x3 so idle/walk/escape/victory are 100% visually identical to all
    hand-drawn combat poses (guard/chant/swing/attack3/transform/abnormal/hit/evade/item),
    with exact chin-centered head pivot (0.0px horizontal shift over chestplate)."""
    from asteria.graphics.skeleton import Bone, Key, Skeleton, SkeletonClip, Slot
    from scripts.build_dk_cutout_rig import flood_remove_white, split_grid

    im = flood_remove_white(Image.open(ART / "pc_sv_idle_v2_1x3_1798700920255.jpg"))
    c1 = split_grid(im, 1, 3)[0][1]
    arr = np.array(c1)
    s0 = 160.0 / 566.0  # native canonical 1:1 scale

    def poly_extract(src_arr, poly, fill_cap=None):
        m_im = Image.new("L", (src_arr.shape[1], src_arr.shape[0]), 0)
        ImageDraw.Draw(m_im).polygon(poly, fill=255)
        m = np.array(m_im) > 128
        out = src_arr.copy()
        out[~m, 3] = 0
        if fill_cap is not None:
            cx, cy, rx, ry, col = fill_cap
            yy, xx = np.mgrid[0:src_arr.shape[0], 0:src_arr.shape[1]]
            cap = (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2) <= 1.0
            out[cap & (out[:, :, 3] < 200)] = col
        ys, xs = np.where(out[:, :, 3] > 20)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        return Image.fromarray(out[y0:y1, x0:x1], "RGBA"), (x0, y0)

    def scale_part(crop, origin_xy, pivot_in_c1):
        nw, nh = max(1, int(round(crop.width * s0))), max(1, int(round(crop.height * s0)))
        sc = crop.resize((nw, nh), Image.LANCZOS)
        return sc, (round((pivot_in_c1[0] - origin_xy[0]) * s0, 2), round((pivot_in_c1[1] - origin_xy[1]) * s0, 2))

    # 1. Canonical Head (exact c1 head, chin pivot dead-center over chestplate!)
    head_poly = [
        (70, 0), (432, 0), (432, 260), (350, 265), (305, 286), (274, 304),
        (232, 309), (190, 300), (168, 276), (132, 262), (70, 240),
    ]
    head_raw, h_org = poly_extract(arr, head_poly)

    def make_expr(base_hi, mode):
        out = base_hi.copy()
        ox, oy = h_org
        skin_col = (255, 232, 214, 255)
        line_col = (95, 58, 52, 255)
        draw = ImageDraw.Draw(out)
        if mode == "happy":
            draw.ellipse([202 - ox, 258 - oy, 260 - ox, 286 - oy], fill=skin_col)
            draw.pieslice([208 - ox, 256 - oy, 252 - ox, 288 - oy], start=0, end=180, fill=(215, 92, 96, 255), outline=line_col, width=4)
            draw.chord([214 - ox, 270 - oy, 246 - ox, 286 - oy], start=0, end=180, fill=(248, 152, 155, 255))
            blush = Image.new("RGBA", out.size, (0, 0, 0, 0))
            bd = ImageDraw.Draw(blush)
            bd.ellipse([158 - ox, 244 - oy, 190 - ox, 258 - oy], fill=(255, 130, 140, 105))
            bd.ellipse([270 - ox, 244 - oy, 302 - ox, 258 - oy], fill=(255, 130, 140, 105))
            out.alpha_composite(blush)
        elif mode == "panic":
            draw.ellipse([204 - ox, 256 - oy, 260 - ox, 290 - oy], fill=skin_col)
            draw.rounded_rectangle([208 - ox, 260 - oy, 252 - ox, 288 - oy], radius=12, fill=(212, 94, 98, 255), outline=line_col, width=4)
            draw.chord([212 - ox, 274 - oy, 248 - ox, 286 - oy], start=0, end=180, fill=(245, 148, 150, 255))
            draw.rectangle([216 - ox, 263 - oy, 244 - ox, 269 - oy], fill=(255, 252, 248, 255))
            sx, sy = 292 - ox, 176 - oy
            draw.polygon([(sx, sy), (sx - 12, sy + 26), (sx, sy + 34), (sx + 12, sy + 26)], fill=(140, 215, 255, 255), outline=(52, 92, 142, 255))
            draw.ellipse([sx - 11, sy + 18, sx + 11, sy + 36], fill=(140, 215, 255, 255), outline=(52, 92, 142, 255), width=3)
            draw.ellipse([sx - 5, sy + 22, sx - 1, sy + 28], fill=(245, 252, 255, 255))
        return out

    head_neutral, head_pv = scale_part(head_raw, h_org, (232.0, 304.0))
    head_happy, _ = scale_part(make_expr(head_raw, "happy"), h_org, (232.0, 304.0))
    head_panic, _ = scale_part(make_expr(head_raw, "panic"), h_org, (232.0, 304.0))

    # 2. Canonical Torso (V-collar + gunmetal breastplate + gold belt + center fauld)
    torso_poly = [
        (180, 298), (206, 298), (232, 300), (254, 298), (274, 296), (286, 304),
        (276, 340), (274, 366), (278, 384), (273, 402), (278, 412),
        (273, 422), (258, 430), (255, 464), (246, 474), (229, 489),
        (210, 472), (205, 456), (205, 430), (194, 414), (193, 398),
        (197, 386), (190, 366), (188, 342), (180, 326),
    ]
    t_raw, t_org = poly_extract(arr, torso_poly)
    ta = np.array(t_raw).copy()
    sr, sg, sb, sa = ta[:26, :, 0].astype(int), ta[:26, :, 1].astype(int), ta[:26, :, 2].astype(int), ta[:26, :, 3]
    is_skin = (sa > 0) & (sr >= 165) & (sg >= 110) & (sb >= 85) & ((sr - sb) >= 18)
    ta[:26][is_skin, 0] = 32
    ta[:26][is_skin, 1] = 34
    ta[:26][is_skin, 2] = 42
    torso, torso_pv = scale_part(Image.fromarray(ta, "RGBA"), t_org, (232.0, 418.0))

    # 3. Canonical Arms (viewer's LEFT = sword arm; viewer's RIGHT = off-hand)
    arm_far_poly = [
        (142, 276), (186, 306), (196, 326), (196, 368), (192, 404), (182, 436),
        (160, 444), (144, 430), (148, 392), (156, 360), (154, 336), (140, 294),
    ]
    af_raw, af_org = poly_extract(arr, arm_far_poly, fill_cap=(178, 340, 16, 16, (32, 34, 42, 255)))
    arm_far, af_pv = scale_part(af_raw, af_org, (186.0, 336.0))
    af_fist = (round((164.0 - 186.0) * s0, 2), round((424.0 - 336.0) * s0, 2))

    arm_near_poly = [
        (272, 308), (308, 286), (376, 262), (366, 326), (344, 368), (344, 410),
        (344, 446), (316, 454), (302, 432), (302, 386), (274, 356), (266, 332),
    ]
    an_raw, an_org = poly_extract(arr, arm_near_poly, fill_cap=(290, 338, 18, 18, (32, 34, 42, 255)))
    ana = np.array(an_raw).copy()
    ar, ag, ab, aa = ana[:, :, 0].astype(int), ana[:, :, 1].astype(int), ana[:, :, 2].astype(int), ana[:, :, 3]
    xx_a = np.arange(ana.shape[1])[None, :]
    yy_a = np.arange(ana.shape[0])[:, None]
    ana[(aa > 0) & (ar > 110) & ((ar - ab) > 45) & (yy_a > 90) & (xx_a < 48), 3] = 0
    arm_near, an_pv = scale_part(Image.fromarray(ana, "RGBA"), an_org, (284.0, 336.0))

    # 4. Canonical Hip Tassets
    tas_far_poly = [(186, 406), (206, 422), (208, 464), (194, 478), (170, 480), (172, 440)]
    tf_raw, tf_org = poly_extract(arr, tas_far_poly)
    tasset_far, tf_pv = scale_part(tf_raw, tf_org, (198.0, 422.0))

    tas_near_poly = [(254, 418), (288, 404), (316, 442), (324, 482), (272, 466), (256, 460)]
    tn_raw, tn_org = poly_extract(arr, tas_near_poly)
    tasset_near, tn_pv = scale_part(tn_raw, tn_org, (270.0, 422.0))

    # 5. Canonical Chunky Greaves & Boots (clean rounded dark thigh cap so wide strides never gap)
    leg_far_poly = [(188, 474), (228, 474), (236, 512), (226, 554), (176, 560), (186, 520)]
    lf_raw, lf_org = poly_extract(arr, leg_far_poly, fill_cap=(208, 474, 20, 26, (34, 34, 42, 255)))
    leg_far, lf_pv = scale_part(lf_raw, lf_org, (208.0, 466.0))

    leg_near_poly = [(256, 474), (306, 474), (312, 518), (318, 564), (278, 566), (274, 526), (254, 492)]
    ln_raw, ln_org = poly_extract(arr, leg_near_poly, fill_cap=(280, 474, 22, 26, (34, 34, 42, 255)))
    leg_near, ln_pv = scale_part(ln_raw, ln_org, (280.0, 466.0))

    # 6. Canonical Crimson-and-Gold Draped Cape
    cape_poly = [(154, 444), (186, 356), (324, 352), (418, 462), (416, 534), (374, 542), (350, 502), (242, 514), (154, 534)]
    cp_raw, cp_org = poly_extract(arr, cape_poly)
    cd = ImageDraw.Draw(cp_raw)
    ox, oy = cp_org
    cd.polygon([(186 - ox, 356 - oy), (324 - ox, 356 - oy), (352 - ox, 498 - oy), (170 - ox, 508 - oy)], fill=(116, 26, 34, 255))
    cd.polygon([(205 - ox, 360 - oy), (310 - ox, 360 - oy), (328 - ox, 495 - oy), (195 - ox, 502 - oy)], fill=(96, 22, 30, 255))
    cd.line([(166 - ox, 508 - oy), (248 - ox, 512 - oy), (350 - ox, 498 - oy)], fill=(34, 26, 34, 255), width=6)
    cape, cape_pv = scale_part(cp_raw, cp_org, (240.0, 360.0))

    # 7. Canonical Greatsword (rotated horizontal pointing LEFT)
    sw_poly = [(0, 492), (104, 422), (82, 398), (144, 402), (192, 412), (176, 454), (160, 498), (126, 480), (46, 548), (0, 554)]
    sw_raw, _sw_org = poly_extract(arr, sw_poly)
    sw_pad = Image.new("RGBA", (320, 320), (0, 0, 0, 0))
    sw_pad.alpha_composite(sw_raw, (60, 80))
    sw_rot = sw_pad.rotate(-34.0, resample=Image.BICUBIC, expand=False)
    sya, sxa = np.where(np.array(sw_rot)[:, :, 3] > 20)
    sw_tight = sw_rot.crop((int(sxa.min()), int(sya.min()), int(sxa.max()) + 1, int(sya.max()) + 1))
    sword = sw_tight.resize((int(round(sw_tight.width * s0)), int(round(sw_tight.height * s0))), Image.LANCZOS)
    sw_pv = (round(sword.width * 0.80, 2), round(sword.height * 0.48, 2))

    specs = [
        ("head_neutral", head_neutral, head_pv),
        ("head_happy", head_happy, head_pv),
        ("head_panic", head_panic, head_pv),
        ("torso", torso, torso_pv),
        ("cape", cape, cape_pv),
        ("sword", sword, sw_pv),
        ("arm_far", arm_far, af_pv),
        ("arm_near", arm_near, an_pv),
        ("leg_far", leg_far, lf_pv),
        ("leg_near", leg_near, ln_pv),
        ("tasset_far", tasset_far, tf_pv),
        ("tasset_near", tasset_near, tn_pv),
    ]
    atlas = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
    frames = []
    cx, cy, rh = 4, 4, 0
    for nm, pim, (px, py) in specs:
        if cx + pim.width + 4 > 600:
            cx, cy, rh = 4, cy + rh + 4, 0
        atlas.alpha_composite(pim, (cx, cy))
        frames.append({"name": nm, "x": cx, "y": cy, "width": pim.width, "height": pim.height, "pivot_x": px, "pivot_y": py})
        cx += pim.width + 4
        rh = max(rh, pim.height)

    bones = (
        Bone("root", "", x=0.0, y=0.0),
        Bone("pelvis", "root", x=0.0, y=-42.0),
        # Symmetrically centered hip pivots so walk/escape legs cross cleanly right at body center x=0!
        Bone("leg_far", "pelvis", x=-4.0, y=14.0),
        Bone("leg_near", "pelvis", x=5.5, y=14.0),
        Bone("tasset_far", "pelvis", x=-9.5, y=1.0),
        Bone("tasset_near", "pelvis", x=10.5, y=1.0),
        Bone("torso", "pelvis", x=0.0, y=0.0),
        Bone("cape", "torso", x=2.5, y=-16.0),
        Bone("arm_far", "torso", x=-12.8, y=-23.2),
        Bone("sword", "arm_far", x=af_fist[0], y=af_fist[1]),
        Bone("neck", "torso", x=0.0, y=-32.0),
        Bone("head", "neck", x=0.0, y=0.0),
        Bone("arm_near", "torso", x=14.5, y=-23.2),
    )
    sid = "dk_canonical"
    slots = (
        Slot("cape", "cape", sid, frame=4, z=-25),
        Slot("sword", "sword", sid, frame=5, z=-14),
        Slot("arm_far", "arm_far", sid, frame=6, z=-12),
        Slot("leg_far", "leg_far", sid, frame=8, z=-8),
        Slot("tasset_far", "tasset_far", sid, frame=10, z=-4),
        Slot("leg_near", "leg_near", sid, frame=9, z=0),
        Slot("torso", "torso", sid, frame=3, z=10),
        Slot("tasset_near", "tasset_near", sid, frame=11, z=15),
        Slot("arm_near", "arm_near", sid, frame=7, z=20),
        Slot("head", "head", sid, frame=0, z=26),
    )

    def K(t, v, e="ease_in_out"):
        return Key(float(t), float(v), e)

    clips = {
        # Battle-ready combat stance: feet spread symmetrically, subtle athletic crouch breathing, sword held ready forward-left!
        "idle": SkeletonClip("idle", 0.90, loop=True, tracks={
            ("pelvis", "y"): (K(0.0, 0.0), K(0.45, 2.2), K(0.90, 0.0)),
            ("torso", "rotation"): (K(0.0, -3.0), K(0.45, -4.8), K(0.90, -3.0)),
            ("head", "rotation"): (K(0.0, 2.5), K(0.45, 3.8), K(0.90, 2.5)),
            ("arm_far", "rotation"): (K(0.0, 8.0), K(0.45, 13.0), K(0.90, 8.0)),
            ("sword", "rotation"): (K(0.0, -28.0), K(0.45, -24.0), K(0.90, -28.0)),
            ("arm_near", "rotation"): (K(0.0, -7.0), K(0.45, -12.0), K(0.90, -7.0)),
            ("leg_far", "rotation"): (K(0.0, 12.0), K(0.45, 15.0), K(0.90, 12.0)),
            ("leg_near", "rotation"): (K(0.0, -10.0), K(0.45, -13.0), K(0.90, -10.0)),
            ("tasset_far", "rotation"): (K(0.0, 8.0), K(0.45, 11.0), K(0.90, 8.0)),
            ("tasset_near", "rotation"): (K(0.0, -8.0), K(0.45, -11.0), K(0.90, -8.0)),
            ("cape", "rotation"): (K(0.0, -2.0), K(0.45, -7.0), K(0.90, -2.0)),
        }),
        # Body-centered symmetric crossing stride + strong trailing back leg + contralateral arm swing!
        "walk": SkeletonClip("walk", 0.64, loop=True, tracks={
            ("pelvis", "y"): (K(0.0, 1.5), K(0.16, -1.5), K(0.32, 1.5), K(0.48, -1.5), K(0.64, 1.5)),
            ("torso", "rotation"): (K(0.0, -6.0), K(0.16, -3.5), K(0.32, -6.0), K(0.48, -3.5), K(0.64, -6.0)),
            ("head", "rotation"): (K(0.0, 4.0), K(0.16, 2.0), K(0.32, 4.0), K(0.48, 2.0), K(0.64, 4.0)),
            ("leg_near", "rotation"): (K(0.0, 36.0), K(0.16, 6.0), K(0.32, -44.0), K(0.48, -4.0), K(0.64, 36.0)),
            ("leg_far", "rotation"):  (K(0.0, -40.0), K(0.16, -4.0), K(0.32, 34.0), K(0.48, 6.0), K(0.64, -40.0)),
            ("tasset_near", "rotation"): (K(0.0, 20.0), K(0.16, 2.0), K(0.32, -22.0), K(0.48, -2.0), K(0.64, 20.0)),
            ("tasset_far", "rotation"):  (K(0.0, -20.0), K(0.16, -2.0), K(0.32, 18.0), K(0.48, 2.0), K(0.64, -20.0)),
            ("arm_near", "rotation"): (K(0.0, -24.0), K(0.16, 0.0), K(0.32, 22.0), K(0.48, 0.0), K(0.64, -24.0)),
            ("arm_far", "rotation"):  (K(0.0, 22.0), K(0.16, 2.0), K(0.32, -16.0), K(0.48, 2.0), K(0.64, 22.0)),
            ("sword", "rotation"):    (K(0.0, -20.0), K(0.16, -22.0), K(0.32, -12.0), K(0.48, -22.0), K(0.64, -20.0)),
            ("cape", "rotation"):     (K(0.0, -14.0), K(0.16, -8.0), K(0.32, -14.0), K(0.48, -8.0), K(0.64, -14.0)),
        }),
        # Mirrored sprint right (root.scale_x=-1): negated signs so torso leans right, cape trails LEFT, sword clear of floor!
        "escape": SkeletonClip("escape", 0.44, loop=True, tracks={
            ("root", "scale_x"): (K(0.0, -1.0, "step"), K(0.44, -1.0, "step")),
            ("pelvis", "y"): (K(0.0, 2.0), K(0.11, -2.0), K(0.22, 2.0), K(0.33, -2.0), K(0.44, 2.0)),
            ("torso", "rotation"): (K(0.0, 8.0), K(0.11, 5.0), K(0.22, 8.0), K(0.33, 5.0), K(0.44, 8.0)),
            ("head", "rotation"): (K(0.0, -5.0), K(0.11, -3.0), K(0.22, -5.0), K(0.33, -3.0), K(0.44, -5.0)),
            ("leg_near", "rotation"): (K(0.0, -38.0), K(0.11, -6.0), K(0.22, 46.0), K(0.33, 4.0), K(0.44, -38.0)),
            ("leg_far", "rotation"):  (K(0.0, 42.0), K(0.11, 4.0), K(0.22, -36.0), K(0.33, -6.0), K(0.44, 42.0)),
            ("tasset_near", "rotation"): (K(0.0, -20.0), K(0.11, -2.0), K(0.22, 22.0), K(0.33, 2.0), K(0.44, -20.0)),
            ("tasset_far", "rotation"):  (K(0.0, 20.0), K(0.11, 2.0), K(0.22, -18.0), K(0.33, -2.0), K(0.44, 20.0)),
            ("arm_near", "rotation"): (K(0.0, 26.0), K(0.11, 0.0), K(0.22, -24.0), K(0.33, 0.0), K(0.44, 26.0)),
            ("arm_far", "rotation"):  (K(0.0, -20.0), K(0.11, -2.0), K(0.22, 10.0), K(0.33, -2.0), K(0.44, -20.0)),
            ("sword", "rotation"):    (K(0.0, 18.0), K(0.11, 16.0), K(0.22, -4.0), K(0.33, 16.0), K(0.44, 18.0)),
            ("cape", "rotation"):     (K(0.0, 18.0), K(0.11, 12.0), K(0.22, 18.0), K(0.33, 12.0), K(0.44, 18.0)),
        }, frames={"head": ((0.0, 2),)}),
        # Cheerful JRPG victory hop with canonical smiling face & proud diagonal sword salute!
        "victory": SkeletonClip("victory", 0.56, loop=True, tracks={
            ("pelvis", "y"): (K(0.0, 0.0), K(0.28, -12.0), K(0.56, 0.0)),
            ("torso", "rotation"): (K(0.0, -1.0), K(0.28, 3.0), K(0.56, -1.0)),
            ("head", "rotation"): (K(0.0, 0.0), K(0.28, -4.0), K(0.56, 0.0)),
            ("arm_far", "rotation"): (K(0.0, 16.0), K(0.28, 52.0), K(0.56, 16.0)),
            ("sword", "rotation"): (K(0.0, -12.0), K(0.28, 18.0), K(0.56, -12.0)),
            ("arm_near", "rotation"): (K(0.0, -10.0), K(0.28, -32.0), K(0.56, -10.0)),
            ("leg_far", "rotation"): (K(0.0, 8.0), K(0.28, 14.0), K(0.56, 8.0)),
            ("leg_near", "rotation"): (K(0.0, -8.0), K(0.28, -14.0), K(0.56, -8.0)),
            ("cape", "rotation"): (K(0.0, -2.0), K(0.28, -14.0), K(0.56, -2.0)),
        }, frames={"head": ((0.0, 1),)}),
    }
    skel = Skeleton("dk_canonical_loop_rig", bones, slots, clips)
    return skel, atlas, frames, head_neutral


def normalize_sheet(
    name: str,
    sv_path: Path,
    norm_path: Path,
    *,
    source_path: Path | None = None,
    use_rig_loops: bool = False,
    patch_rig_only: bool = False,
    head_tpl: Image.Image | None = None,
    qa_out: Path | None = None,
    write: bool = True,
) -> dict:
    src_file = source_path if source_path is not None else sv_path
    print(f"\n=== Normalizing {name} (src={src_file.name}, patch_rig_only={patch_rig_only}) ===")
    orig = Image.open(src_file).convert("RGBA")
    assert orig.size == (COLS * CW, ROWS * CH), f"Unexpected size: {orig.size}"

    rig_cells: dict[int, Image.Image] = {}
    rig_scale = 1.0
    if use_rig_loops:
        skel, rig_atlas, rig_frames, canon_head = _build_canonical_dk_loop_rig()
        head_tpl = canon_head

    if head_tpl is None:
        head_tpl = _extract_idle_head_template(orig, fi=9)
    tw, th = head_tpl.size
    tpl_grad = _grad_mag(head_tpl)
    print(f"  Head template: {tw}x{th} (rig_loops={use_rig_loops})")

    if use_rig_loops:
        # Measure exact standing height of canonical rig idle(t=0) and scale so hair top touches EXACTLY TARGET_HAIR_TOP!
        probe = _render_rig_cell(skel, rig_atlas, rig_frames, "idle", 0.0, rig_scale=1.0, foot_y=BASELINE_Y)
        p_htop, p_ybot, _p_cx, _p_sc, _p_ncc = _measure_hair_top_and_boot_bot(probe, tpl_grad, tw, th)
        rig_stand_h = max(120.0, p_ybot - p_htop)
        rig_scale = TARGET_STAND_H / rig_stand_h
        print(f"  Canonical Rig idle(0) raw span={rig_stand_h:.1f}px -> rig_scale={rig_scale:.4f} (locks hair_top={TARGET_HAIR_TOP}, foot={BASELINE_Y}!)")

        # Bake 100% canonical rig frames: grounded frames pinned cleanly on y=178; passing/hop keep natural lift!
        rig_map = {
            0: ("walk", 0.00, BASELINE_Y, True),
            1: ("walk", 0.16, BASELINE_Y - 3, True),
            2: ("walk", 0.32, BASELINE_Y, True),
            6: ("escape", 0.00, BASELINE_Y, True),
            7: ("escape", 0.11, BASELINE_Y - 4, True),
            8: ("escape", 0.22, BASELINE_Y, True),
            9: ("idle", 0.00, BASELINE_Y, True),
            10: ("idle", 0.45, BASELINE_Y, True),
            11: ("idle", 0.85, BASELINE_Y, True),
            15: ("victory", 0.00, BASELINE_Y, True),
            16: ("victory", 0.28, BASELINE_Y - 12, True),
            17: ("victory", 0.56, BASELINE_Y, True),
        }
        for fi, (cn, t, fy, anch) in rig_map.items():
            rig_cells[fi] = _render_rig_cell(skel, rig_atlas, rig_frames, cn, t, rig_scale=rig_scale, foot_y=fy, anchor_feet=anch)
        # Reconstruct fi=12 (two-handed swing windup) unclipped & locked to TARGET_HAIR_TOP..BASELINE_Y!
        rig_cells[12] = _build_unclipped_dk_swing_12(head_tpl)

    # Scale head_tpl to match the exact TARGET_STAND_H upright standard for head-locked non-upright frames!
    if abs(rig_scale - 1.0) > 1e-4:
        std_head_tpl = head_tpl.resize((int(round(tw * rig_scale)), int(round(th * rig_scale))), Image.LANCZOS)
        std_tw, std_th = std_head_tpl.size
        std_tpl_grad = _grad_mag(std_head_tpl)
    else:
        std_tw, std_th, std_tpl_grad = tw, th, tpl_grad

    if patch_rig_only:
        out = orig.copy()
        summary = {"name": name, "median_scale": 1.0, "replaced_rig": sorted(rig_cells.keys()), "scales": {}}
        for fi in range(COLS * ROWS):
            r, c = fi // COLS, fi % COLS
            if fi in rig_cells:
                out.paste(rig_cells[fi], (c * CW, r * CH))
                summary["scales"][fi] = "FIX" if fi == 12 else "RIG"
            else:
                cell = orig.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
                if np.count_nonzero(np.array(cell)[:, :, 3] > 30) >= 50:
                    summary["scales"][fi] = "KEEP"
    else:
        # Standing upright triplets MUST lock silver-hair top to TARGET_HAIR_TOP & boots to BASELINE_Y!
        # Non-upright triplets (jump_slash 3-5, dying 24-26, sleep 39-41, dead 48-50) lock head size to standard!
        non_upright_bases = {3, 24, 39, 48}
        dead_indices = {48, 49, 50}
        airborne_indices = {4}
        hop_indices = {43}  # evade mid-dodge hop keeps scale of fi=42/44

        measured: dict[int, tuple[float, float, float, float, float]] = {}
        head_scales_for_med = []

        for fi in range(COLS * ROWS):
            if fi in rig_cells:
                continue
            r, c = fi // COLS, fi % COLS
            cell = orig.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
            if np.count_nonzero(np.array(cell)[:, :, 3] > 30) < 50:
                continue
            if fi in dead_indices:
                continue
            htop, ybot, hcx, hsc, ncc = _measure_hair_top_and_boot_bot(cell, std_tpl_grad, std_tw, std_th)
            measured[fi] = (htop, ybot, hcx, hsc, ncc)
            if ncc >= 0.45:
                head_scales_for_med.append(hsc)

        med_head_scale = float(np.median(head_scales_for_med)) if head_scales_for_med else 1.0
        print(f"  Median standard head scale: {med_head_scale:.3f} (n={len(head_scales_for_med)})")

        triplet_scale: dict[int, float] = {}
        triplet_hcx_med: dict[int, float] = {}
        lunge_bases = {21}  # attack3 intentionally steps forward/back
        for base in range(0, 51, 3):
            trio = [fi for fi in (base, base + 1, base + 2) if fi in measured]
            if not trio:
                continue
            hcxs = [measured[fi][2] for fi in trio if measured[fi][4] >= 0.45]
            if hcxs:
                triplet_hcx_med[base] = float(np.median(hcxs))
            if base in non_upright_bases:
                # Non-upright (crouch/jump/sleep): lock head scale uniformly to standard!
                vals = [max(0.76, min(1.10, measured[fi][3])) for fi in trio if measured[fi][4] >= 0.45]
                use_sc = float(np.median(vals)) if vals else med_head_scale
                if base == 3:
                    # jump_slash has perspective action crop; cap near med_head_scale so sword/feet never bloat or clip!
                    use_sc = min(use_sc, med_head_scale + 0.02)
                for fi in trio:
                    triplet_scale[fi] = use_sc
            else:
                # Standing upright motion: lock exact standing span (boot_bot - crown_top) == TARGET_STAND_H!
                spans = []
                for fi in trio:
                    if fi in hop_indices:
                        continue
                    htop, ybot, _cx, _hsc, ncc = measured[fi]
                    sp = ybot - htop
                    if 125.0 <= sp <= 190.0 and ncc >= 0.40:
                        spans.append(sp)
                base_sc = (TARGET_STAND_H / float(np.median(spans))) if spans else med_head_scale
                base_sc = max(0.76, min(1.12, base_sc))
                for fi in trio:
                    if fi in hop_indices:
                        triplet_scale[fi] = base_sc
                    else:
                        htop, ybot, _cx, _hsc, ncc = measured[fi]
                        sp = ybot - htop
                        if 125.0 <= sp <= 190.0 and ncc >= 0.40:
                            fine_sc = TARGET_STAND_H / sp
                            # Keep within ±5% of triplet base_sc so intra-triplet proportions stay rock steady
                            triplet_scale[fi] = max(base_sc * 0.95, min(base_sc * 1.05, fine_sc))
                        else:
                            triplet_scale[fi] = base_sc

        out = Image.new("RGBA", orig.size, (0, 0, 0, 0))
        summary = {"name": name, "median_scale": round(med_head_scale, 3), "replaced_rig": sorted(rig_cells.keys()), "scales": {}}

        for fi in range(COLS * ROWS):
            r, c = fi // COLS, fi % COLS
            if fi in rig_cells:
                out.alpha_composite(rig_cells[fi], (c * CW, r * CH))
                summary["scales"][fi] = "FIX" if fi == 12 else "RIG"
                continue

            cell = orig.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
            if np.count_nonzero(np.array(cell)[:, :, 3] > 30) < 50:
                continue

            if fi in dead_indices:
                sc = max(0.78, min(1.06, med_head_scale))
                placed = _place_scaled_cell(cell, sc, CW * 0.5, anchor_feet=True)
                out.alpha_composite(placed, (c * CW, r * CH))
                summary["scales"][fi] = round(sc, 3)
                continue

            htop, ybot, hcx, _hsc, ncc = measured[fi]
            sc_use = triplet_scale.get(fi, med_head_scale)
            base = (fi // 3) * 3
            hcx_use = CW * 0.5 if ncc < 0.36 else hcx
            if base not in lunge_bases and base in triplet_hcx_med and abs(hcx_use - triplet_hcx_med[base]) > 14.0:
                hcx_use = triplet_hcx_med[base]
            anchor_feet = fi not in airborne_indices
            t_htop = 8.0 if fi in airborne_indices else float(TARGET_HAIR_TOP)
            placed = _place_scaled_cell(
                cell, sc_use, hcx_use, anchor_feet=anchor_feet, htop=htop, target_htop=t_htop, target_hcx=96.0
            )
            # Re-proportion triplets whose original art has oversized heads relative to body (attack3, transform, abnormal)
            if use_rig_loops and base in (21, 30, 33):
                hb_params = {
                    21: (0.925, 1.065),
                    30: (0.927, 1.117),
                    33: (0.927, 1.117),
                }
                sh_p, sb_p = hb_params[base]
                rc_dx = 42.0 if fi == 21 else None
                placed = _reproportion_head_body(
                    placed, std_tpl_grad, std_tw, std_th, s_head=sh_p, s_body=sb_p, right_clip_dx=rc_dx
                )
            out.alpha_composite(placed, (c * CW, r * CH))
            summary["scales"][fi] = round(sc_use, 3)
            if fi % 3 == 0:
                print(f"    triplet {fi:2d}-{fi+2:2d}: scale={sc_use:.3f} (span0={ybot-htop:.1f} -> {(ybot-htop)*sc_use:.1f})")

    # Post-check: measure final hair_top, chin_y & foot_bot across ALL upright standing frames!
    print(f"  --- Final upright height & head-body audit (crown={TARGET_HAIR_TOP}, chin={TARGET_CHIN_Y:.0f}, boot={BASELINE_Y}) ---")
    upright_check = [0, 2, 6, 8, 9, 12, 13, 14, 15, 18, 21, 22, 23, 27, 30, 31, 32, 33, 34, 35, 36, 42, 45]
    for fi in upright_check:
        r, c = fi // COLS, fi % COLS
        cell = out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
        ht, yb, cx_, sc_, _n = _measure_hair_top_and_boot_bot(cell, std_tpl_grad, std_tw, std_th)
        chin_y = _detect_face_chin(np.array(cell), cx_, ht, std_tw / max(0.5, sc_), ht + std_th / max(0.5, sc_))
        print(
            f"    fi={fi:2d}: crown={ht:4.1f}({ht-TARGET_HAIR_TOP:+4.1f})  "
            f"chin={chin_y:5.1f}({chin_y-TARGET_CHIN_Y:+4.1f})  boot={yb:5.1f}  "
            f"H/B={chin_y-ht:4.1f}/{yb-chin_y:4.1f}"
        )

    # Render crisp QA sheet (9x6 full overview + y=22 head top, y=111 cyan head-body line, y=178 green foot baseline)
    if qa_out is not None:
        qa = Image.new("RGBA", (COLS * 128, ROWS * 128), (22, 28, 40, 255))
        qd = ImageDraw.Draw(qa)
        for r in range(ROWS):
            for c in range(COLS):
                cell = out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH)).resize((128, 128), Image.LANCZOS)
                qa.alpha_composite(cell, (c * 128, r * 128))
                by = int(round(BASELINE_Y * 128 / CH))
                cy_ = int(round(TARGET_CHIN_Y * 128 / CH))
                ty = int(round(TARGET_HAIR_TOP * 128 / CH))
                qd.line([(c * 128, r * 128 + by), ((c + 1) * 128, r * 128 + by)], fill=(80, 240, 170, 130))
                qd.line([(c * 128, r * 128 + cy_), ((c + 1) * 128, r * 128 + cy_)], fill=(56, 225, 255, 135))
                qd.line([(c * 128, r * 128 + ty), ((c + 1) * 128, r * 128 + ty)], fill=(255, 210, 100, 120))
                fi = r * COLS + c
                tag = summary["scales"].get(fi, "")
                if tag != "":
                    qd.text((c * 128 + 4, r * 128 + 2), f"{fi}:{tag}", fill=(210, 225, 245, 220))
        qa.save(qa_out, "PNG")
        print(f"  Saved QA sheet: {qa_out.name}")

    if write:
        out.save(sv_path, "PNG")
        normal_im = generate_sprite_normal_map(out, CW, CH)
        normal_im.save(norm_path, "PNG")
        print(f"  Wrote {sv_path.name} and regenerated {norm_path.name}!")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", choices=("dk", "am", "fm", "all"), default="all")
    parser.add_argument("--patch-rig-only", action="store_true")
    parser.add_argument("--source-path", type=Path, default=None)
    args = parser.parse_args()
    write = not args.dry_run

    rig_atlas = Image.open(RIG_DIR / "dragon_knight_parts.png").convert("RGBA")
    import json
    rig_frames = json.loads((RIG_DIR / "dragon_knight_parts_sheet.json").read_text(encoding="utf-8"))["frames"]
    hf = rig_frames[0]
    dk_head_tpl = rig_atlas.crop((hf["x"], hf["y"], hf["x"] + hf["width"], hf["y"] + hf["height"])).copy()

    if args.only in ("dk", "all"):
        normalize_sheet(
            "Dragon Knight (Hybrid 9x6)",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Dragon_Knight/dragon_knight_battle.png",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Dragon_Knight/dragon_knight_battle_normal.png",
            source_path=args.source_path,
            use_rig_loops=True,
            patch_rig_only=args.patch_rig_only,
            head_tpl=dk_head_tpl,
            qa_out=ART / "qa_dk_sv_hybrid_9x6.png",
            write=write,
        )
    if args.only in ("am", "all"):
        normalize_sheet(
            "Astral Mage (SV 9x6)",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Astral_Mage/astral_mage_battle.png",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Astral_Mage/astral_mage_battle_normal.png",
            use_rig_loops=False,
            qa_out=ART / "qa_am_sv_norm_9x6.png",
            write=write,
        )
    if args.only in ("fm", "all"):
        normalize_sheet(
            "Flame Mage (SV 9x6)",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Flame_Mage/flame_mage_battle.png",
            REPO / "asset_library/sv_actors/Asteria_Priconne_Flame_Mage/flame_mage_battle_normal.png",
            use_rig_loops=False,
            qa_out=ART / "qa_fm_sv_norm_9x6.png",
            write=write,
        )


if __name__ == "__main__":
    main()
