"""Pure-Python OKLab color space, deterministic k-means++ palette learning, and outline math.

Follows agent-sprite-forge conventions:
- OKLab perceptual space for palette clustering, spacing, and outline derivation.
- Deterministic seeding so repeated builds are byte-identical.
- Supports locking/extending an existing palette without churning existing colors.
"""

from __future__ import annotations

import math
import random
from collections import Counter

RGB = tuple[int, int, int]
OKLab = tuple[float, float, float]


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def rgb_to_oklab(rgb: RGB) -> OKLab:
    r = _srgb_to_linear(rgb[0] / 255.0)
    g = _srgb_to_linear(rgb[1] / 255.0)
    b = _srgb_to_linear(rgb[2] / 255.0)

    l_val = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m_val = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s_val = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = _cbrt(l_val)
    m_ = _cbrt(m_val)
    s_ = _cbrt(s_val)

    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_out = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return (L, a, b_out)


def oklab_to_rgb(lab: OKLab) -> RGB:
    L, a, b = lab
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l_val = l_ * l_ * l_
    m_val = m_ * m_ * m_
    s_val = s_ * s_ * s_

    r = +4.0767416621 * l_val - 3.3077115913 * m_val + 0.2309699292 * s_val
    g = -1.2684380046 * l_val + 2.6097574011 * m_val - 0.3413193965 * s_val
    b_out = -0.0041960863 * l_val - 0.7034186147 * m_val + 1.7076147010 * s_val

    return (
        int(round(_linear_to_srgb(r) * 255.0)),
        int(round(_linear_to_srgb(g) * 255.0)),
        int(round(_linear_to_srgb(b_out) * 255.0)),
    )


def oklab_dist_sq(c1: OKLab, c2: OKLab) -> float:
    dl = c1[0] - c2[0]
    da = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return dl * dl + da * da + db * db


def rgb_to_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def hex_to_rgb(hx: str) -> RGB:
    s = hx.strip().lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _bucket_samples(pixels: list[RGB], max_buckets: int = 2048) -> list[tuple[OKLab, int]]:
    """Aggregate RGB pixels into weighted 5-bit color buckets for fast pure-Python k-means++."""
    counts: Counter[RGB] = Counter()
    for r, g, b in pixels:
        counts[(r & 0xF8, g & 0xF8, b & 0xF8)] += 1
    items = counts.most_common(max_buckets)
    return [(rgb_to_oklab((r + 4, g + 4, b + 4)), w) for (r, g, b), w in items]


def learn_palette_oklab(
    pixels: list[RGB],
    k: int = 16,
    *,
    base_palette: list[RGB] | None = None,
    shade_gap: float = 0.035,
    seed: int = 42,
    iters: int = 18,
) -> list[RGB]:
    """Deterministic weighted OKLab k-means++ palette learning with optional locked base colors."""
    locked = list(dict.fromkeys(base_palette or ()))
    if not pixels:
        return locked or [(24, 20, 32)]
    buckets = _bucket_samples(pixels)
    if len(buckets) <= k and not locked:
        cols = [oklab_to_rgb(lab) for lab, _ in buckets]
        return _space_palette(cols, [], shade_gap)

    rng = random.Random(seed)
    centers: list[OKLab] = [rgb_to_oklab(c) for c in locked]
    n_locked = len(centers)

    # Deterministic k-means++ initialization for remaining slots.
    if not centers:
        # Start with highest-weight bucket for stability.
        centers.append(buckets[0][0])

    while len(centers) < max(k, n_locked):
        weights: list[float] = []
        total = 0.0
        for lab, w in buckets:
            d2 = min(oklab_dist_sq(lab, c) for c in centers)
            val = d2 * w
            weights.append(val)
            total += val
        if total <= 1e-12:
            break
        target = rng.random() * total
        acc = 0.0
        chosen = buckets[-1][0]
        for (lab, _), val in zip(buckets, weights):
            acc += val
            if acc >= target:
                chosen = lab
                break
        centers.append(chosen)

    # Weighted Lloyd iterations (locked centers stay fixed).
    k_eff = len(centers)
    for _ in range(iters):
        sums = [[0.0, 0.0, 0.0, 0.0] for _ in range(k_eff)]
        for lab, w in buckets:
            best_i = 0
            best_d = 1e9
            for i, c in enumerate(centers):
                d = oklab_dist_sq(lab, c)
                if d < best_d:
                    best_d = d
                    best_i = i
            s = sums[best_i]
            s[0] += lab[0] * w
            s[1] += lab[1] * w
            s[2] += lab[2] * w
            s[3] += w
        moved = 0.0
        for i in range(n_locked, k_eff):
            s = sums[i]
            if s[3] > 0:
                new_c = (s[0] / s[3], s[1] / s[3], s[2] / s[3])
                moved = max(moved, oklab_dist_sq(new_c, centers[i]))
                centers[i] = new_c
        if moved < 1e-7:
            break

    learned = [oklab_to_rgb(c) for c in centers[n_locked:]]
    return _space_palette(learned, locked, shade_gap)


