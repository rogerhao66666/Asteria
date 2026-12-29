"""OpenGL Y-up tangent-space normal map generator & headless HD-2D Lambertian previewer.

Matches Asteria's ModernGL shader convention in src/asteria/platform/gpu_effects.py:
    vec3 n = texture(u_normals, v_px / u_screen).rgb * 2.0 - 1.0;
    vec3 l = normalize(vec3(d.x, -d.y, u_height));
    float lambert = max(dot(normalize(n), l), 0.0);

Therefore:
- R = +X (right)
- G = +Y (up in OpenGL, opposite of image row y-down!)
- B = +Z (toward viewer)
- Neutral flat surface = (128, 128, 255)
"""

from __future__ import annotations

import math
from typing import Any

from PIL import Image, ImageFilter

NEUTRAL_NORMAL = (128, 128, 255, 255)


def _luma(r: int, g: int, b: int) -> float:
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def _compute_sdf_cell(
    alpha_grid: list[list[bool]],
    w: int,
    h: int,
    max_radius: int = 8,
) -> list[list[float]]:
    """Fast 2-pass Chamfer interior distance transform for smooth sprite cushion bevels."""
    inf = float(max_radius + 4)
    dist = [[inf if alpha_grid[y][x] else 0.0 for x in range(w)] for y in range(h)]
    # Forward pass.
    for y in range(h):
        for x in range(w):
            d = dist[y][x]
            if d == 0.0:
                continue
            if x > 0:
                d = min(d, dist[y][x - 1] + 1.0)
            if y > 0:
                d = min(d, dist[y - 1][x] + 1.0)
                if x > 0:
                    d = min(d, dist[y - 1][x - 1] + 1.414)
                if x + 1 < w:
                    d = min(d, dist[y - 1][x + 1] + 1.414)
            dist[y][x] = d
    # Backward pass.
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            d = dist[y][x]
            if d == 0.0:
                continue
            if x + 1 < w:
                d = min(d, dist[y][x + 1] + 1.0)
            if y + 1 < h:
                d = min(d, dist[y + 1][x] + 1.0)
                if x + 1 < w:
                    d = min(d, dist[y + 1][x + 1] + 1.414)
                if x > 0:
                    d = min(d, dist[y + 1][x - 1] + 1.414)
            dist[y][x] = min(d, float(max_radius))
    return dist


