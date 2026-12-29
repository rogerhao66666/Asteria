"""Pixel & Hi-bit image operations aligned with agent-sprite-forge & Asteria.

Provides:
- Border-ring YCbCr chroma-key matting + edge despill + enclosed pocket cleanup
- Alpha hygiene (binary alpha for pixel art, RGB zeroed under alpha == 0)
- Hi-bit 8x8 majority-vote downscaling & Bold-Pixel 4x4 2-cluster OKLab downscaling
- Lone-pixel cleanup (preserving eye glints) & 1px 4-neighbor auto/selective outlines
- Unified stance/feet anchor alignment & Asteria normalized pivot + body_height metrics
- Pixel QA checks (partial alpha, off-palette, outline gaps, L-corners, loop seam)
"""

from __future__ import annotations

import math
from collections import Counter, deque
from typing import Any

from PIL import Image

from .oklab import (
    RGB,
    PaletteMapper,
    derive_auto_outline,
    learn_palette_oklab,
    rgb_to_oklab,
    selective_outline_color,
)


def _rgb_to_ycbcr(rgb: RGB) -> tuple[float, float, float]:
    r, g, b = rgb
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return (y, cb, cr)


def estimate_border_key(img: Image.Image) -> RGB:
    """Estimate background chroma-key color from the 2px outer border ring."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    samples: Counter[RGB] = Counter()
    for x in range(w):
        for y in (0, 1, max(0, h - 2), h - 1):
            r, g, b, a = px[x, y]
            if a > 128:
                samples[(r & 0xFC, g & 0xFC, b & 0xFC)] += 1
    for y in range(h):
        for x in (0, 1, max(0, w - 2), w - 1):
            r, g, b, a = px[x, y]
            if a > 128:
                samples[(r & 0xFC, g & 0xFC, b & 0xFC)] += 1
    if not samples:
        return (255, 0, 255)
    top_r, top_g, top_b = samples.most_common(1)[0][0]
    return (min(255, top_r + 2), min(255, top_g + 2), min(255, top_b + 2))


def chroma_key_clean(
    img: Image.Image,
    key_rgb: RGB | None = None,
    *,
    chroma_tol: float = 54.0,
    soft_band: float = 22.0,
    remove_pockets: bool = True,
    despill: bool = True,
) -> tuple[Image.Image, dict[str, Any]]:
    """Remove solid chroma-key background via luma-weighted YCbCr flood + pocket cleanup."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    if key_rgb is None:
        key_rgb = estimate_border_key(rgba)
    ky, kcb, kcr = _rgb_to_ycbcr(key_rgb)
    px = rgba.load()

    def key_dist(rgb: RGB) -> float:
        y, cb, cr = _rgb_to_ycbcr(rgb)
        # Weight chroma heavily so dark/bright subject pixels aren't falsely keyed.
        return math.hypot((cb - kcb) * 1.35, (cr - kcr) * 1.35) + abs(y - ky) * 0.22

    # 1. Flood-fill from border to mark exterior background.
    visited = bytearray(w * h)
    bg_mask = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()
    hard_limit = chroma_tol + soft_band

    def try_seed(x: int, y: int) -> None:
        idx = y * w + x
        if visited[idx]:
            return
        r, g, b, a = px[x, y]
        if a < 16 or key_dist((r, g, b)) <= hard_limit:
            visited[idx] = 1
            bg_mask[idx] = 1
            q.append((x, y))

    for x in range(w):
        try_seed(x, 0)
        try_seed(x, h - 1)
    for y in range(h):
        try_seed(0, y)
        try_seed(w - 1, y)

    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                nidx = ny * w + nx
                if not visited[nidx]:
                    r, g, b, a = px[nx, ny]
                    if a < 16 or key_dist((r, g, b)) <= hard_limit:
                        visited[nidx] = 1
                        bg_mask[nidx] = 1
                        q.append((nx, ny))

    # 2. Optional enclosed key pocket removal (e.g., gaps between legs/arms).
    pockets_removed = 0
    if remove_pockets:
        tight_tol = chroma_tol * 0.72
        for y in range(h):
            row_off = y * w
            for x in range(w):
                idx = row_off + x
                if bg_mask[idx]:
                    continue
                r, g, b, a = px[x, y]
                if a >= 16 and key_dist((r, g, b)) <= tight_tol:
                    bg_mask[idx] = 1
                    pockets_removed += 1

    # 3. Compose output with edge unmixing / despill.
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()
    is_magenta = key_rgb[0] > 180 and key_rgb[2] > 180 and key_rgb[1] < 90
    is_green = key_rgb[1] > 180 and key_rgb[0] < 90 and key_rgb[2] < 90

    for y in range(h):
        row_off = y * w
        for x in range(w):
            idx = row_off + x
            r, g, b, a = px[x, y]
            if bg_mask[idx] or a < 16:
                opx[x, y] = (0, 0, 0, 0)
                continue
            d = key_dist((r, g, b))
            # Check if adjacent to background for edge despill.
            on_edge = False
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < w and 0 <= ny < h and bg_mask[ny * w + nx]:
                    on_edge = True
                    break
            if on_edge and d < hard_limit + 36.0:
                alpha_f = max(0.0, min(1.0, (d - chroma_tol) / max(1.0, soft_band + 22.0)))
                na = int(round(a * alpha_f))
                if na < 72:
                    opx[x, y] = (0, 0, 0, 0)
                    continue
                if despill:
                    if is_magenta and r > g + 16 and b > g + 16:
                        neutral = int((min(r, b) + g) * 0.5)
                        r = min(r, neutral)
                        b = min(b, neutral)
                    elif is_green:
                        g = min(g, max(r, b))
                opx[x, y] = (r, g, b, na)
            else:
                if despill and is_magenta and r > g + 42 and b > g + 42 and abs(r - b) < 48:
                    # Clamp 4:2:0 JPEG magenta bleed inside narrow outline edges.
                    neutral = int(min(r, b) * 0.4 + g * 0.6)
                    r = min(r, neutral + 12)
                    b = min(b, neutral + 12)
                opx[x, y] = (r, g, b, a)

    return out, {
        "key_rgb": list(key_rgb),
        "pockets_removed": pockets_removed,
    }


