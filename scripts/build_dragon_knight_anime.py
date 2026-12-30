#!/usr/bin/env python3
"""Build Smooth High-Res Anime Q-Style Dragon Knight Hero + RPG Maker 8-Expression Faces.

Exports a complete smooth-scaling (`scaling: "smooth"`) vertical slice for Asteria:
1. 01_hero_field/: 96x96 smooth anime 4x4 overworld walk sheet + 3x4 RPG Maker MV
   `$dragon_knight.png` + OpenGL Y-up normal maps + dual Asteria JSONs.
2. 02_hero_faces/: RPG Maker MV/MZ 4x2 8-expression portrait sheets at both standard
   MV size (576x288, 144x144/face) and HD Asteria size (1024x512, 256x256/face) plus
   individual named portraits and atlas/sheet JSONs.
3. 04_hero_battle/: 192x192 smooth anime Q-style 9x6 RPG Maker MV `sv_actors` sheet
   (18 motions x 3 frames = 54 frames) + dedicated smooth 4f/6f action strips
   (swing, jump_slash, evade, walk, dragon-flame sword enchant skill) + normal maps.
4. 06_vfx_amber_slash/: 192x192 smooth luminous forward-sweeping crescent slash (6f)
   and forward-flying Dragon-Flame sword wave (4f), zero border clip.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from build_dragon_knight_hero import (
    MV_SV_MOTIONS,
    _assert_zero_border_clip,
    _defringe_flame_magenta,
    _motion_frame_indices,
    _slice_grid_auto,
)
from build_hd2d_vertical_slice import _find_master, _shift_cell
from sprite_forge.asteria_export import (
    build_battle_combatant_dual_export,
    build_character_dual_export,
    build_vfx_dual_export,
    stable_uuid,
    write_json,
    write_qa_envelope,
)
from sprite_forge.normals import generate_sprite_normal_map
from sprite_forge.pixel_ops import chroma_key_clean, opaque_bbox

from asteria.assets.rpg_maker_mv.images import RPGMakerMVImporter

FACE_EXPRESSIONS = (
    "neutral",
    "happy",
    "battle_shout",
    "serious",
    "surprised",
    "hurt",
    "sad",
    "awakened_flame",
)


def _defringe_smooth_magenta(im: Image.Image) -> Image.Image:
    """Clean faint #FF00FF edge spill from smooth anti-aliased anime sprite boundaries."""
    out = im.copy()
    w, h = out.size
    px = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            # Drop ultra-faint stray alpha dust
            if a < 14:
                px[x, y] = (0, 0, 0, 0)
                continue
            # Remove residual magenta spill (R and B both strongly exceed G)
            if r > g + 30 and b > g + 30:
                if a < 140:
                    px[x, y] = (0, 0, 0, 0)
                else:
                    # Pull magenta-tinted semi-transparent edges toward neutral dark lineart
                    avg_l = int(0.35 * r + 0.50 * g + 0.15 * b)
                    dark = max(14, min(72, avg_l // 2))
                    px[x, y] = (dark, dark, min(88, dark + 8), min(255, int(a * 0.85)))
    return out


def _smooth_downscale_sheet(
    cells_matted: list[Image.Image],
    cell_w: int,
    cell_h: int,
    *,
    ref_body_height: int,
    preserve_flight: bool = False,
    bottom_margin: int = 6,
    ref_index: int = -1,
    align_feet: bool = False,
    flame_defringe: bool = False,
) -> list[Image.Image]:
    """Smooth anti-aliased LANCZOS downscale keeping unified scale, flight height, and feet."""
    cleaned: list[Image.Image] = []
    for c in cells_matted:
        c2 = _defringe_flame_magenta(c) if flame_defringe else c
        cleaned.append(_defringe_smooth_magenta(c2))

    boxes = [opaque_bbox(im, alpha_min=36) for im in cleaned]
    valid_boxes = [b for b in boxes if b is not None]
    if not valid_boxes:
        return [Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0)) for _ in cleaned]

    ref_box = boxes[ref_index] or valid_boxes[0]
    ref_h = max(1, ref_box[3] - ref_box[1])
    scale = ref_body_height / ref_h

    max_w = cell_w - 8
    max_h = cell_h - bottom_margin - 6
    for b in valid_boxes:
        bw, bh = b[2] - b[0], b[3] - b[1]
        if bw * scale > max_w:
            scale = min(scale, max_w / max(1, bw))
        if bh * scale > max_h:
            scale = min(scale, max_h / max(1, bh))

    ground_y_src = max(b[3] for b in valid_boxes)
    out_cells: list[Image.Image] = []
    for im, b in zip(cleaned, boxes):
        if b is None:
            out_cells.append(Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0)))
            continue
        crop = im.crop(b)
        tw = max(8, int(round(crop.width * scale)))
        th = max(8, int(round(crop.height * scale)))
        # Premultiplied-alpha-like clean LANCZOS resize + gentle unsharp crispness for anime ink
        down = crop.resize((tw, th), Image.Resampling.LANCZOS)
        down = _defringe_smooth_magenta(down)
        if flame_defringe:
            down = _defringe_flame_magenta(down)

        canvas = Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0))
        if align_feet:
            dpx = down.load()
            band_y0 = max(0, th - max(6, th // 12))
            foot_xs = [x for y in range(band_y0, th) for x in range(tw) if dpx[x, y][3] > 64]
            if foot_xs:
                foot_mid = (min(foot_xs) + max(foot_xs)) // 2
                ox = (cell_w // 2) - foot_mid
            else:
                ox = (cell_w - tw) // 2
            ox = max(2, min(cell_w - tw - 2, ox))
        else:
            ox = (cell_w - tw) // 2

        if preserve_flight:
            lift_src = max(0, ground_y_src - b[3])
            lift_px = int(round(lift_src * scale))
            oy = cell_h - bottom_margin - th - lift_px
            oy = max(2, min(cell_h - bottom_margin - th, oy))
        else:
            oy = max(2, cell_h - bottom_margin - th)

        canvas.paste(down, (ox, oy), down)
        out_cells.append(canvas)
    return out_cells


def _smooth_breath_frame(cell: Image.Image, dy: int = 2) -> Image.Image:
    """Create a subtle smooth breathing idle frame (gentle vertical squash of upper torso)."""
    w, h = cell.size
    box = opaque_bbox(cell, alpha_min=32)
    if not box:
        return cell.copy()
    x0, y0, x1, y1 = box
    bh = y1 - y0
    if bh < 16:
        return cell.copy()
    # Keep bottom 22% (boots) locked to floor; compress upper 78% by dy pixels smoothly
    split_y = y1 - max(4, int(bh * 0.22))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    lower = cell.crop((0, split_y, w, h))
    upper = cell.crop((0, y0, w, split_y))
    new_uh = max(4, upper.height - dy)
    upper_sq = upper.resize((w, new_uh), Image.Resampling.LANCZOS)
    out.paste(lower, (0, split_y), lower)
    out.paste(upper_sq, (0, split_y - new_uh), upper_sq)
    return out


def _smooth_hit_flash(cell: Image.Image) -> Image.Image:
    """Soft warm-white impact flash for damage frame 0."""
    out = cell.copy()
    w, h = out.size
    px = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 20:
                px[x, y] = (
                    min(255, int(r * 0.45 + 150)),
                    min(255, int(g * 0.40 + 130)),
                    min(255, int(b * 0.40 + 120)),
                    a,
                )
    return out


def _smooth_abnormal_tint(cell: Image.Image) -> Image.Image:
    """Subtle violet poison/status hue tint preserving smooth alpha."""
    out = cell.copy()
    w, h = out.size
    px = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 20 and (r + g + b) > 120:
                px[x, y] = (
                    min(255, int(r * 0.94 + 16)),
                    max(0, int(g * 0.84)),
                    min(255, int(b * 0.96 + 24)),
                    a,
                )
    return out


def _smooth_amber_glint(cell: Image.Image, phase: int) -> Image.Image:
    """Add soft glowing golden-amber anime aura sparks around upper body/weapon."""
    out = cell.copy()
    w, h = out.size
    box = opaque_bbox(out, alpha_min=32)
    if not box:
        return out
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    pts = [
        (x0 + 10, y0 + 20, 7),
        (x1 - 12, y0 + 28, 5),
        (cx - 24, cy - 18, 6),
        (cx + 22, y0 + 14, 5),
    ]
    for idx, (sx, sy, rad) in enumerate(pts):
        ang = phase * 1.15 + idx * 1.6
        ox = int(sx + math.cos(ang) * 8)
        oy = int(sy + math.sin(ang) * 6 - phase * 3)
        if 8 <= ox < w - 8 and 8 <= oy < h - 8:
            draw.ellipse((ox - rad, oy - rad, ox + rad, oy + rad), fill=(255, 190, 64, 150))
            r2 = max(2, rad // 2)
            draw.ellipse((ox - r2, oy - r2, ox + r2, oy + r2), fill=(255, 250, 224, 240))
            # Crisp 4-point anime star flare
            draw.line((ox - rad - 3, oy, ox + rad + 3, oy), fill=(255, 236, 170, 210), width=2)
            draw.line((ox, oy - rad - 3, ox, oy + rad + 3), fill=(255, 236, 170, 210), width=2)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=1.2))
    return Image.alpha_composite(out, glow)


def _smooth_status_cue(cell: Image.Image, kind: str, phase: int) -> Image.Image:
    """Draw smooth anime status indicators (abnormal stars, sleep Zzz, item heal orb)."""
    out = cell.copy()
    w, h = out.size
    box = opaque_bbox(out, alpha_min=32)
    if not box:
        return out
    x0, y0, x1, _ = box
    cx = (x0 + x1) // 2
    ty = max(14, y0 - 12)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if kind == "abnormal":
        offsets = [
            [(-18, 2), (0, -5), (18, 2)],
            [(-10, -5), (9, 3), (20, -2)],
            [(-20, -2), (-4, 4), (14, -4)],
        ][phase % 3]
        for idx, (ox, oy) in enumerate(offsets):
            sx, sy = cx + ox, ty + oy
            col = (196, 118, 248, 235) if idx % 2 == 0 else (255, 224, 112, 235)
            draw.ellipse((sx - 5, sy - 5, sx + 5, sy + 5), fill=col)
            draw.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=(255, 250, 255, 245))
    elif kind == "sleep":
        zx = min(w - 26, cx + 16 + phase * 5)
        zy = max(10, ty + 4 - phase * 5)
        # Draw smooth glowing 'Z'
        z_lines = [
            (zx, zy, zx + 11, zy),
            (zx + 11, zy, zx, zy + 11),
            (zx, zy + 11, zx + 11, zy + 11),
        ]
        for ln in z_lines:
            draw.line(ln, fill=(32, 48, 86, 230), width=5)
        for ln in z_lines:
            draw.line(ln, fill=(180, 226, 255, 250), width=2)
    elif kind == "item":
        sx = max(20, x0 + 18)
        sy = max(20, y0 + 36 - phase * 5)
        draw.ellipse((sx - 10, sy - 10, sx + 10, sy + 10), fill=(72, 232, 152, 130))
        draw.ellipse((sx - 5, sy - 5, sx + 5, sy + 5), fill=(220, 255, 230, 240))
    return Image.alpha_composite(out, overlay)


def _smooth_qa(sheet: Image.Image, fw: int, fh: int) -> dict[str, Any]:
    """Compute QA metrics for smooth anti-aliased anime sheets."""
    cols = sheet.width // fw
    rows = sheet.height // fh
    total_frames = cols * rows
    non_empty = 0
    foot_ys: list[int] = []
    for r in range(rows):
        for c in range(cols):
            cell = sheet.crop((c * fw, r * fh, (c + 1) * fw, (r + 1) * fh))
            bb = opaque_bbox(cell, alpha_min=32)
            if bb is not None:
                non_empty += 1
                foot_ys.append(bb[3])
    avg_foot = (sum(foot_ys) / len(foot_ys)) if foot_ys else fh
    return {
        "status": "pass" if non_empty == total_frames else "warn",
        "style": "smooth_anime",
        "sheet_size": [sheet.width, sheet.height],
        "frame_size": [fw, fh],
        "grid": [cols, rows],
        "frames_populated": non_empty,
        "frames_total": total_frames,
        "recommended_pivot": [0.5, round(min(1.0, avg_foot / fh), 4)],
    }


def _ensure_consistent_walk_swords(cells: list[Image.Image]) -> list[Image.Image]:
    """Keep the back-strapped greatsword consistently visible across all 16 walk frames."""
    out = [c.copy() for c in cells]

    # 1. R0 Down c3 (idx 3): restore back sword hilt & bottom-right blade tip from c0.
    c0, c3 = out[0], out[3]
    p0 = c0.load()
    hilt_down = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    hp = hilt_down.load()
    for y in range(6, 46):
        for x in range(18, 40):
            if p0[x, y][3] > 0:
                hp[x, y] = p0[x, y]
    merged_down = Image.alpha_composite(hilt_down, c3)
    mp = merged_down.load()
    for y in range(62, 79):
        for x in range(58, 74):
            r0, g0, b0, a0 = p0[x, y]
            r3, g3, b3, a3 = mp[x, y]
            if (
                a0 > 120
                and g0 > 100
                and b0 > 110
                and abs(r0 - b0) < 40
                and (a3 < 160 or r3 > g3 + 25)
            ):
                mp[x, y] = (r0, g0, b0, a0)
            elif a0 > 140 and a3 < 40:
                mp[x, y] = (r0, g0, b0, a0)
    out[3] = merged_down

    # 2. R1 Left c3 (idx 7): copy back sword hilt from c0 (idx 4), shifted -3px X for stride.
    l0, l3 = out[4], out[7]
    lp0 = l0.load()
    hilt_left = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    hlp = hilt_left.load()
    dx_left = -3
    for y in range(14, 52):
        for x in range(55, 78):
            if lp0[x, y][3] > 0:
                nx = x + dx_left
                if 0 <= nx < 96:
                    hlp[nx, y] = lp0[x, y]
    out[7] = Image.alpha_composite(hilt_left, l3)

    # 3. Mirror R1 Left (4..7) into R2 Right (8..11) for symmetric stride & sword placement.
    for c in range(4):
        out[8 + c] = out[4 + c].transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    # 4. R3 Up c1 (idx 13) & c2 (idx 14): extract diagonal greatsword from u0 vs u2.
    u0, u2 = out[12], out[14]
    up0, up2 = u0.load(), u2.load()
    sword_up = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    sp = sword_up.load()
    for y in range(20, 77):
        cx = 65.0 - (y - 24.0) * (31.0 / 54.0)
        half_w = 10.5 if 32 <= y <= 46 else 7.2
        for x in range(max(0, int(cx - half_w)), min(96, int(cx + half_w) + 1)):
            r0, g0, b0, a0 = up0[x, y]
            r2, g2, b2, a2 = up2[x, y]
            if a0 < 20:
                continue
            is_red_cape = r0 > 110 and (r0 - g0) > 45 and (r0 - b0) > 45
            diff = abs(r0 - r2) + abs(g0 - g2) + abs(b0 - b2) + abs(a0 - a2)
            if a2 < 40 or (not is_red_cape and diff > 55):
                sp[x, y] = (r0, g0, b0, a0)

    for target_idx in (13, 14):
        out[target_idx] = Image.alpha_composite(out[target_idx], sword_up)

    return out


def _align_side_head_x(cell: Image.Image, ref_cell: Image.Image) -> Image.Image:
    """Shift a side-profile stride cell horizontally so its head/torso center matches idle_left."""

    def _head_center_x(im: Image.Image) -> float | None:
        px = im.load()
        xs: list[int] = []
        # Head/face band y=10..34 excludes flowing cape and back-sword hilt
        for y in range(10, 35):
            for x in range(16, 76):
                if px[x, y][3] > 64:
                    xs.append(x)
        if not xs:
            return None
        return (min(xs) + max(xs)) / 2.0

    ref_cx = _head_center_x(ref_cell)
    cur_cx = _head_center_x(cell)
    if ref_cx is None or cur_cx is None:
        return cell
    dx = int(round(ref_cx - cur_cx))
    if dx == 0:
        return cell
    return _shift_cell(cell, dx, 0)


def _shade_side_legs(img: Image.Image, *, front_is_near: bool) -> Image.Image:
    """Apply classic 2D JRPG near-vs-far leg depth shading in the lower leg zone (y=64..95).

    In left-facing profile:
      - front leg occupies x < split_x
      - back leg occupies  x >= split_x
    Darkening the far leg (0.64x) and slightly lifting the near leg (1.06x) makes the
    left-right scissor alternation unmistakably readable at game scale.
    """
    out = img.copy()
    px = out.load()
    # Find non-cape boot span midpoint in the lower shin/boot band (y=76..93)
    boot_xs: list[int] = []
    for y in range(76, 94):
        for x in range(14, 84):
            r, g, b, a = px[x, y]
            if a < 48:
                continue
            if r > g + 35 and r > b + 35:
                continue
            boot_xs.append(x)
    split_x = (min(boot_xs) + max(boot_xs)) // 2 if boot_xs else 47

    # Shade knees, greaves, and boots (y=72..95) so the vertical split never cuts across
    # the waist thigh tasset plate above y=72.
    for y in range(72, 96):
        for x in range(14, 84):
            r, g, b, a = px[x, y]
            if a < 20:
                continue
            # Do not darken the bright crimson cape flowing behind the back leg
            if r > g + 35 and r > b + 35:
                continue
            is_front = x < split_x
            is_near = is_front if front_is_near else not is_front
            factor = 1.06 if is_near else 0.64
            px[x, y] = (
                min(255, int(r * factor)),
                min(255, int(g * factor)),
                min(255, int(b * factor)),
                a,
            )
    return out


def _polish_v2_walk_cycle(
    cells: list[Image.Image],
    *,
    side_step_a: Image.Image | None = None,
    side_step_b: Image.Image | None = None,
) -> list[Image.Image]:
    """Polish v2 4x4 walk cycle with true alternating left/right leg & arm strides:
    - R0 Down & R3 Up: crisp neutral c0 for passing frame c2 so c1/c3 alternate cleanly.
    - R1 Left: c0 stand, c1 Step A (far arm forward, near leg forward/bright, far leg back/dark),
      c2 passing, c3 Step B (near arm forward, far leg forward/dark, near leg back/bright).
    - R2 Right: exact horizontal mirror of R1 Left for guaranteed Left/Right parity.
    - Classic RPG Maker / HD-2D 2px vertical walk bob (passing c0/c2 up -2px, stride c1/c3 0px).
    """
    out = [c.copy() for c in cells]

    # R0 Down: [stand, left-step, stand-passing, right-step]
    out[2] = out[0].copy()

    # R1 Left: splice dedicated opposing-arm-swing side stride keyposes + head alignment + shading
    ref_left = out[4]
    if side_step_a is not None:
        out[5] = _shade_side_legs(_align_side_head_x(side_step_a, ref_left), front_is_near=True)
    else:
        out[5] = _shade_side_legs(out[5], front_is_near=True)
    if side_step_b is not None:
        out[7] = _shade_side_legs(_align_side_head_x(side_step_b, ref_left), front_is_near=False)
    else:
        out[7] = _shade_side_legs(out[7], front_is_near=False)

    # R1 Left -> R2 Right exact mirror
    for c in range(4):
        out[8 + c] = out[4 + c].transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    # R3 Up: [stand-back, left-boot-up, stand-passing, right-boot-up]
    out[14] = out[12].copy()

    # Subtle 2px vertical walk rhythm: passing frames (c0, c2) rise -2px, stride (c1, c3) land 0px
    bob_by_col = (-2, 0, -2, 0)
    for r in range(4):
        for c in range(4):
            dy = bob_by_col[c]
            if dy:
                out[r * 4 + c] = _shift_cell(out[r * 4 + c], 0, dy)
    return out


def build_anime_field(out_root: Path, masters: Path) -> dict[str, Any]:
    """Build 96x96 smooth anime 4x4 & MV $3x4 overworld walk sheets."""
    folder = "01_hero_field"
    asset_id = "hero_field"
    try:
        walk_master = _find_master(masters, "dk_walk_4x4_v2")
        use_v2 = True
    except FileNotFoundError:
        walk_master = _find_master(masters, "dk_walk_4x4")
        use_v2 = False

    cells_raw = _slice_grid_auto(walk_master, cols=4, rows=4)
    cells_96 = _smooth_downscale_sheet(
        cells_raw, 96, 96, ref_body_height=86, preserve_flight=False, bottom_margin=4
    )

    side_step_a = None
    side_step_b = None
    if use_v2:
        try:
            try:
                step_a_master = _find_master(masters, "dk_side_step_a_tasset_fwd_a")
            except FileNotFoundError:
                step_a_master = _find_master(masters, "dk_side_step_a_single")
            raw_a = _slice_grid_auto(step_a_master, 1, 1)[0]
            raw_ab = _slice_grid_auto(_find_master(masters, "dk_side_walk_ab_1x2"), 2, 1)
            raw_b = raw_ab[1]
            # Normalize each external keypose independently to exact 86px height so
            # different source canvas resolutions match R1 Left c0 (idle_left) 1:1.
            side_step_a = _smooth_downscale_sheet(
                [raw_a],
                96,
                96,
                ref_body_height=86,
                preserve_flight=False,
                bottom_margin=4,
                align_feet=True,
            )[0]
            side_step_b = _smooth_downscale_sheet(
                [raw_b],
                96,
                96,
                ref_body_height=86,
                preserve_flight=False,
                bottom_margin=4,
                align_feet=True,
            )[0]
        except FileNotFoundError:
            pass
        cells_96 = _polish_v2_walk_cycle(
            cells_96, side_step_a=side_step_a, side_step_b=side_step_b
        )
    else:
        cells_96 = _ensure_consistent_walk_swords(cells_96)

    sheet_4x4 = Image.new("RGBA", (96 * 4, 96 * 4), (0, 0, 0, 0))
    sheet_3x4 = Image.new("RGBA", (96 * 3, 96 * 4), (0, 0, 0, 0))
    for r in range(4):
        row_cells = cells_96[r * 4 : r * 4 + 4]
        for c, fr in enumerate(row_cells):
            sheet_4x4.paste(fr, (c * 96, r * 96))
        for c, fr in enumerate((row_cells[1], row_cells[0], row_cells[3])):
            sheet_3x4.paste(fr, (c * 96, r * 96))

    out_dir = out_root / folder
    out_dir.mkdir(parents=True, exist_ok=True)
    albedo_p = out_dir / f"{asset_id}.png"
    normal_p = out_dir / f"{asset_id}_normal.png"
    mv_p = out_dir / "$hero_field_mv.png"
    mv_normal_p = out_dir / "$hero_field_mv_normal.png"

    sheet_4x4.save(albedo_p)
    generate_sprite_normal_map(sheet_4x4, 96, 96, cushion_strength=0.68, luma_strength=0.52).save(
        normal_p
    )
    sheet_3x4.save(mv_p)
    generate_sprite_normal_map(sheet_3x4, 96, 96, cushion_strength=0.68, luma_strength=0.52).save(
        mv_normal_p
    )

    mv_dropin = out_root / "rpg_maker_mv" / "img" / "characters" / "$dragon_knight.png"
    mv_dropin.parent.mkdir(parents=True, exist_ok=True)
    sheet_3x4.save(mv_dropin)
    mv_info = RPGMakerMVImporter().inspect(mv_dropin)
    assert mv_info.layout == "character_single_3x4" and mv_info.frame_size == (96, 96)

    qa = _smooth_qa(sheet_4x4, 96, 96)
    clips: dict[str, dict[str, Any]] = {}
    for r_idx, dname in enumerate(("down", "left", "right", "up")):
        b = r_idx * 4
        clips[f"idle_{dname}"] = {"frames": [b], "frame_duration": 0.45, "loop": True}
        clips[f"walk_{dname}"] = {
            "frames": [b, b + 1, b + 2, b + 3],
            "frame_duration": 0.14,
            "loop": True,
            "events": {"1": ["footstep"], "3": ["footstep"]},
        }

    exported = build_character_dual_export(
        out_dir,
        asset_id,
        f"{folder}/{albedo_p.name}",
        f"{folder}/{normal_p.name}",
        sheet_4x4.size,
        (96, 96),
        tuple(qa["recommended_pivot"]),
        clips,
        tags=("anime", "hd2d", "field", "hero", "dragon_knight"),
        scaling="smooth",
    )
    out_files = [albedo_p, normal_p, mv_p, mv_normal_p] + [
        Path(v) for k, v in exported.items() if v and k.endswith("_json") and Path(v).exists()
    ]
    write_qa_envelope(
        out_dir / f"{asset_id}.qa.json", asset_id=asset_id, qa_metrics=qa, output_files=out_files
    )
    return {
        "asset_id": asset_id,
        "albedo": albedo_p,
        "normal": normal_p,
        "mv_dropin": mv_dropin,
        "qa": qa,
        "exported": exported,
    }


def build_anime_faces(out_root: Path, masters: Path) -> dict[str, Any]:
    """Assemble matched 8-expression RPG Maker MV/MZ faces_4x2 (144x144 & 256x256 HD)."""
    folder = "02_hero_faces"
    asset_id = "hero_faces"
    out_dir = out_root / folder
    out_dir.mkdir(parents=True, exist_ok=True)

    sheet_a = Image.open(_find_master(masters, "dk_faces_sheet_a_2x2")).convert("RGBA")
    sheet_b = Image.open(_find_master(masters, "dk_faces_sheet_b_match_2x2")).convert("RGBA")

    def split_2x2(im: Image.Image) -> list[Image.Image]:
        w, h = im.size
        hw, hh = w // 2, h // 2
        # Trim 2px inner seam safety margin so no quadrant bleeds into neighbor
        m = 2
        return [
            im.crop((m, m, hw - m, hh - m)),
            im.crop((hw + m, m, w - m, hh - m)),
            im.crop((m, hh + m, hw - m, h - m)),
            im.crop((hw + m, hh + m, w - m, h - m)),
        ]

    faces_raw = split_2x2(sheet_a) + split_2x2(sheet_b)
    assert len(faces_raw) == 8

    # Build MV/MZ 4x2 (144x144 -> 576x288) and HD Asteria 4x2 (256x256 -> 1024x512)
    mv_sheet = Image.new("RGBA", (144 * 4, 144 * 2), (0, 0, 0, 0))
    hd_sheet = Image.new("RGBA", (256 * 4, 256 * 2), (0, 0, 0, 0))
    indiv_dir = out_dir / "individual_256"
    indiv_dir.mkdir(parents=True, exist_ok=True)

    regions_mv: dict[str, list[int]] = {}
    regions_hd: dict[str, list[int]] = {}
    frames_hd: list[dict[str, Any]] = []

    for i, (expr, raw) in enumerate(zip(FACE_EXPRESSIONS, faces_raw)):
        col, row = i % 4, i // 4
        f144 = raw.resize((144, 144), Image.Resampling.LANCZOS)
        f256 = raw.resize((256, 256), Image.Resampling.LANCZOS)
        mv_sheet.paste(f144, (col * 144, row * 144))
        hd_sheet.paste(f256, (col * 256, row * 256))
        f256.save(indiv_dir / f"face_{i}_{expr}.png")
        regions_mv[expr] = [col * 144, row * 144, 144, 144]
        regions_hd[expr] = [col * 256, row * 256, 256, 256]
        frames_hd.append(
            {
                "x": col * 256,
                "y": row * 256,
                "width": 256,
                "height": 256,
                "pivot_x": 0.5,
                "pivot_y": 0.5,
            }
        )

    mv_path = out_dir / "hero_faces_mv_576x288.png"
    hd_path = out_dir / "hero_faces_hd_1024x512.png"
    mv_sheet.save(mv_path)
    hd_sheet.save(hd_path)

    # RPG Maker MV drop-ins verified with Asteria's RPGMakerMVImporter!
    mv_dropin = out_root / "rpg_maker_mv" / "img" / "faces" / "dragon_knight.png"
    hd_dropin = out_root / "rpg_maker_mv" / "img" / "faces" / "dragon_knight_hd.png"
    mv_dropin.parent.mkdir(parents=True, exist_ok=True)
    mv_sheet.save(mv_dropin)
    hd_sheet.save(hd_dropin)

    imp = RPGMakerMVImporter()
    info_mv = imp.inspect(mv_dropin)
    info_hd = imp.inspect(hd_dropin)
    assert info_mv.layout == "faces_4x2" and info_mv.frame_size == (144, 144)
    assert info_hd.layout == "faces_4x2" and info_hd.frame_size == (256, 256)

    sheet_json = write_json(
        out_dir / f"{asset_id}_sheet.json",
        {
            "texture_asset_id": stable_uuid(f"texture:{asset_id}_hd"),
            "scaling": "smooth",
            "frames": frames_hd,
        },
    )
    atlas_json = write_json(
        out_dir / f"{asset_id}_atlas.json",
        {
            "image": hd_path.name,
            "mv_image": mv_path.name,
            "expressions": list(FACE_EXPRESSIONS),
            "regions": regions_hd,
            "regions_mv_144": regions_mv,
        },
    )
    canonical_entry = write_json(
        out_dir / f"{asset_id}_canonical_entry.json",
        {
            "asset_id": "portrait.hero.dragon_knight",
            "kind": "sprite_sheet",
            "source": {"uri": f"{folder}/{hd_path.name}"},
            "tags": ["anime", "face", "hero", "portrait", "rpg_maker_mv"],
            "metadata": [
                ["expressions", list(FACE_EXPRESSIONS)],
                ["frame_size", [256, 256]],
                ["layout", "faces_4x2"],
                ["mv_frame_size", [144, 144]],
                ["scaling", "smooth"],
            ],
        },
    )
    qa = _smooth_qa(hd_sheet, 256, 256)
    write_qa_envelope(
        out_dir / f"{asset_id}.qa.json",
        asset_id=asset_id,
        qa_metrics=qa,
        output_files=[mv_path, hd_path, sheet_json, atlas_json, canonical_entry],
    )
    return {
        "asset_id": asset_id,
        "mv_sheet": mv_path,
        "hd_sheet": hd_path,
        "mv_dropin": mv_dropin,
        "hd_dropin": hd_dropin,
        "expressions": list(FACE_EXPRESSIONS),
        "qa": qa,
    }


def build_anime_battle(out_root: Path, masters: Path) -> dict[str, Any]:
    """Build 192x192 smooth anime Q-style Dragon Knight 18-motion sv_actors + 4f/6f strips."""
    folder = "04_hero_battle"
    asset_id = "hero_battle"
    cell = 192

    m_ready = chroma_key_clean(
        Image.open(_find_master(masters, "dk_chibi_battle_master")).convert("RGBA")
    )[0]
    swing_raw = _slice_grid_auto(_find_master(masters, "dk_chibi_swing_2x3"), cols=3, rows=2)
    jump_raw = _slice_grid_auto(_find_master(masters, "dk_chibi_jump_slash_2x3"), cols=3, rows=2)
    evade_raw = _slice_grid_auto(_find_master(masters, "dk_chibi_evade_2x2"), cols=2, rows=2)
    bwalk_raw = _slice_grid_auto(_find_master(masters, "dk_chibi_walk_2x2"), cols=2, rows=2)
    skill_raw = _slice_grid_auto(_find_master(masters, "dk_chibi_skill_2x2"), cols=2, rows=2)
    m_guard, m_chant, m_victory, m_hit = _slice_grid_auto(
        _find_master(masters, "dk_chibi_combat_2x2"), 2, 2
    )
    m_dying, m_abnormal, m_sleep, m_dead = _slice_grid_auto(
        _find_master(masters, "dk_chibi_ko_2x2"), 2, 2
    )

    swing_6 = _smooth_downscale_sheet(
        swing_raw, cell, cell, ref_body_height=140, preserve_flight=False, bottom_margin=6
    )
    jump_6 = _smooth_downscale_sheet(
        jump_raw, cell, cell, ref_body_height=128, preserve_flight=True, bottom_margin=4
    )
    evade_4 = _smooth_downscale_sheet(
        evade_raw, cell, cell, ref_body_height=136, preserve_flight=True, bottom_margin=6
    )
    bwalk_4 = _smooth_downscale_sheet(
        bwalk_raw, cell, cell, ref_body_height=140, preserve_flight=False, bottom_margin=6
    )
    skill_4 = _smooth_downscale_sheet(
        skill_raw,
        cell,
        cell,
        ref_body_height=140,
        preserve_flight=False,
        bottom_margin=6,
        ref_index=0,
        align_feet=True,
        flame_defringe=True,
    )

    status_inputs = [
        m_ready,
        m_guard,
        m_chant,
        m_victory,
        m_hit,
        m_dying,
        m_abnormal,
        m_sleep,
        m_dead,
    ]
    status_heights = [140, 148, 140, 176, 136, 120, 136, 112, 100]
    status_cells = [
        _smooth_downscale_sheet(
            [im], cell, cell, ref_body_height=th, preserve_flight=False, bottom_margin=6
        )[0]
        for im, th in zip(status_inputs, status_heights)
    ]
    ready, guard, chant, victory, hit, dying, abnormal, sleep, dead = status_cells

    # Ground fallen dead body cleanly onto the exact same standing floor baseline (y=185)
    dead_bb = opaque_bbox(dead, alpha_min=32)
    if dead_bb is not None:
        dpx = dead.load()
        mid_x = (dead_bb[0] + dead_bb[2]) // 2
        body_ys = [y for y in range(cell) for x in range(mid_x, cell) if dpx[x, y][3] > 48]
        if body_ys:
            body_bottom = max(body_ys)
            target_body_y = cell - 7  # 185, matching bottom_margin=6 floor line
            max_safe_dy = max(0, (cell - 1) - (dead_bb[3] - 1))
            dy_down = max(0, min(target_body_y - body_bottom, max_safe_dy))
            if dy_down > 0:
                dead = _shift_cell(dead, 0, dy_down)

    ready_breath = _smooth_breath_frame(ready, dy=3)
    escape_4 = [f.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for f in bwalk_4]

    out_dir = out_root / folder
    out_dir.mkdir(parents=True, exist_ok=True)

    def save_strip(frames: list[Image.Image], name: str) -> tuple[Path, Path]:
        strip = Image.new("RGBA", (cell * len(frames), cell), (0, 0, 0, 0))
        for i, fr in enumerate(frames):
            strip.paste(fr, (i * cell, 0))
        ap = out_dir / f"{name}.png"
        np = out_dir / f"{name}_normal.png"
        strip.save(ap)
        generate_sprite_normal_map(
            strip, cell, cell, cushion_strength=0.70, luma_strength=0.55
        ).save(np)
        return ap, np

    swing_strip_p, _ = save_strip(swing_6, "hero_attack_swing_6f")
    jump_strip_p, _ = save_strip(jump_6, "hero_jump_slash_6f")
    evade_strip_p, _ = save_strip(evade_4, "hero_evade_4f")
    bwalk_strip_p, _ = save_strip(bwalk_4, "hero_walk_4f")
    skill_strip_p, _ = save_strip(skill_4, "hero_skill_4f")

    def _composite_wave_slash_frame(swing_cell: Image.Image, phase: int) -> Image.Image:
        """Composite a bold smooth anime golden-amber crescent sword-wave onto swing poses.

        phase 0 (frame 21): high windup + fiery golden charge aura gathering along the blade.
        phase 1 (frame 22): slash release + convex-left '(' crescent sword-wave bursting forward.
        phase 2 (frame 23): follow-through + detached crescent wave surging forward-left.
        """
        fw, fh = swing_cell.size
        shift_x = (12, 10, 6)[phase]
        hero = _shift_cell(swing_cell, shift_x, 0)
        fx = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
        px = fx.load()

        if phase == 0:
            # Golden-crimson flame charge wrapping strictly along the raised sword blade
            # (above/right of the head so the hero's face stays 100% clear).
            for y in range(14, 82):
                for x in range(90, 166):
                    # Distance to raised blade centerline from (102, 64) to (148, 22)
                    t = ((x - 102.0) * 46.0 + (y - 64.0) * (-42.0)) / (46.0**2 + 42.0**2)
                    t_c = max(0.0, min(1.0, t))
                    bx = 102.0 + 46.0 * t_c
                    by = 64.0 - 42.0 * t_c
                    d = math.hypot(x - bx, y - by)
                    if d < 18.0:
                        taper = math.sin(math.pi * (0.12 + 0.76 * t_c))
                        val = (1.0 - d / 18.0) ** 1.35 * taper * 0.92
                        if val > 0.05:
                            px[x, y] = _fire_gradient(val)
            draw = ImageDraw.Draw(fx)
            for sx, sy, rad in (
                (148, 22, 5),
                (134, 34, 4),
                (118, 46, 4),
                (144, 42, 3),
                (124, 24, 3),
            ):
                draw.ellipse((sx - rad, sy - rad, sx + rad, sy + rad), fill=(255, 200, 76, 185))
                r2 = max(2, rad // 2)
                draw.ellipse((sx - r2, sy - r2, sx + r2, sy + r2), fill=(255, 252, 230, 245))
            fx = fx.filter(ImageFilter.GaussianBlur(radius=0.9))
            return Image.alpha_composite(hero, fx)

        if phase == 1:
            cx, cy = 84.0, 102.0
            rad = 58.0
            for y in range(14, fh - 12):
                for x in range(8, 128):
                    dx = (x - cx) * 1.12
                    dy = (y - cy) * 0.88
                    r = math.hypot(dx, dy)
                    rel = math.atan2(dy, -dx)
                    if -1.16 <= rel <= 1.14:
                        t = (rel + 1.16) / 2.30
                        taper = math.sin(math.pi * (t**0.82))
                        signed_d = r - rad
                        band_out = 10.5 * taper
                        band_in = 30.0 * taper
                        if -band_in < signed_d < band_out and taper > 0.05:
                            if signed_d >= 0:
                                u = 1.0 - signed_d / max(0.5, band_out)
                            else:
                                u = (1.0 - (-signed_d) / max(0.5, band_in)) ** 1.25
                            val = min(1.0, u * taper * 1.08)
                            px[x, y] = _fire_gradient(val)
            draw = ImageDraw.Draw(fx)
            for sx, sy, rad_s in (
                (26, 62, 4),
                (18, 96, 5),
                (28, 134, 4),
                (48, 44, 3),
                (56, 152, 3),
                (40, 80, 3),
                (38, 118, 3),
            ):
                draw.ellipse(
                    (sx - rad_s, sy - rad_s, sx + rad_s, sy + rad_s), fill=(255, 240, 185, 235)
                )
            fx = fx.filter(ImageFilter.GaussianBlur(radius=0.7))
            return Image.alpha_composite(hero, fx)

        cx, cy = 62.0, 102.0
        rad = 52.0
        for y in range(16, fh - 14):
            for x in range(6, 108):
                dx = (x - cx) * 1.18
                dy = (y - cy) * 0.88
                r = math.hypot(dx, dy)
                rel = math.atan2(dy, -dx)
                if -1.10 <= rel <= 1.10:
                    taper = math.cos(rel / 1.10 * (math.pi * 0.5)) ** 0.72
                    signed_d = r - rad
                    tail = (32.0 + 7.0 * math.sin(y * 0.25)) * taper
                    if -tail < signed_d < 8.5 * taper and taper > 0.05:
                        if signed_d >= 0:
                            u = 1.0 - signed_d / max(0.5, 8.5 * taper)
                        else:
                            u = (1.0 - (-signed_d) / max(0.5, tail)) ** 1.45
                        val = min(1.0, u * taper * 0.96)
                        px[x, y] = _fire_gradient(val)
        draw = ImageDraw.Draw(fx)
        for sx, sy, rad_s in ((14, 72, 4), (12, 104, 4), (18, 136, 3), (38, 86, 3), (42, 118, 3)):
            draw.ellipse(
                (sx - rad_s, sy - rad_s, sx + rad_s, sy + rad_s), fill=(255, 224, 140, 220)
            )
        fx = fx.filter(ImageFilter.GaussianBlur(radius=0.8))
        return Image.alpha_composite(hero, fx)

    motions_frames: dict[str, tuple[Image.Image, Image.Image, Image.Image]] = {
        "walk": (bwalk_4[0], bwalk_4[1], bwalk_4[2]),
        "wait": (ready, ready_breath, _shift_cell(ready, 0, -2)),
        "chant": (
            chant,
            _smooth_amber_glint(chant, 0),
            _smooth_amber_glint(_shift_cell(chant, 0, -2), 1),
        ),
        "guard": (guard, _shift_cell(guard, 4, 2), _shift_cell(guard, 2, 0)),
        "damage": (_smooth_hit_flash(_shift_cell(hit, 8, 0)), _shift_cell(hit, 4, 0), hit),
        "evade": (evade_4[0], evade_4[1], evade_4[2]),
        "jump_slash": (jump_6[1], jump_6[2], jump_6[4]),
        "swing": (swing_6[1], swing_6[2], swing_6[3]),
        "wave_slash": (
            _composite_wave_slash_frame(swing_6[1], 0),
            _composite_wave_slash_frame(swing_6[2], 1),
            _composite_wave_slash_frame(swing_6[3], 2),
        ),
        "skill": (skill_4[0], skill_4[2], skill_4[3]),
        "spell": (
            _smooth_amber_glint(chant, 0),
            _smooth_amber_glint(chant, 1),
            _smooth_amber_glint(chant, 2),
        ),
        "item": (
            _smooth_status_cue(guard, "item", 0),
            _smooth_status_cue(_shift_cell(chant, 2, 0), "item", 1),
            _smooth_status_cue(_shift_cell(chant, 0, -2), "item", 2),
        ),
        "escape": (escape_4[0], escape_4[1], escape_4[2]),
        "victory": (
            victory,
            _smooth_amber_glint(_shift_cell(victory, 0, -4), 1),
            _smooth_amber_glint(_shift_cell(victory, 0, -2), 2),
        ),
        "dying": (dying, _shift_cell(dying, 0, 2), _shift_cell(dying, 2, 2)),
        "abnormal": (
            _smooth_status_cue(_smooth_abnormal_tint(_shift_cell(abnormal, -2, 0)), "abnormal", 0),
            _smooth_status_cue(_smooth_abnormal_tint(abnormal), "abnormal", 1),
            _smooth_status_cue(_smooth_abnormal_tint(_shift_cell(abnormal, 2, 0)), "abnormal", 2),
        ),
        "sleep": (
            _smooth_status_cue(sleep, "sleep", 0),
            _smooth_status_cue(_shift_cell(sleep, 0, 2), "sleep", 1),
            _smooth_status_cue(sleep, "sleep", 2),
        ),
        "dead": (dead, dead, dead),
    }

    sheet = Image.new("RGBA", (cell * 9, cell * 6), (0, 0, 0, 0))
    for m_idx, m_name in enumerate(MV_SV_MOTIONS):
        mcol, mrow = m_idx // 6, m_idx % 6
        for pat, fr in enumerate(motions_frames[m_name]):
            sheet.paste(fr, ((mcol * 3 + pat) * cell, mrow * cell))

    albedo_p = out_dir / f"{asset_id}.png"
    normal_p = out_dir / f"{asset_id}_normal.png"
    sheet.save(albedo_p)
    generate_sprite_normal_map(sheet, cell, cell, cushion_strength=0.70, luma_strength=0.55).save(
        normal_p
    )

    mv_sv_dropin = out_root / "rpg_maker_mv" / "img" / "sv_actors" / "dragon_knight.png"
    mv_sv_dropin.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(mv_sv_dropin)
    mv_sv = RPGMakerMVImporter().inspect(mv_sv_dropin)
    assert mv_sv.layout == "sv_actor_9x6" and mv_sv.frame_size == (cell, cell)

    idx = {name: _motion_frame_indices(i) for i, name in enumerate(MV_SV_MOTIONS)}
    clips: dict[str, dict[str, Any]] = {
        "idle": {
            "frames": [idx["wait"][0], idx["wait"][1], idx["wait"][2], idx["wait"][1]],
            "frame_duration": 0.16,
            "loop": True,
        },
        "walk": {
            "frames": [idx["walk"][0], idx["walk"][1], idx["walk"][2], idx["walk"][1]],
            "frame_duration": 0.13,
            "loop": True,
        },
        "attack": {
            "frames": [idx["swing"][0], idx["swing"][1], idx["swing"][2], idx["wait"][0]],
            "frame_duration": 0.09,
            "loop": False,
            "events": {"0": ["tell"], "1": ["hit"]},
        },
        "attack2": {
            "frames": [
                idx["jump_slash"][0],
                idx["jump_slash"][1],
                idx["jump_slash"][2],
                idx["wait"][0],
            ],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"1": ["tell"], "2": ["hit"]},
        },
        "jump_slash": {
            "frames": [
                idx["jump_slash"][0],
                idx["jump_slash"][1],
                idx["jump_slash"][2],
                idx["wait"][0],
            ],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"1": ["tell"], "2": ["hit"]},
        },
        "attack3": {
            "frames": [
                idx["wave_slash"][0],
                idx["wave_slash"][1],
                idx["wave_slash"][2],
                idx["wait"][0],
            ],
            "frame_duration": 0.12,
            "loop": False,
            "events": {"1": ["spawn_vfx", "hit"]},
        },
        "wave_slash": {
            "frames": [
                idx["wave_slash"][0],
                idx["wave_slash"][1],
                idx["wave_slash"][2],
                idx["wait"][0],
            ],
            "frame_duration": 0.12,
            "loop": False,
            "events": {"1": ["spawn_vfx"]},
        },
        "dragon_flame_slash": {
            "frames": [
                idx["skill"][0],
                idx["skill"][1],
                idx["skill"][2],
                idx["wave_slash"][0],
                idx["wave_slash"][1],
                idx["wave_slash"][2],
                idx["wait"][0],
            ],
            "frame_duration": 0.095,
            "loop": False,
            "events": {"4": ["spawn_vfx", "hit"]},
        },
        "cast": {
            "frames": idx["chant"] + idx["spell"],
            "frame_duration": 0.11,
            "loop": False,
            "events": {"4": ["spawn_vfx"]},
        },
        "guard": {
            "frames": [idx["guard"][0], idx["guard"][1], idx["guard"][2], idx["guard"][1]],
            "frame_duration": 0.16,
            "loop": True,
        },
        "hit": {"frames": idx["damage"], "frame_duration": 0.09, "loop": False},
        "evade": {
            "frames": [idx["evade"][0], idx["evade"][1], idx["evade"][2], idx["wait"][0]],
            "frame_duration": 0.09,
            "loop": False,
        },
        "ko": {
            "frames": [idx["dying"][0], idx["dead"][0], idx["dead"][1], idx["dead"][2]],
            "frame_duration": 0.12,
            "loop": False,
        },
        "revive": {
            "frames": [idx["dead"][2], idx["dead"][0], idx["dying"][0], idx["wait"][0]],
            "frame_duration": 0.11,
            "loop": False,
        },
        "status": {
            "frames": [
                idx["abnormal"][0],
                idx["abnormal"][1],
                idx["abnormal"][2],
                idx["abnormal"][1],
            ],
            "frame_duration": 0.18,
            "loop": True,
        },
        "transform": {
            "frames": [idx["skill"][0], idx["skill"][1], idx["skill"][2]],
            "frame_duration": 0.12,
            "loop": False,
        },
        "victory": {
            "frames": [idx["victory"][0], idx["victory"][1], idx["victory"][2], idx["victory"][1]],
            "frame_duration": 0.16,
            "loop": True,
        },
        "wait": {
            "frames": [idx["wait"][0], idx["wait"][1], idx["wait"][2], idx["wait"][1]],
            "frame_duration": 0.16,
            "loop": True,
        },
        "chant": {
            "frames": [idx["chant"][0], idx["chant"][1], idx["chant"][2], idx["chant"][1]],
            "frame_duration": 0.14,
            "loop": True,
        },
        "damage": {"frames": idx["damage"], "frame_duration": 0.09, "loop": False},
        "swing": {
            "frames": idx["swing"],
            "frame_duration": 0.09,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "missile": {
            "frames": idx["wave_slash"],
            "frame_duration": 0.095,
            "loop": False,
            "events": {"1": ["spawn_vfx"]},
        },
        "skill": {
            "frames": [idx["skill"][0], idx["skill"][1], idx["skill"][2], idx["skill"][1]],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"1": ["enchant_blade", "spawn_vfx"]},
        },
        "spell": {
            "frames": idx["spell"],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"2": ["spawn_vfx"]},
        },
        "item": {"frames": idx["item"], "frame_duration": 0.12, "loop": False},
        "escape": {
            "frames": [idx["escape"][0], idx["escape"][1], idx["escape"][2], idx["escape"][1]],
            "frame_duration": 0.12,
            "loop": True,
        },
        "dying": {
            "frames": [idx["dying"][0], idx["dying"][1], idx["dying"][2], idx["dying"][1]],
            "frame_duration": 0.22,
            "loop": True,
        },
        "abnormal": {
            "frames": [
                idx["abnormal"][0],
                idx["abnormal"][1],
                idx["abnormal"][2],
                idx["abnormal"][1],
            ],
            "frame_duration": 0.18,
            "loop": True,
        },
        "sleep": {
            "frames": [idx["sleep"][0], idx["sleep"][1], idx["sleep"][2], idx["sleep"][1]],
            "frame_duration": 0.28,
            "loop": True,
        },
        "dead": {"frames": idx["dead"], "frame_duration": 0.25, "loop": True},
    }

    qa = _smooth_qa(sheet, cell, cell)
    exported = build_battle_combatant_dual_export(
        out_dir,
        asset_id,
        f"{folder}/{albedo_p.name}",
        f"{folder}/{normal_p.name}",
        sheet.size,
        (cell, cell),
        (0.5, 0.9688),
        152,
        "left",
        clips,
        role_tag="hero",
        collision_bounds=(24.0, 24.0, 144.0, 168.0),
        scaling="smooth",
    )
    out_files = [
        albedo_p,
        normal_p,
        swing_strip_p,
        jump_strip_p,
        evade_strip_p,
        bwalk_strip_p,
        skill_strip_p,
    ] + [Path(v) for k, v in exported.items() if v and k.endswith("_json") and Path(v).exists()]
    write_qa_envelope(
        out_dir / f"{asset_id}.qa.json", asset_id=asset_id, qa_metrics=qa, output_files=out_files
    )
    return {
        "asset_id": asset_id,
        "albedo": albedo_p,
        "normal": normal_p,
        "mv_dropin": mv_sv_dropin,
        "strips": [swing_strip_p, jump_strip_p, evade_strip_p, bwalk_strip_p, skill_strip_p],
        "qa": qa,
        "exported": exported,
    }


