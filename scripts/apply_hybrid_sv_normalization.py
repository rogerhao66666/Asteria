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
TARGET_STAND_H = float(BASELINE_Y - TARGET_HAIR_TOP)  # 156.0 px uniform standing height (22px headroom!)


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
    """Reconstruct Dragon Knight swing windup (fi=12) at EXACT crown_top=TARGET_HAIR_TOP & boot_bot=178 with unclipped sword."""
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

    # Measure EXACT crown top (silver hair + outline) & boot bottom on c0_body!
    barr = np.array(c0_body)
    bys, _bxs = np.where(barr[:, :, 3] > 40)
    raw_crown = _find_crown_top_in_box(barr, 100, 250, 50, 230)
    raw_hair_top = raw_crown if raw_crown is not None else float(bys.min())
    raw_boot_bot = float(bys.max())
    raw_stand_h = raw_boot_bot - raw_hair_top
    # Exact scale so hair crown lands on TARGET_HAIR_TOP and boots land on y=178!
    exact_sc = TARGET_STAND_H / raw_stand_h

    # 3. Composite unclipped greatsword BEHIND hands & hair at diagonal upper-left (-44°) so tip stays well inside cell!
    ga = split_grid(flood_remove_white(Image.open(latest("dk_rig_parts_a_2x2"))), 2, 2)
    raw_sword = ga[1][1]
    sw_w = 220
    sw_h = int(round(raw_sword.height * (sw_w / raw_sword.width)))
    sword_hi = raw_sword.resize((sw_w, sw_h), Image.LANCZOS)

    pad_l, pad_t = 140, 60
    work = Image.new("RGBA", (c0.width + pad_l + 20, c0.height + pad_t), (0, 0, 0, 0))
    diag = int(np.ceil(np.hypot(sw_w, sw_h) * 2)) + 4
    tmp = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
    cx, cy = diag // 2, diag // 2
    tmp.alpha_composite(sword_hi, (int(round(cx - sw_w * 0.80)), int(round(cy - sw_h * 0.50))))
    rot_sw = tmp.rotate(-44.0, resample=Image.BICUBIC, expand=False)
    work.alpha_composite(rot_sw, (int(round(pad_l + 52 - cx)), int(round(pad_t + 236 - cy))))
    work.alpha_composite(c0_body, (pad_l, pad_t))

    # Scale whole work canvas by exact_sc and align boots squarely to BASELINE_Y=178 (hair crown lands on TARGET_HAIR_TOP!)
    nw = max(1, int(round(work.width * exact_sc)))
    nh = max(1, int(round(work.height * exact_sc)))
    scaled = work.resize((nw, nh), Image.LANCZOS)
    # Head horizontal center in raw c0 is ~166 -> pad_l + 166
    hcx_scaled = (pad_l + 166.0) * exact_sc
    boot_scaled = (pad_t + raw_boot_bot) * exact_sc
    dx = int(round(100.0 - hcx_scaled))
    dy = int(round(BASELINE_Y - boot_scaled))
    # Ensure left/top edges never clip sword tip
    sarr = np.array(scaled)
    sys_, sxs_ = np.where(sarr[:, :, 3] > 20)
    if dx + int(sxs_.min()) < 2:
        dx = 2 - int(sxs_.min())
    if dy + int(sys_.min()) < 2:
        dy = 2 - int(sys_.min())
    out = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    out.alpha_composite(scaled, (dx, dy))
    return out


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

    if head_tpl is None:
        head_tpl = _extract_idle_head_template(orig, fi=9)
    tw, th = head_tpl.size
    tpl_grad = _grad_mag(head_tpl)
    print(f"  Head template: {tw}x{th} (rig_loops={use_rig_loops})")

    rig_cells: dict[int, Image.Image] = {}
    rig_scale = 1.0
    if use_rig_loops:
        rig_atlas = Image.open(RIG_DIR / "dragon_knight_parts.png").convert("RGBA")
        import json
        rig_frames = json.loads((RIG_DIR / "dragon_knight_parts_sheet.json").read_text(encoding="utf-8"))["frames"]
        skel = load_skeleton(RIG_DIR / "dragon_knight_skeleton.json")
        # Measure exact standing height of rig idle(t=0) and scale so hair top touches EXACTLY TARGET_HAIR_TOP!
        probe = _render_rig_cell(skel, rig_atlas, rig_frames, "idle", 0.0, rig_scale=1.0, foot_y=BASELINE_Y)
        p_htop, p_ybot, _p_cx, _p_sc, _p_ncc = _measure_hair_top_and_boot_bot(probe, tpl_grad, tw, th)
        rig_stand_h = max(120.0, p_ybot - p_htop)
        rig_scale = TARGET_STAND_H / rig_stand_h
        print(f"  Rig idle(0) raw span={rig_stand_h:.1f}px -> rig_scale={rig_scale:.4f} (locks hair_top={TARGET_HAIR_TOP}, foot={BASELINE_Y}!)")

        # Bake verified 2-bone IK rig frames: grounded frames pinned cleanly on y=178; passing/hop keep natural lift!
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
            out.alpha_composite(placed, (c * CW, r * CH))
            summary["scales"][fi] = round(sc_use, 3)
            if fi % 3 == 0:
                print(f"    triplet {fi:2d}-{fi+2:2d}: scale={sc_use:.3f} (span0={ybot-htop:.1f} -> {(ybot-htop)*sc_use:.1f})")

    # Post-check: measure final hair_top & foot_bot across ALL upright standing frames!
    print(f"  --- Final upright height audit (target hair_top={TARGET_HAIR_TOP}, boot_bot={BASELINE_Y}, span={TARGET_STAND_H:.0f}px) ---")
    upright_check = [0, 2, 6, 8, 9, 12, 13, 14, 15, 18, 21, 27, 30, 33, 36, 42, 45]
    for fi in upright_check:
        r, c = fi // COLS, fi % COLS
        cell = out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH))
        ht, yb, _cx, _sc, _n = _measure_hair_top_and_boot_bot(cell, std_tpl_grad, std_tw, std_th)
        print(f"    fi={fi:2d}: hair_top={ht:4.1f} (err={ht-TARGET_HAIR_TOP:+4.1f})  boot_bot={yb:5.1f}  height={yb-ht:5.1f}")

    # Render crisp QA sheet (9x6 full overview + exact y=12 orange line & y=178 green line)
    if qa_out is not None:
        qa = Image.new("RGBA", (COLS * 128, ROWS * 128), (22, 28, 40, 255))
        qd = ImageDraw.Draw(qa)
        for r in range(ROWS):
            for c in range(COLS):
                cell = out.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH)).resize((128, 128), Image.LANCZOS)
                qa.alpha_composite(cell, (c * 128, r * 128))
                by = int(round(BASELINE_Y * 128 / CH))
                ty = int(round(TARGET_HAIR_TOP * 128 / CH))
                qd.line([(c * 128, r * 128 + by), ((c + 1) * 128, r * 128 + by)], fill=(80, 240, 170, 125))
                qd.line([(c * 128, r * 128 + ty), ((c + 1) * 128, r * 128 + ty)], fill=(255, 200, 90, 110))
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