def apply_alpha_hygiene(
    img: Image.Image,
    *,
    binary_alpha: bool = True,
    alpha_threshold: int = 128,
    drop_specks: bool = True,
) -> Image.Image:
    """Enforce zero RGB under alpha==0, optional binary alpha, and isolated 1px speck removal."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if binary_alpha:
                if a >= alpha_threshold:
                    opx[x, y] = (r, g, b, 255)
                else:
                    opx[x, y] = (0, 0, 0, 0)
            else:
                if a <= 4:
                    opx[x, y] = (0, 0, 0, 0)
                else:
                    opx[x, y] = (r, g, b, a)

    if drop_specks:
        # Remove completely isolated 1px islands (0 opaque 8-neighbors).
        copy_px = out.copy().load()
        for y in range(h):
            for x in range(w):
                if copy_px[x, y][3] == 0:
                    continue
                neighbors = 0
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < w and 0 <= ny < h and copy_px[nx, ny][3] > 0:
                            neighbors += 1
                if neighbors == 0:
                    opx[x, y] = (0, 0, 0, 0)
    return out


def opaque_bbox(img: Image.Image, alpha_min: int = 16) -> tuple[int, int, int, int] | None:
    """Bounding box (x0, y0, x1_excl, y1_excl) of pixels with alpha > alpha_min."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    x0, y0, x1, y1 = w, h, 0, 0
    found = False
    for y in range(h):
        for x in range(w):
            if px[x, y][3] > alpha_min:
                found = True
                if x < x0:
                    x0 = x
                if y < y0:
                    y0 = y
                if x + 1 > x1:
                    x1 = x + 1
                if y + 1 > y1:
                    y1 = y + 1
    return (x0, y0, x1, y1) if found else None


