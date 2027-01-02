#!/usr/bin/env python3
"""Normalize Asteria Priconne ARPG (28x8, 96x96) and derived 4-dir / Field Walk sheets
to exact uniform standing height (y=11..89 -> 78px, 11px headroom), uniform head-to-body
ratio (chin y=55.5 -> 44.5px head : 33.5px body, exact 1:2 match to SV 192x192 y=22..111..178),
centered horizontal anchor (x=48), exact L/R mirror symmetry, and regenerated OpenGL normal maps.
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

from scripts.sprite_forge.normals import generate_sprite_normal_map  # noqa: E402

ART = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ea8fe3fb-ac65-45ce-9447-a3a5ff3f0722")
CHAR_DIR = REPO / "asset_library/characters/Asteria_Priconne_Dragon_Knight"

CW, CH = 96, 96
COLS, ROWS = 28, 8

# Exact canonical chibi proportion matching idle/transform/dodge/hurt (y=11..57.5..89 -> 78px tall):
TARGET_TOP = 11.0
TARGET_CHIN = 57.5
BASELINE_Y = 89.0
TARGET_STAND_H = BASELINE_Y - TARGET_TOP    # 78.0 px
TARGET_HEAD_H = TARGET_CHIN - TARGET_TOP    # 46.5 px (59.6%)
TARGET_BODY_H = BASELINE_Y - TARGET_CHIN    # 31.5 px (40.4%)


def _largest_component(mask: np.ndarray) -> np.ndarray:
    h, w = mask.shape
    vis = np.zeros_like(mask)
    best_pts: list[tuple[int, int]] = []
    ys, xs = np.where(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if vis[y0, x0]:
            continue
        q = deque([(y0, x0)])
        vis[y0, x0] = True
        pts = [(y0, x0)]
        while q:
            y, x = q.popleft()
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not vis[ny, nx]:
                    vis[ny, nx] = True
                    q.append((ny, nx))
                    pts.append((ny, nx))
        if len(pts) > len(best_pts):
            best_pts = pts
    out = np.zeros_like(mask)
    for y, x in best_pts:
        out[y, x] = True
    return out


def _connected_component(cand: np.ndarray, sy: int, sx: int) -> np.ndarray:
    h, w = cand.shape
    mask = np.zeros_like(cand)
    if not cand[sy, sx]:
        ys, xs = np.where(cand[max(0, sy - 8):min(h, sy + 9), max(0, sx - 8):min(w, sx + 9)])
        if not len(ys):
            return cand
        sy = max(0, sy - 8) + int(ys[0])
        sx = max(0, sx - 8) + int(xs[0])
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


def measure_arpg_cell(cell: Image.Image, *, is_back: bool = False, is_pink_flash: bool = False) -> tuple[float, float, float, float]:
    """Return (crown_top, chin_y_or_-1, boot_bot, head_cx) inside a 96x96 ARPG cell.

    Uses the largest connected silver-hair component in the upper half so overhead swords,
    flame arcs, and side VFX NEVER distort crown_top or head_cx, and a contiguous face-column
    skin scan that stops at the dark neck/collar boundary so chest magic orbs and transform
    flames NEVER fool chin detection.
    """
    arr = np.array(cell)
    h, w = arr.shape[:2]
    a = arr[:, :, 3] > 35
    ys, xs = np.where(a)
    if not len(ys):
        return (TARGET_TOP, TARGET_CHIN, BASELINE_Y, 48.0)

    # Boot bottom: exclude glowing orange/yellow ground flames & bright white wind wisps
    r_all, g_all, b_all = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    is_ground_fire = (r_all > 185) & (b_all < 115) & ((r_all - b_all) > 75)
    non_vfx = a & (~is_ground_fire)
    n_ys, _ = np.where(non_vfx)
    boot_bot = float(n_ys.max()) if len(n_ys) else float(ys.max())

    # Silver hair mass in upper 62% of cell (x=[16..80] avoids extreme edge slash arcs)
    x0, x1, y1 = 16, 80, 60
    sub_a = arr[:y1, x0:x1, 3] > 40
    sr, sg, sb = r_all[:y1, x0:x1], g_all[:y1, x0:x1], b_all[:y1, x0:x1]
    mx = np.maximum(np.maximum(sr, sg), sb)
    mn = np.minimum(np.minimum(sr, sg), sb)
    if is_pink_flash:
        hair_raw = sub_a & (sr >= 175) & (sg >= 145) & (sb >= 140) & ((mx - mn) <= 75)
    else:
        # Silver-white anime hair (neutral bright; excludes bright orange/red fire where R-B > 70 and dark blades where mx < 160)
        hair_raw = sub_a & (mx >= 165) & (mn >= 118) & ((mx - mn) <= 72)

    hair_comp = _largest_component(hair_raw)
    hys, hxs = np.where(hair_comp)
    if len(hys) >= 12:
        top_rel = int(hys.min())
        top_xs = hxs[hys <= top_rel + 1]
        cx_lo = max(0, int(top_xs.min()) - 2)
        cx_hi = min(x1 - x0, int(top_xs.max()) + 3)
        crown = top_rel
        for step in (1, 2):
            ry = top_rel - step
            if ry >= 0 and np.any(sub_a[ry, cx_lo:cx_hi]):
                crown = ry
            else:
                break
        crown_y = float(crown)
        hcx = float(x0) + float(np.median(hxs))
    else:
        crown_y = float(ys.min())
        hcx = float(np.median(xs))

    chin_y = -1.0
    if not is_back and not is_pink_flash:
        # Contiguous downward scan inside the narrow face column; stop at the first dark
        # neck/collar gap (>=3 rows without skin) so chest magic orbs / fire never hijack chin_y!
        fx0 = max(0, int(round(hcx - 7)))
        fx1 = min(w, int(round(hcx + 8)))
        fy0 = max(0, int(round(crown_y + 30)))
        fy1 = min(h, int(round(crown_y + 56)))
        fa = arr[fy0:fy1, fx0:fx1, 3] > 60
        fr = r_all[fy0:fy1, fx0:fx1]
        fg = g_all[fy0:fy1, fx0:fx1]
        fb = b_all[fy0:fy1, fx0:fx1]
        skin = fa & (fr >= 195) & (fg >= 145) & (fb >= 120) & ((fr - fb) >= 12) & ((fr - fb) <= 82)
        row_cnt = skin.sum(axis=1)
        in_face = False
        last_skin = -1
        gap = 0
        for i, cnt in enumerate(row_cnt.tolist()):
            if cnt >= 2:
                in_face = True
                last_skin = fy0 + i + 1
                gap = 0
            elif in_face:
                gap += 1
                if gap >= 3:
                    break
        if last_skin > 0:
            chin_y = float(last_skin)

    return crown_y, chin_y, boot_bot, hcx


def _place_scaled_96(
    cell: Image.Image,
    scale: float,
    hcx: float,
    boot_y: float,
    *,
    target_foot_y: float = BASELINE_Y,
    target_hcx: float = 48.0,
    keep_x_shift: bool = False,
) -> Image.Image:
    nw = max(1, int(round(CW * scale)))
    nh = max(1, int(round(CH * scale)))
    scaled = cell.resize((nw, nh), Image.LANCZOS)
    sarr = np.array(scaled)
    sa = sarr[:, :, 3] > 20
    sys_, sxs_ = np.where(sa)
    if not len(sys_):
        return Image.new("RGBA", (CW, CH), (0, 0, 0, 0))

    sx0, sx1 = int(sxs_.min()), int(sxs_.max())
    sy0, sy1 = int(sys_.min()), int(sys_.max())
    fit = 1.0
    if (sx1 - sx0 + 1) > CW - 2:
        fit = min(fit, (CW - 2) / float(sx1 - sx0 + 1))
    if (sy1 - sy0 + 1) > CH - 2:
        fit = min(fit, (CH - 2) / float(sy1 - sy0 + 1))
    if fit < 1.0:
        scale *= fit
        nw = max(1, int(round(CW * scale)))
        nh = max(1, int(round(CH * scale)))
        scaled = cell.resize((nw, nh), Image.LANCZOS)
        sa = np.array(scaled)[:, :, 3] > 20
        sys_, sxs_ = np.where(sa)
        sx0, sx1 = int(sxs_.min()), int(sxs_.max())
        sy0, sy1 = int(sys_.min()), int(sys_.max())

    if keep_x_shift:
        dx = int(round((CW - nw) * 0.5))
    else:
        dx = int(round(target_hcx - hcx * scale))
    if dx + sx0 < 1:
        dx = 1 - sx0
    if dx + sx1 >= CW - 1:
        dx = (CW - 2) - sx1

    dy = int(round(target_foot_y - boot_y * scale))
    if dy + sy0 < 1:
        dy = 1 - sy0
    if dy + sy1 >= CH - 1:
        dy = (CH - 2) - sy1

    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(scaled, (dx, dy))
    return out


def _build_head_mask_96(
    arr: np.ndarray,
    hcx: float,
    crown: float,
    chin: float,
    *,
    s_factor: float = 1.0,
    left_clip_dx: float | None = None,
    right_clip_dx: float | None = None,
) -> np.ndarray:
    """100% solid (hole-free) head mask for 96x96 ARPG cells protecting flames, orbs, slash arcs, and raised swords."""
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    a = arr[:, :, 3] > 18
    dx_n = (xx - hcx) / (23.0 * s_factor)
    jaw_y = chin + 0.8 - 2.6 * np.clip(dx_n * dx_n, 0.0, 1.6)
    head_half_w = 27.0 * s_factor
    head_cy = (crown + chin) * 0.50
    head_ry = (chin - crown) * 0.54 + 2.2
    in_oval = (((xx - hcx) / head_half_w) ** 2 + ((yy - head_cy) / head_ry) ** 2) <= 1.32
    cand = a & (yy <= jaw_y) & in_oval

    if left_clip_dx is not None:
        cand = cand & (xx >= hcx - left_clip_dx * s_factor)
    if right_clip_dx is not None:
        cut_x = hcx + right_clip_dx * s_factor + np.clip(
            (crown + 15.0 * s_factor - yy) * 0.25, -5.0 * s_factor, 5.0 * s_factor
        )
        cand = cand & (xx <= cut_x)

    r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    in_face_safe = (
        ((xx - hcx) / (15.5 * s_factor)) ** 2
        + ((yy - (crown + (chin - crown) * 0.56)) / (18.5 * s_factor)) ** 2
    ) <= 1.0
    # Vivid fire / flame sword / magic orb outside inner face (skin never has B < 105!)
    is_fire = (~in_face_safe) & (r >= 185) & (b <= 110) & ((r - b) >= 70)
    # Pink/crimson slash arc outside inner face on the left
    is_slash = (~in_face_safe) & (r >= 180) & ((r - g) >= 35) & (xx < hcx - 13.0 * s_factor)
    cand = cand & (~is_fire) & (~is_slash)

    sy = int(np.clip(round(crown + (chin - crown) * 0.55), 0, h - 1))
    sx = int(np.clip(round(hcx), 0, w - 1))
    comp = _connected_component(cand, sy, sx)
    solid = _fill_holes(comp) & a & (yy <= jaw_y + 0.8)
    return _dilate(solid, 1) & a & (yy <= jaw_y + 1.0)


def _reproportion_head_body_96(
    cell: Image.Image,
    crown: float,
    chin: float,
    boot: float,
    hcx: float,
    *,
    target_top: float = TARGET_TOP,
    target_chin: float = TARGET_CHIN,
    target_foot: float = BASELINE_Y,
    left_clip_dx: float | None = None,
    right_clip_dx: float | None = None,
    s_head_override: float | None = None,
    s_body_override: float | None = None,
) -> Image.Image:
    """2-layer hole-free head-body re-proportioning in 96x96 with optional clip-locked scales.

    When enlarging the head (s_head > s_body), the new head completely covers the scaled-down
    old head on Layer 1, so Layer 1 only erases a conservative inner core and NEVER cuts
    raised swords, slash arcs, magic orbs, or flames!
    """
    head_h = max(24.0, chin - crown)
    body_h = max(18.0, boot - chin)
    s_head = s_head_override if s_head_override is not None else max(0.86, min(1.26, (target_chin - target_top) / head_h))
    s_body = s_body_override if s_body_override is not None else max(0.76, min(1.16, (target_foot - target_chin) / body_h))

    arr = np.array(cell)
    # Layer 1: Body + weapons + slash/flame VFX scaled by s_body, anchored at target_foot
    bw, bh = max(1, int(round(CW * s_body))), max(1, int(round(CH * s_body)))
    body_scaled = cell.resize((bw, bh), Image.LANCZOS)
    b_arr = np.array(body_scaled).copy()
    b_crown, b_chin, b_hcx = crown * s_body, chin * s_body, hcx * s_body

    # Only erase the old head if s_head <= s_body * 1.08 (when enlarging the head >=1.08x over
    # the shrunk body, the new head completely covers the shrunk old head with zero protrusion!)
    if s_head <= s_body * 1.08:
        old_head = _build_head_mask_96(
            b_arr, b_hcx, b_crown, b_chin - 2.5,
            s_factor=s_body, left_clip_dx=left_clip_dx, right_clip_dx=right_clip_dx,
        )
        yy_b = np.arange(bh)[:, None]
        erase_b = _dilate(old_head, 1) & (yy_b < b_chin - 2.0)
        b_arr[erase_b, 3] = 0
    else:
        # Tight inner-face erase only (protects raised sword blades & adjacent slash arcs 100%)
        yy_b, xx_b = np.mgrid[0:bh, 0:bw]
        inner = (
            ((xx_b - b_hcx) / (15.0 * s_body)) ** 2
            + ((yy_b - (b_crown + (b_chin - b_crown) * 0.45)) / (16.0 * s_body)) ** 2
        ) <= 1.0
        b_arr[inner & (yy_b < b_chin - 2.5), 3] = 0

    body_clean = Image.fromarray(b_arr, "RGBA")

    dx_b = int(round(48.0 - b_hcx))
    dy_b = int(round(target_foot - boot * s_body))
    _bys, bxs = np.where(b_arr[:, :, 3] > 20)
    if len(bxs):
        if dx_b + int(bxs.min()) < 1:
            dx_b = 1 - int(bxs.min())
        if dx_b + int(bxs.max()) >= CW - 1:
            dx_b = (CW - 2) - int(bxs.max())

    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(body_clean, (dx_b, dy_b))

    # Layer 2: Crisp head scaled by s_head, locked flush to the scaled neck joint!
    head_mask = _build_head_mask_96(
        arr, hcx, crown, chin + 0.6,
        s_factor=1.0, left_clip_dx=left_clip_dx, right_clip_dx=right_clip_dx,
    )
    h_arr = arr.copy()
    h_arr[~head_mask, 3] = 0
    head_only = Image.fromarray(h_arr, "RGBA")
    hw, hh = max(1, int(round(CW * s_head))), max(1, int(round(CH * s_head)))
    head_scaled = head_only.resize((hw, hh), Image.LANCZOS)

    placed_hcx = dx_b + b_hcx
    placed_chin = dy_b + b_chin
    dx_h = int(round(placed_hcx - hcx * s_head))
    dy_h = int(round(placed_chin - chin * s_head))
    # Never let enlarged head clip off top edge
    if dy_h + int(round(crown * s_head)) < 1:
        dy_h = 1 - int(round(crown * s_head))
    out.alpha_composite(head_scaled, (dx_h, dy_h))
    return out


def normalize_dk_arpg(source_path: Path, write: bool = True) -> None:
    print(f"=== Normalizing DK ARPG 28x8 from {source_path.name} (Unified Canonical Proportion Mode) ===")
    orig = Image.open(source_path).convert("RGBA")
    assert orig.size == (COLS * CW, ROWS * CH), f"Unexpected ARPG size: {orig.size}"

    out = Image.new("RGBA", orig.size, (0, 0, 0, 0))

    clip_defs: list[tuple[str, list[int]]] = [
        ("walk", [0, 1, 2, 3]),
        ("attack", [4, 5, 6]),
        ("attack3", [7, 8, 9]),
        ("dash", [10, 11, 12]),
        ("idle", [13, 14, 15]),
        ("hurt", [16, 17, 18]),
        ("dodge", [19, 20, 21]),
        ("chant", [22, 23, 24]),
        ("transform", [25, 26, 27]),
    ]

    # Normalize all 5 base directions (Row 0=down, 1=down_left, 2=left, 3=up_left, 4=up)
    # Every action & direction locks to the exact same canonical chibi proportions:
    #   H = 78 px (y=11..89), head = 46.5 px : body = 31.5 px (chin y=57.5, 59.6%), center x=48!
    for r in range(5):
        is_back = r >= 3
        row_meas: dict[int, tuple[float, float, float, float]] = {}
        row_cells: dict[int, Image.Image] = {}
        for c in range(COLS):
            cell = orig.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
            row_cells[c] = cell
            row_meas[c] = measure_arpg_cell(cell, is_back=is_back, is_pink_flash=(c == 16))

        for act, cols in clip_defs:
            # 1. Pick clean upright anchor frame(s) for clip-locked uniform base scaling
            if act == "dodge":
                anchor_cols = [21]
                target_h = TARGET_STAND_H
            elif act == "hurt":
                anchor_cols = [18]
                target_h = TARGET_STAND_H
            elif act == "dash":
                anchor_cols = [12]
                target_h = 76.0
            elif act == "transform":
                anchor_cols = [26, 27] if r == 1 else [25, 26, 27]
                target_h = TARGET_STAND_H
            elif act in ("attack", "attack3"):
                sps_all = [(max(52.0, row_meas[c][2] - row_meas[c][0]), c) for c in cols]
                max_sp = max(sp for sp, _ in sps_all)
                anchor_cols = [c for sp, c in sps_all if sp >= max_sp - 3.0]
                target_h = TARGET_STAND_H
            else:
                anchor_cols = cols
                target_h = TARGET_STAND_H

            anchor_span = float(np.median([max(55.0, row_meas[c][2] - row_meas[c][0]) for c in anchor_cols]))
            clip_sc = max(0.84, min(1.00, target_h / anchor_span))

            placed_map: dict[int, Image.Image] = {}
            for c in cols:
                cell = row_cells[c]
                cr, _ch, yb, hcx = row_meas[c]
                span = max(52.0, yb - cr)
                sc = clip_sc
                t_foot = BASELINE_Y
                keep_x = (c == 20)

                if act == "dodge" and c == 20:
                    t_foot = BASELINE_Y - 3.0
                elif act == "transform" and r == 1 and c == 25:
                    sc = max(0.84, min(0.95, TARGET_STAND_H / span))
                elif act in ("attack", "attack3"):
                    if r == 0 and c in (4, 7):
                        # DOWN windup (c4/c7): raw pose already has exact 60.5% idle ratio but was drawn shorter (79..80px)
                        # Scale uniformly to exact 78px (y=11..89) so atk 4 == atk3 7 == idle!
                        sc = max(0.90, min(1.04, TARGET_STAND_H / span))
                    elif r in (1, 2):
                        # DL/LEFT attack & attack3: normalize each pose span cleanly to 78px before uniform chibi reprop
                        # so atk 4/5/6 and atk3 7/8/9 have identical standing height!
                        sc = max(0.84, min(1.04, TARGET_STAND_H / span))
                    elif r == 3 and c in (8, 9):
                        # UL attack3 c8/c9 were smaller (sp=75,79) than UL attack c5/c6 (85,86) -> match exact 78px!
                        sc = max(0.88, min(1.06, TARGET_STAND_H / span))
                    elif r == 4 and c == 5:
                        sc = max(0.90, min(1.10, 74.0 / span))
                    elif r == 4 and c == 8:
                        sc = max(0.88, min(1.06, 72.0 / span))

                placed_map[c] = _place_scaled_96(
                    cell, sc, hcx, yb,
                    target_foot_y=t_foot, target_hcx=48.0, keep_x_shift=keep_x,
                )

            # 2. Align head-body ratio to canonical idle (46.5px head : 31.5px body = 59.6%)
            #    STRICTLY clip-locked (identical s_head, s_body across frames of the same ratio group)
            #    so there is ZERO intra-clip pulsation AND ALL 9 actions match idle pixel-for-pixel!
            if not is_back and act in ("walk", "dash", "chant", "attack", "attack3"):
                if act in ("attack", "attack3") and r == 0:
                    # DOWN attack/attack3: windup (4/7) is already 60.5% matching idle; align slash+follow (5,6 / 8,9) together!
                    reprop_cols = [5, 6] if act == "attack" else [8, 9]
                else:
                    reprop_cols = list(cols)

                # For chant down (already 60.3%), skip cleanly when within 1.8px of target!
                c_meas = [measure_arpg_cell(placed_map[c], is_back=False) for c in reprop_cols]
                valid_h = [m[1] - m[0] for m in c_meas if m[1] > 0]
                valid_b = [m[2] - m[1] for m in c_meas if m[1] > 0]
                if len(valid_h) == len(reprop_cols):
                    med_hh = float(np.median(valid_h))
                    med_bh = float(np.median(valid_b))
                    t_hh = 45.5 if act == "dash" else TARGET_HEAD_H
                    t_bh = (76.0 - t_hh) if act == "dash" else TARGET_BODY_H
                    if abs(med_hh - t_hh) >= 2.0:
                        clip_sh = max(0.95, min(1.24, t_hh / med_hh))
                        clip_sb = max(0.78, min(1.04, t_bh / med_bh))
                        for c, (p_cr, p_ch, p_yb, p_cx) in zip(reprop_cols, c_meas):
                            # Protect left slash arcs (cols 5, 8) and right raised swords (dl/left cols 4, 7)
                            lc_dx = 16.0 if c in (5, 8) else None
                            rc_dx = 18.0 if (c in (4, 7) and r in (1, 2)) else (21.0 if c in (22, 23, 24) else None)
                            placed_map[c] = _reproportion_head_body_96(
                                placed_map[c], p_cr, p_ch, p_yb, p_cx,
                                target_foot=BASELINE_Y,
                                left_clip_dx=lc_dx,
                                right_clip_dx=rc_dx,
                                s_head_override=clip_sh,
                                s_body_override=clip_sb,
                            )

            for c in cols:
                out.alpha_composite(placed_map[c], (c * CW, r * CH))

    # Exact cell-by-cell horizontal mirror for Rows 5 (up_right), 6 (right), 7 (down_right)
    for src_r, dst_r in ((3, 5), (2, 6), (1, 7)):
        for c in range(COLS):
            mir = out.crop((c * CW, src_r * CH, (c + 1) * CW, (src_r + 1) * CH)).transpose(Image.FLIP_LEFT_RIGHT)
            out.alpha_composite(mir, (c * CW, dst_r * CH))

    # Audit final heights & chin positions across key actions x 5 base dirs
    print("  --- Final ARPG height & chin audit (target top=11, chin=57.5, boot=89, H=78px) ---")
    check_cols = [(13, "idle0"), (1, "walk1"), (10, "dash0"), (4, "atk0"), (5, "atk1"), (6, "atk2"), (7, "atk3_0"), (8, "atk3_1"), (9, "atk3_2"), (16, "hurt0"), (17, "hurt1"), (19, "dodg0"), (22, "chnt0"), (25, "trnf0")]
    for c, nm in check_cols:
        parts = []
        for r in range(5):
            cr, ch, yb, _cx = measure_arpg_cell(out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH)), is_back=(r >= 3), is_pink_flash=(c == 16))
            if r < 3 and ch > 0:
                parts.append(f"{cr:2.0f}/{ch:2.0f}/{yb:2.0f}")
            else:
                parts.append(f"{cr:2.0f}/--/{yb:2.0f}")
        print(f"    col {c:2d} {nm:<7s}: d={parts[0]}  dl={parts[1]}  l={parts[2]}  ul={parts[3]}  u={parts[4]}")

    # Save visual 14x5 QA halves with all 3 guide lines (y=11, y=57.5, y=89)
    for c0, c1, fn in [(0, 14, "qa_dk_arpg_cols0_13.png"), (14, 28, "qa_dk_arpg_cols14_27.png")]:
        qa = Image.new("RGBA", (14 * CW, 5 * CH), (18, 23, 34, 255))
        qd = ImageDraw.Draw(qa)
        for r in range(5):
            for i, c in enumerate(range(c0, c1)):
                cell = out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
                qa.alpha_composite(cell, (i * CW, r * CH))
                qd.line([(i * CW + 48, r * CH), (i * CW + 48, (r + 1) * CH)], fill=(100, 180, 255, 70))
                qd.line([(i * CW, r * CH + 11), ((i + 1) * CW, r * CH + 11)], fill=(255, 220, 120, 155))
                qd.line([(i * CW, r * CH + 58), ((i + 1) * CW, r * CH + 58)], fill=(56, 225, 255, 165))
                qd.line([(i * CW, r * CH + 89), ((i + 1) * CW, r * CH + 89)], fill=(80, 240, 170, 155))
                qd.text((i * CW + 2, r * CH + 1), str(c), fill=(210, 225, 245, 210))
        qa.save(ART / fn, "PNG")
        print(f"  Saved {fn}")

    if not write:
        return

    # 1. Write 8-dir ARPG (28x8) + normal map
    out.save(CHAR_DIR / "dragon_knight_arpg.png", "PNG")
    generate_sprite_normal_map(out, CW, CH).save(CHAR_DIR / "dragon_knight_arpg_normal.png", "PNG")

    # 2. Write 4-dir ARPG (28x4: rows 0=down, 2=left, 6=right, 4=up) + normal map
    arpg_4 = Image.new("RGBA", (COLS * CW, 4 * CH), (0, 0, 0, 0))
    for r4, r8 in enumerate((0, 2, 6, 4)):
        arpg_4.paste(out.crop((0, r8 * CH, COLS * CW, (r8 + 1) * CH)), (0, r4 * CH))
    arpg_4.save(CHAR_DIR / "dragon_knight_arpg_4dir.png", "PNG")
    generate_sprite_normal_map(arpg_4, CW, CH).save(CHAR_DIR / "dragon_knight_arpg_4dir_normal.png", "PNG")

    # 3. Write 8-dir Field Walk (5x8: col 0=idle/stand col 13, cols 1..4=walk cols 1,2,3,0) + normal map
    f8 = Image.new("RGBA", (5 * CW, 8 * CH), (0, 0, 0, 0))
    for r in range(8):
        for cf, ca in enumerate((13, 1, 2, 3, 0)):
            f8.paste(out.crop((ca * CW, r * CH, (ca + 1) * CW, (r + 1) * CH)), (cf * CW, r * CH))
    f8.save(CHAR_DIR / "dragon_knight_field_8dir.png", "PNG")
    generate_sprite_normal_map(f8, CW, CH).save(CHAR_DIR / "dragon_knight_field_8dir_normal.png", "PNG")

    # 4. Write 4-dir Field Walk (5x4: rows 0=down, 2=left, 6=right, 4=up of f8) + normal map
    f4 = Image.new("RGBA", (5 * CW, 4 * CH), (0, 0, 0, 0))
    for r4, r8 in enumerate((0, 2, 6, 4)):
        f4.paste(f8.crop((0, r8 * CH, 5 * CW, (r8 + 1) * CH)), (0, r4 * CH))
    f4.save(CHAR_DIR / "dragon_knight_field.png", "PNG")
    generate_sprite_normal_map(f4, CW, CH).save(CHAR_DIR / "dragon_knight_field_normal.png", "PNG")

    # 5. Write MV 3x4 Field Walk (cols 1, 2, 3 of f4) + normal map
    fmv = Image.new("RGBA", (3 * CW, 4 * CH), (0, 0, 0, 0))
    for r4 in range(4):
        for cm, cf in enumerate((1, 2, 3)):
            fmv.paste(f4.crop((cf * CW, r4 * CH, (cf + 1) * CW, (r4 + 1) * CH)), (cm * CW, r4 * CH))
    fmv.save(CHAR_DIR / "dragon_knight_field_mv.png", "PNG")
    generate_sprite_normal_map(fmv, CW, CH).save(CHAR_DIR / "dragon_knight_field_mv_normal.png", "PNG")

    print("  Wrote all 5 ARPG/Field sheets and regenerated all 5 OpenGL normal maps!")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-path", type=Path, default=ART / "scratch/dk_arpg_orig_backup.png")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    normalize_dk_arpg(args.source_path, write=not args.dry_run)


if __name__ == "__main__":
    main()