def _space_palette(
    candidates: list[RGB],
    locked: list[RGB],
    shade_gap: float,
) -> list[RGB]:
    """Merge near-duplicate learned colors closer than shade_gap in OKLab."""
    result: list[RGB] = list(locked)
    labs: list[OKLab] = [rgb_to_oklab(c) for c in result]
    gap_sq = shade_gap * shade_gap

    # Sort candidates by luminance so darkest and brightest survive cleanly.
    ordered = sorted(
        dict.fromkeys(candidates),
        key=lambda c: rgb_to_oklab(c)[0],
    )
    for idx, col in enumerate(ordered):
        lab = rgb_to_oklab(col)
        is_extreme = idx == 0 or idx == len(ordered) - 1
        if not is_extreme and any(oklab_dist_sq(lab, ex) < gap_sq for ex in labs):
            continue
        result.append(col)
        labs.append(lab)
    return result


def derive_auto_outline(pixels: list[RGB], target_l: float = 0.22) -> RGB:
    """Derive a hue-harmonized dark outline at OKLab L=0.22 from dominant saturated colors."""
    if not pixels:
        return (24, 20, 32)
    sum_a = 0.0
    sum_b = 0.0
    total_w = 0.0
    for rgb in pixels[:: max(1, len(pixels) // 4000)]:
        L, a, b = rgb_to_oklab(rgb)
        chroma = math.hypot(a, b)
        if chroma > 0.025 and 0.18 < L < 0.88:
            w = chroma * chroma
            sum_a += a * w
            sum_b += b * w
            total_w += w
    if total_w <= 1e-6:
        return oklab_to_rgb((target_l, 0.01, -0.02))
    mean_a = sum_a / total_w
    mean_b = sum_b / total_w
    chroma = math.hypot(mean_a, mean_b)
    scale = min(0.055, chroma * 0.45) / max(chroma, 1e-6)
    return oklab_to_rgb((target_l, mean_a * scale, mean_b * scale))


def selective_outline_color(neighbor_rgb: RGB, palette: list[RGB]) -> RGB:
    """Pick a dark hue-preserving palette color for selective 1px outlining."""
    n_lab = rgb_to_oklab(neighbor_rgb)
    best: RGB | None = None
    best_score = 1e9
    darkest = min(palette, key=lambda c: rgb_to_oklab(c)[0])
    for col in palette:
        c_lab = rgb_to_oklab(col)
        if c_lab[0] <= 0.34 and (n_lab[0] - c_lab[0]) >= 0.18:
            # Prefer similar hue (a, b) while remaining dark.
            da = c_lab[1] - n_lab[1] * 0.5
            db = c_lab[2] - n_lab[2] * 0.5
            score = da * da + db * db + c_lab[0] * 0.08
            if score < best_score:
                best_score = score
                best = col
    return best if best is not None else darkest


class PaletteMapper:
    """Cached OKLab nearest-color lookup with optional temporal hysteresis."""

    def __init__(self, palette: list[RGB]) -> None:
        self.palette = list(dict.fromkeys(palette))
        self.labs = [rgb_to_oklab(c) for c in self.palette]
        self._cache: dict[RGB, int] = {}

    def nearest_index(self, rgb: RGB, prev_index: int | None = None, margin: float = 0.0) -> int:
        if prev_index is None or margin <= 0.0:
            cached = self._cache.get(rgb)
            if cached is not None:
                return cached
        lab = rgb_to_oklab(rgb)
        best_i = 0
        best_d = 1e9
        for i, plab in enumerate(self.labs):
            d = oklab_dist_sq(lab, plab)
            if d < best_d:
                best_d = d
                best_i = i
        if prev_index is not None and 0 <= prev_index < len(self.labs) and margin > 0.0:
            prev_d = oklab_dist_sq(lab, self.labs[prev_index])
            if prev_d <= best_d + margin:
                return prev_index
        self._cache[rgb] = best_i
        return best_i