def stance_anchor_px(img: Image.Image, alpha_min: int = 16) -> tuple[float, float]:
    """Compute agent-sprite-forge stance anchor: bottom-quarter support midpoint + lowest row."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    box = opaque_bbox(rgba, alpha_min)
    if box is None:
        return (w * 0.5, float(h))
    x0, y0, x1, y1 = box
    px = rgba.load()
    band_top = max(y0, y1 - max(1, (y1 - y0) // 4))
    xs: list[int] = []
    for y in range(band_top, y1):
        for x in range(x0, x1):
            if px[x, y][3] > alpha_min:
                xs.append(x)
    ax = (min(xs) + max(xs) + 1) * 0.5 if xs else (x0 + x1) * 0.5
    return (ax, float(y1))


def hibit_downsample(
    img: Image.Image,
    target_w: int,
    target_h: int,
    palette: list[RGB],
    *,
    supersample: int = 4,
    coverage_threshold: float = 0.45,
    prev_indices: list[int] | None = None,
    hysteresis_ratio: float = 0.80,
) -> tuple[Image.Image, list[int]]:
    """Hi-bit majority-vote indexed downscale (no color blending, binary alpha)."""
    rgba = img.convert("RGBA")
    sw, sh = target_w * supersample, target_h * supersample
    scaled = rgba.resize((sw, sh), Image.Resampling.LANCZOS)
    spx = scaled.load()
    mapper = PaletteMapper(palette)

    out = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    opx = out.load()
    total_sub = supersample * supersample
    indices: list[int] = [-1] * (target_w * target_h)

    for ty in range(target_h):
        sy0 = ty * supersample
        for tx in range(target_w):
            sx0 = tx * supersample
            opaque_count = 0
            votes: Counter[int] = Counter()
            for dy in range(supersample):
                for dx in range(supersample):
                    r, g, b, a = spx[sx0 + dx, sy0 + dy]
                    if a >= 128:
                        opaque_count += 1
                        votes[mapper.nearest_index((r, g, b))] += 1
            idx_pos = ty * target_w + tx
            prev_i = prev_indices[idx_pos] if prev_indices else -1
            thresh = 0.33 if prev_i >= 0 else coverage_threshold
            if opaque_count < total_sub * thresh or not votes:
                opx[tx, ty] = (0, 0, 0, 0)
                continue
            winner, wcount = votes.most_common(1)[0]
            if prev_i >= 0 and prev_i in votes and votes[prev_i] >= wcount * hysteresis_ratio:
                winner = prev_i
            indices[idx_pos] = winner
            rgb = mapper.palette[winner]
            opx[tx, ty] = (rgb[0], rgb[1], rgb[2], 255)

    return out, indices


def cleanup_lone_pixels(img: Image.Image, preserve_contrast_l: float = 0.22) -> Image.Image:
    """Two-pass 4-neighbor lone-pixel cleanup while preserving high-contrast eye glints."""
    cur = img.convert("RGBA")
    w, h = cur.size
    for _ in range(2):
        px = cur.load()
        nxt = cur.copy()
        npx = nxt.load()
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a == 0:
                    continue
                col = (r, g, b)
                n_cols: list[RGB] = []
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and px[nx, ny][3] > 0:
                        nr, ng, nb, _ = px[nx, ny]
                        n_cols.append((nr, ng, nb))
                if len(n_cols) < 3 or col in n_cols:
                    continue
                # Preserve bright/dark glints (eyes, specular dots).
                l_self = rgb_to_oklab(col)[0]
                if all(abs(l_self - rgb_to_oklab(nc)[0]) >= preserve_contrast_l for nc in n_cols):
                    continue
                major, mcount = Counter(n_cols).most_common(1)[0]
                if mcount >= 2:
                    npx[x, y] = (major[0], major[1], major[2], 255)
        cur = nxt
    return cur


def add_pixel_outline(
    img: Image.Image,
    mode: str = "auto",
    *,
    palette: list[RGB] | None = None,
    outline_rgb: RGB | None = None,
) -> tuple[Image.Image, RGB | None]:
    """Add a 1px 4-adjacent outline around opaque pixels (mode: auto|selective|fixed|none)."""
    if mode == "none":
        return img.convert("RGBA"), None
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    opaque_rgb: list[RGB] = [
        (px[x, y][0], px[x, y][1], px[x, y][2])
        for y in range(h)
        for x in range(w)
        if px[x, y][3] > 0
    ]
    if not opaque_rgb:
        return rgba, None

    if mode == "fixed" and outline_rgb is not None:
        chosen_auto: RGB | None = outline_rgb
    elif mode == "auto":
        chosen_auto = outline_rgb or derive_auto_outline(opaque_rgb)
    else:
        chosen_auto = None

    pal = palette or list(dict.fromkeys(opaque_rgb))
    out = rgba.copy()
    opx = out.load()

    for y in range(h):
        for x in range(w):
            if px[x, y][3] > 0:
                continue
            adj: list[RGB] = []
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < w and 0 <= ny < h and px[nx, ny][3] > 0:
                    nr, ng, nb, _ = px[nx, ny]
                    adj.append((nr, ng, nb))
            if not adj:
                continue
            if mode == "selective":
                darkest_adj = min(adj, key=lambda c: rgb_to_oklab(c)[0])
                col = selective_outline_color(darkest_adj, pal)
            else:
                col = chosen_auto if chosen_auto is not None else (24, 20, 32)
            opx[x, y] = (col[0], col[1], col[2], 255)
    return out, chosen_auto


def fit_master_to_cell(
    master_rgba: Image.Image,
    cell_w: int,
    cell_h: int,
    body_height: int,
    *,
    bottom_margin: int = 2,
    palette_size: int = 20,
    base_palette: list[RGB] | None = None,
    outline_mode: str = "auto",
    outline_rgb: RGB | None = None,
    supersample: int = 4,
) -> tuple[Image.Image, list[RGB], RGB | None]:
    """Downscale a high-res matted master into a crisp pixel cell with unified feet baseline."""
    box = opaque_bbox(master_rgba, alpha_min=32)
    if box is None:
        return Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0)), list(base_palette or ()), None
    crop = master_rgba.crop(box)
    cw, ch = crop.size
    # Reserve 2px for 1px outline if enabled.
    inner_h = max(8, body_height - (2 if outline_mode != "none" else 0))
    max_inner_w = max(8, cell_w - (4 if outline_mode != "none" else 2))
    scale = min(inner_h / max(1, ch), max_inner_w / max(1, cw))
    tw = max(4, int(round(cw * scale)))
    th = max(4, int(round(ch * scale)))

    # Learn palette from high-res opaque pixels.
    cpx = crop.load()
    sample_step = max(1, int(math.sqrt((cw * ch) / 25000.0)))
    samples = [
        (cpx[x, y][0], cpx[x, y][1], cpx[x, y][2])
        for y in range(0, ch, sample_step)
        for x in range(0, cw, sample_step)
        if cpx[x, y][3] >= 180
    ]
    palette = learn_palette_oklab(samples, k=palette_size, base_palette=base_palette)
    down, _ = hibit_downsample(crop, tw, th, palette, supersample=supersample)
    down = apply_alpha_hygiene(down, binary_alpha=True, drop_specks=True)
    down = cleanup_lone_pixels(down)

    # Paste onto target cell aligned to bottom baseline & horizontal center.
    canvas = Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0))
    ox = (cell_w - tw) // 2
    oy = cell_h - bottom_margin - th - (1 if outline_mode != "none" else 0)
    oy = max(1 if outline_mode != "none" else 0, oy)
    canvas.paste(down, (ox, oy), down)

    outlined, used_outline = add_pixel_outline(
        canvas, mode=outline_mode, palette=palette, outline_rgb=outline_rgb
    )
    outlined = apply_alpha_hygiene(outlined, binary_alpha=True, drop_specks=True)
    final_pal = list(dict.fromkeys(palette + ([used_outline] if used_outline else [])))
    return outlined, final_pal, used_outline


def quantize_sheet_frames(
    sheet: Image.Image,
    frame_w: int,
    frame_h: int,
    *,
    palette: list[RGB] | None = None,
    palette_size: int = 24,
    binary_alpha: bool = True,
    hysteresis_margin: float = 0.0004,
) -> tuple[Image.Image, list[RGB]]:
    """Quantize every frame of a sprite sheet to a shared OKLab palette with hygiene."""
    rgba = sheet.convert("RGBA")
    sw, sh = rgba.size
    cols = sw // frame_w
    rows = sh // frame_h
    px = rgba.load()

    if palette is None:
        samples = [
            (px[x, y][0], px[x, y][1], px[x, y][2])
            for y in range(sh)
            for x in range(sw)
            if px[x, y][3] >= 128
        ]
        palette = learn_palette_oklab(samples, k=palette_size)

    mapper = PaletteMapper(palette)
    out = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    opx = out.load()

    for r_idx in range(rows):
        prev_frame: list[int] | None = None
        for c_idx in range(cols):
            fx0 = c_idx * frame_w
            fy0 = r_idx * frame_h
            cur_frame = [-1] * (frame_w * frame_h)
            for y in range(frame_h):
                for x in range(frame_w):
                    r, g, b, a = px[fx0 + x, fy0 + y]
                    if binary_alpha:
                        if a < 128:
                            opx[fx0 + x, fy0 + y] = (0, 0, 0, 0)
                            continue
                        na = 255
                    else:
                        if a <= 4:
                            opx[fx0 + x, fy0 + y] = (0, 0, 0, 0)
                            continue
                        na = a
                    pos = y * frame_w + x
                    prev_i = prev_frame[pos] if prev_frame else -1
                    idx = mapper.nearest_index(
                        (r, g, b),
                        prev_index=prev_i if prev_i >= 0 else None,
                        margin=hysteresis_margin,
                    )
                    cur_frame[pos] = idx
                    pr, pg, pb = mapper.palette[idx]
                    opx[fx0 + x, fy0 + y] = (pr, pg, pb, na)
            prev_frame = cur_frame

    return out, mapper.palette


def run_pixel_qa(
    img: Image.Image,
    frame_w: int,
    frame_h: int,
    *,
    expect_binary_alpha: bool = True,
    max_colors: int = 48,
) -> dict[str, Any]:
    """Run agent-sprite-forge style pixel QA metrics on a sprite sheet or tileset."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()

    partial_alpha = 0
    dirty_transparent_rgb = 0
    colors: set[RGB] = set()
    opaque_pixels = 0

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                if r != 0 or g != 0 or b != 0:
                    dirty_transparent_rgb += 1
            elif a < 255:
                partial_alpha += 1
                opaque_pixels += 1
                colors.add((r, g, b))
            else:
                opaque_pixels += 1
                colors.add((r, g, b))

    cols = w // frame_w if frame_w > 0 else 1
    rows = h // frame_h if frame_h > 0 else 1
    divisible = (w % frame_w == 0) and (h % frame_h == 0)

    # Check non-empty frames & per-frame body heights.
    empty_frames = 0
    body_heights: list[int] = []
    foot_rows: list[int] = []
    for r_idx in range(rows):
        for c_idx in range(cols):
            cell = rgba.crop(
                (c_idx * frame_w, r_idx * frame_h, (c_idx + 1) * frame_w, (r_idx + 1) * frame_h)
            )
            box = opaque_bbox(cell, alpha_min=16)
            if box is None:
                empty_frames += 1
            else:
                body_heights.append(box[3] - box[1])
                foot_rows.append(box[3])

    checks = [
        {
            "id": "grid_divisible",
            "status": "pass" if divisible else "fail",
            "value": [w, h, frame_w, frame_h],
            "threshold": "exact multiple",
        },
        {
            "id": "transparent_rgb_zeroed",
            "status": "pass" if dirty_transparent_rgb == 0 else "fail",
            "value": dirty_transparent_rgb,
            "threshold": 0,
        },
        {
            "id": "binary_alpha",
            "status": ("pass" if (not expect_binary_alpha or partial_alpha == 0) else "warn"),
            "value": partial_alpha,
            "threshold": 0 if expect_binary_alpha else "any",
        },
        {
            "id": "palette_budget",
            "status": "pass" if len(colors) <= max_colors else "warn",
            "value": len(colors),
            "threshold": max_colors,
        },
    ]

    overall = "pass"
    if any(c["status"] == "fail" for c in checks):
        overall = "fail"
    elif any(c["status"] == "warn" for c in checks):
        overall = "warn"

    median_body_h = sorted(body_heights)[len(body_heights) // 2] if body_heights else frame_h
    median_foot = sorted(foot_rows)[len(foot_rows) // 2] if foot_rows else frame_h
    return {
        "status": overall,
        "image_size": [w, h],
        "frame_size": [frame_w, frame_h],
        "grid": [cols, rows],
        "opaque_pixels": opaque_pixels,
        "unique_colors": len(colors),
        "empty_frames": empty_frames,
        "median_body_height_px": median_body_h,
        "recommended_pivot": [0.5, round(median_foot / max(1, frame_h), 4)],
        "checks": checks,
    }