def _lerp_rgb(
    c0: tuple[int, int, int], c1: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c0[0] + (c1[0] - c0[0]) * t),
        int(c0[1] + (c1[1] - c0[1]) * t),
        int(c0[2] + (c1[2] - c0[2]) * t),
    )


def _fire_gradient(val: float) -> tuple[int, int, int, int]:
    """Smooth continuous anime fire gradient from ember -> crimson -> gold -> hot white core."""
    if val <= 0.02:
        return (0, 0, 0, 0)
    c_ember = (168, 38, 28)
    c_crimson = (242, 96, 46)
    c_gold = (255, 212, 94)
    c_core = (255, 254, 240)
    if val < 0.30:
        rgb = _lerp_rgb(c_ember, c_crimson, val / 0.30)
    elif val < 0.62:
        rgb = _lerp_rgb(c_crimson, c_gold, (val - 0.30) / 0.32)
    else:
        rgb = _lerp_rgb(c_gold, c_core, (val - 0.62) / 0.38)
    alpha = int(max(0, min(255, (val**0.72) * 255)))
    return (rgb[0], rgb[1], rgb[2], alpha)


def build_anime_vfx(out_root: Path) -> tuple[Path, Path]:
    """Build 192x192 smooth luminous forward-sweeping crescent slash (6f) & Dragon Wave (4f)."""
    folder = "06_vfx_amber_slash"
    asset_id = "vfx_amber_slash"
    out_dir = out_root / folder
    out_dir.mkdir(parents=True, exist_ok=True)

    fw, fh = 192, 192
    # 1. Smooth 6-frame forward-sweeping convex-LEFT '(' crescent slash
    count = 6
    slash_sheet = Image.new("RGBA", (fw * count, fh), (0, 0, 0, 0))
    arc_specs = [
        (-1.10, -0.42, 60.0, 11.0, 0.75),
        (-1.15, 0.28, 62.0, 19.0, 0.98),
        (-0.95, 1.06, 64.0, 23.0, 1.00),
        (-0.28, 1.15, 64.0, 17.5, 0.85),
        (0.36, 1.18, 64.0, 11.0, 0.56),
        (0.75, 1.20, 64.0, 6.0, 0.30),
    ]
    for f in range(count):
        cell = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
        px = cell.load()
        cx, cy = 116.0, 96.0
        a0, a1, rad, thick, inten = arc_specs[f]
        for y in range(14, fh - 14):
            for x in range(14, fw - 14):
                dx = (x - cx) * 1.05
                dy = (y - cy) * 0.92
                r = math.hypot(dx, dy)
                rel = math.atan2(dy, -dx)
                if a0 <= rel <= a1:
                    t = (rel - a0) / max(0.01, a1 - a0)
                    taper = math.sin(math.pi * (t**0.75))
                    signed_d = r - rad
                    band_out = thick * 0.35 * taper
                    band_in = thick * 0.88 * taper
                    if -band_in < signed_d < band_out and taper > 0.05:
                        u = (
                            1.0 - signed_d / max(0.5, band_out)
                            if signed_d >= 0
                            else 1.0 - (-signed_d) / max(0.5, band_in)
                        )
                        val = u * taper * inten
                        px[x, y] = _fire_gradient(val)
        # Soft luminous bloom + leading sparks
        draw = ImageDraw.Draw(cell)
        for s_i in range(7):
            ang_s = a1 - 0.18 * s_i
            r_s = rad + 6.0 + (s_i % 3) * 6.0
            sx = int(round(cx - math.cos(ang_s) * r_s / 1.05))
            sy = int(round(cy + math.sin(ang_s) * r_s / 0.92))
            if 18 <= sx < fw - 18 and 18 <= sy < fh - 18:
                rad_s = 3 if s_i < 2 and f in (1, 2, 3) else 2
                al = 240 if f < 4 else 140
                draw.ellipse(
                    (sx - rad_s, sy - rad_s, sx + rad_s, sy + rad_s), fill=(255, 240, 180, al)
                )
        cell = cell.filter(ImageFilter.GaussianBlur(radius=0.6))
        slash_sheet.paste(cell, (f * fw, 0))

    _assert_zero_border_clip(slash_sheet, fw, fh, "anime_vfx_amber_slash")
    slash_p = out_dir / f"{asset_id}.png"
    slash_sheet.save(slash_p)

    # 2. Smooth 4-frame forward-flying '(' Dragon Crescent Wave projectile
    wave_sheet = Image.new("RGBA", (fw * 4, fh), (0, 0, 0, 0))
    for f in range(4):
        cell = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
        px = cell.load()
        cx, cy = 116.0, 96.0
        pulse = 1.0 + 0.07 * math.sin(f * math.pi * 0.5)
        rad = 60.0 * pulse
        for y in range(16, fh - 16):
            for x in range(16, fw - 16):
                dx = (x - cx) * 1.15
                dy = (y - cy) * 0.88
                r = math.hypot(dx, dy)
                rel = math.atan2(dy, -dx)
                if -1.18 <= rel <= 1.18:
                    taper = math.cos(rel / 1.18 * (math.pi * 0.5)) ** 0.72
                    signed_d = r - rad
                    tail_len = (34.0 + 8.0 * math.sin(y * 0.22 + f * 1.6)) * taper
                    if -tail_len < signed_d < 9.0 * taper:
                        if signed_d >= 0:
                            u = 1.0 - signed_d / max(0.5, 9.0 * taper)
                        else:
                            u = (1.0 - (-signed_d) / max(1.0, tail_len)) ** 1.12
                        px[x, y] = _fire_gradient(u * taper)
        draw = ImageDraw.Draw(cell)
        for st in range(8):
            sy = 38 + st * 17 + ((f * 5 + st * 3) % 5) - 2
            sx0 = 96 + (st % 3) * 10
            sx1 = min(fw - 20, sx0 + 28 + (f % 2) * 10)
            draw.line((sx0, sy, sx1, sy), fill=(255, 200, 96, 175), width=2)
        cell = cell.filter(ImageFilter.GaussianBlur(radius=0.7))
        wave_sheet.paste(cell, (f * fw, 0))

    _assert_zero_border_clip(wave_sheet, fw, fh, "anime_vfx_dragon_wave")
    wave_p = out_dir / "vfx_dragon_wave.png"
    wave_sheet.save(wave_p)

    exported_slash = build_vfx_dual_export(
        out_dir,
        asset_id,
        f"{folder}/{slash_p.name}",
        slash_sheet.size,
        (fw, fh),
        count,
        frame_duration=0.06,
        blend="add",
        anchor_mode="center",
        presentation_tags=("slash", "dragon_flame", "anime", "impact"),
        scaling="smooth",
    )
    exported_wave = build_vfx_dual_export(
        out_dir,
        "vfx_dragon_wave",
        f"{folder}/{wave_p.name}",
        wave_sheet.size,
        (fw, fh),
        4,
        frame_duration=0.07,
        blend="add",
        anchor_mode="center",
        presentation_tags=("projectile", "sword_wave", "dragon_flame", "anime"),
        scaling="smooth",
    )
    qa = _smooth_qa(slash_sheet, fw, fh)
    out_files = [slash_p, wave_p] + [
        Path(v)
        for exp in (exported_slash, exported_wave)
        for k, v in exp.items()
        if v and k.endswith("_json") and Path(v).exists()
    ]
    write_qa_envelope(
        out_dir / f"{asset_id}.qa.json", asset_id=asset_id, qa_metrics=qa, output_files=out_files
    )
    return slash_p, wave_p


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build Smooth High-Res Anime Dragon Knight Hero + 8-Expression Faces."
    )
    parser.add_argument(
        "--masters", required=True, help="Directory with generated master PNG/JPG sheets."
    )
    parser.add_argument(
        "--out",
        default=str(REPO_ROOT / "asset_library" / "vertical_slices" / "anime_hd2d_hero"),
        help="Output asset library directory.",
    )
    args = parser.parse_args()
    masters = Path(args.masters)
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    field_res = build_anime_field(out_root, masters)
    faces_res = build_anime_faces(out_root, masters)
    battle_res = build_anime_battle(out_root, masters)
    slash_p, wave_p = build_anime_vfx(out_root)

    manifest = {
        "style": "smooth_anime_hd2d",
        "scaling": "smooth",
        "character": "dragon_knight_hero",
        "field": {
            "sheet": str(field_res["albedo"].relative_to(out_root)),
            "normal": str(field_res["normal"].relative_to(out_root)),
            "mv_dropin": str(field_res["mv_dropin"].relative_to(out_root)),
            "frame_size": [96, 96],
        },
        "faces": {
            "hd_sheet": str(faces_res["hd_sheet"].relative_to(out_root)),
            "mv_sheet": str(faces_res["mv_sheet"].relative_to(out_root)),
            "mv_dropin": str(faces_res["mv_dropin"].relative_to(out_root)),
            "hd_dropin": str(faces_res["hd_dropin"].relative_to(out_root)),
            "expressions": faces_res["expressions"],
        },
        "battle": {
            "sv_actors_sheet": str(battle_res["albedo"].relative_to(out_root)),
            "normal": str(battle_res["normal"].relative_to(out_root)),
            "mv_dropin": str(battle_res["mv_dropin"].relative_to(out_root)),
            "frame_size": [192, 192],
            "motions": list(MV_SV_MOTIONS),
        },
        "vfx": {
            "slash": str(slash_p.relative_to(out_root)),
            "dragon_wave": str(wave_p.relative_to(out_root)),
            "frame_size": [192, 192],
        },
    }
    write_json(out_root / "manifest.json", manifest)
    print(json.dumps({"status": "ok", "out": str(out_root), "manifest": manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