def generate_sprite_normal_map(
    albedo: Image.Image,
    frame_w: int,
    frame_h: int,
    *,
    cushion_strength: float = 0.65,
    luma_strength: float = 0.55,
    cushion_radius: int = 7,
    top_tilt: float = 0.14,
) -> Image.Image:
    """Generate an OpenGL Y-up normal map per frame combining silhouette cushion + luma relief."""
    rgba = albedo.convert("RGBA")
    sw, sh = rgba.size
    cols = max(1, sw // frame_w)
    rows = max(1, sh // frame_h)
    out = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    px = rgba.load()
    opx = out.load()

    for r_idx in range(rows):
        for c_idx in range(cols):
            fx0 = c_idx * frame_w
            fy0 = r_idx * frame_h
            alpha = [
                [px[fx0 + x, fy0 + y][3] >= 16 for x in range(frame_w)] for y in range(frame_h)
            ]
            luma = [
                [_luma(*px[fx0 + x, fy0 + y][:3]) if alpha[y][x] else 0.0 for x in range(frame_w)]
                for y in range(frame_h)
            ]
            sdf = _compute_sdf_cell(alpha, frame_w, frame_h, max_radius=cushion_radius)

            # Build normalized height field per cell: soft pillow curve + luma detail.
            height = [[0.0] * frame_w for _ in range(frame_h)]
            for y in range(frame_h):
                for x in range(frame_w):
                    if not alpha[y][x]:
                        continue
                    t = min(1.0, sdf[y][x] / float(max(1, cushion_radius)))
                    cushion = math.sqrt(max(0.0, 2.0 * t - t * t))
                    height[y][x] = cushion * cushion_strength + luma[y][x] * luma_strength

            for y in range(frame_h):
                for x in range(frame_w):
                    if not alpha[y][x]:
                        opx[fx0 + x, fy0 + y] = (0, 0, 0, 0)
                        continue

                    # Sobel gradient on height field inside frame bounds.
                    def h_at(
                        xx: int,
                        yy: int,
                        _height: list[list[float]] = height,
                        _alpha: list[list[bool]] = alpha,
                    ) -> float:
                        cx = max(0, min(frame_w - 1, xx))
                        cy = max(0, min(frame_h - 1, yy))
                        return _height[cy][cx] if _alpha[cy][cx] else 0.0

                    gx = (
                        (h_at(x + 1, y - 1) + 2.0 * h_at(x + 1, y) + h_at(x + 1, y + 1))
                        - (h_at(x - 1, y - 1) + 2.0 * h_at(x - 1, y) + h_at(x - 1, y + 1))
                    ) * 0.25
                    gy = (
                        (h_at(x - 1, y + 1) + 2.0 * h_at(x, y + 1) + h_at(x + 1, y + 1))
                        - (h_at(x - 1, y - 1) + 2.0 * h_at(x, y - 1) + h_at(x + 1, y - 1))
                    ) * 0.25

                    # In image coords: +gx means height rises to right -> surface normal tilts -X.
                    # In OpenGL Y-up: +gy (height rises downward) -> normal tilts +Y (upward)!
                    nx = -gx * 1.4
                    ny = gy * 1.4 + top_tilt
                    nz = 1.0
                    inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                    nx *= inv
                    ny *= inv
                    nz *= inv
                    nr = max(0, min(255, int(round((nx * 0.5 + 0.5) * 255.0))))
                    ng = max(0, min(255, int(round((ny * 0.5 + 0.5) * 255.0))))
                    nb = max(0, min(255, int(round((nz * 0.5 + 0.5) * 255.0))))
                    opx[fx0 + x, fy0 + y] = (nr, ng, nb, 255)
    return out


def generate_height_normal_map(
    height_img: Image.Image,
    *,
    strength: float = 2.4,
    tile_w: int = 32,
    tile_h: int = 32,
    wrap_per_tile: bool = True,
) -> Image.Image:
    """Convert a grayscale height map (e.g., tileset stone/brick relief) to OpenGL Y-up normals."""
    gray = height_img.convert("L")
    w, h = gray.size
    gpx = gray.load()
    out = Image.new("RGBA", (w, h), NEUTRAL_NORMAL)
    opx = out.load()

    for y in range(h):
        ty0 = (y // tile_h) * tile_h
        for x in range(w):
            tx0 = (x // tile_w) * tile_w

            def sample(xx: int, yy: int, _tx0: int = tx0, _ty0: int = ty0) -> float:
                if wrap_per_tile:
                    sx = _tx0 + ((xx - _tx0) % tile_w)
                    sy = _ty0 + ((yy - _ty0) % tile_h)
                else:
                    sx = max(0, min(w - 1, xx))
                    sy = max(0, min(h - 1, yy))
                return gpx[sx, sy] / 255.0

            gx = (
                (sample(x + 1, y - 1) + 2.0 * sample(x + 1, y) + sample(x + 1, y + 1))
                - (sample(x - 1, y - 1) + 2.0 * sample(x - 1, y) + sample(x - 1, y + 1))
            ) * 0.25
            gy = (
                (sample(x - 1, y + 1) + 2.0 * sample(x, y + 1) + sample(x + 1, y + 1))
                - (sample(x - 1, y - 1) + 2.0 * sample(x, y - 1) + sample(x + 1, y - 1))
            ) * 0.25

            nx = -gx * strength
            ny = gy * strength
            nz = 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            nr = max(0, min(255, int(round((nx * inv * 0.5 + 0.5) * 255.0))))
            ng = max(0, min(255, int(round((ny * inv * 0.5 + 0.5) * 255.0))))
            nb = max(0, min(255, int(round((nz * inv * 0.5 + 0.5) * 255.0))))
            opx[x, y] = (nr, ng, nb, 255)
    return out


def render_hd2d_lit_preview(
    world_albedo: Image.Image,
    world_normal: Image.Image,
    lights: list[dict[str, Any]],
    *,
    ambient: tuple[float, float, float] = (0.28, 0.31, 0.44),
    bloom_threshold: float = 0.78,
    bloom_intensity: float = 0.45,
    vignette: float = 0.28,
) -> Image.Image:
    """Headless CPU reference renderer matching Asteria gpu_effects Lambert + Bloom + Grade."""
    alb = world_albedo.convert("RGBA")
    nrm = world_normal.convert("RGBA")
    w, h = alb.size
    apx = alb.load()
    npx = nrm.load()

    lit = Image.new("RGB", (w, h), (0, 0, 0))
    lpx = lit.load()
    bright = Image.new("RGB", (w, h), (0, 0, 0))
    bpx = bright.load()

    cx_mid = w * 0.5
    cy_mid = h * 0.5
    max_r = math.hypot(cx_mid, cy_mid)

    for y in range(h):
        for x in range(w):
            ar, ag, ab, _ = apx[x, y]
            nr, ng, nb, na = npx[x, y]
            if na < 16:
                nx, ny, nz = 0.0, 0.0, 1.0
            else:
                nx = nr / 127.5 - 1.0
                ny = ng / 127.5 - 1.0
                nz = nb / 127.5 - 1.0
                nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                nx, ny, nz = nx / nlen, ny / nlen, nz / nlen

            lr, lg, lb = ambient
            for lt in lights:
                dx = lt["x"] - x
                dy = lt["y"] - y
                rad = float(lt["radius"])
                dist = math.hypot(dx, dy)
                if dist >= rad:
                    continue
                fall = 1.0 - dist / rad
                fall *= fall
                lh = float(lt.get("height", 28.0))
                llen = math.sqrt(dx * dx + dy * dy + lh * lh) or 1.0
                # Exact Asteria gpu_effects.py formula: vec3(d.x, -d.y, u_height)
                lambert = max(0.0, (nx * dx + ny * (-dy) + nz * lh) / llen)
                inten = float(lt.get("intensity", 1.2)) * fall * lambert
                cr, cg, cb = lt["color"]
                lr += cr * inten
                lg += cg * inten
                lb += cb * inten

            r_f = (ar / 255.0) * lr
            g_f = (ag / 255.0) * lg
            b_f = (ab / 255.0) * lb

            # Bright-pass extraction for bloom.
            peak = max(r_f, g_f, b_f)
            if peak > bloom_threshold:
                k = (peak - bloom_threshold) / max(0.05, peak)
                bpx[x, y] = (
                    min(255, int(r_f * k * 255)),
                    min(255, int(g_f * k * 255)),
                    min(255, int(b_f * k * 255)),
                )

            lpx[x, y] = (
                min(255, int(max(0.0, r_f) * 255)),
                min(255, int(max(0.0, g_f) * 255)),
                min(255, int(max(0.0, b_f) * 255)),
            )

    if bloom_intensity > 0.0:
        blurred = bright.filter(ImageFilter.GaussianBlur(radius=max(2, w // 90)))
        blpx = blurred.load()
        for y in range(h):
            for x in range(w):
                r, g, b = lpx[x, y]
                br, bg, bb = blpx[x, y]
                # Subtle radial vignette matching HD-2D presentation.
                vf = 1.0 - vignette * ((math.hypot(x - cx_mid, y - cy_mid) / max_r) ** 2)
                lpx[x, y] = (
                    min(255, int((r + br * bloom_intensity) * vf)),
                    min(255, int((g + bg * bloom_intensity) * vf)),
                    min(255, int((b + bb * bloom_intensity) * vf)),
                )
    return lit
