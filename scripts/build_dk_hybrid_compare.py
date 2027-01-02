#!/usr/bin/env python3
"""Build a 3-way side-by-side comparison:
  1. Pure 2-Bone IK Rig (v5)
  2. Priconne-style Hybrid Swap (v5 rig for idle/walk/escape/victory + head-scale-normalized
     original hand-drawn SV frames for swing/jump_slash/guard/hit/sleep + parabola jump!)
  3. Original un-normalized SV sprite sheet (dragon_knight_battle.png)

Outputs:
  - <ART>/dk_hybrid_compare.png (static 3-row x 8-col comparison sheet)
  - <ART>/dk_hybrid_compare.html (zero-CDN pure ES5 interactive side-by-side player)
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
from PIL import Image, ImageDraw

REPO = Path("/home/antigravity/Asteria")
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from asteria.graphics.skeleton_data import load_skeleton, skeleton_to_data  # noqa: E402
from scripts.build_dk_cutout_rig import render_pose_pil  # noqa: E402

ART = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ea8fe3fb-ac65-45ce-9447-a3a5ff3f0722")
RIG_DIR = REPO / "asset_library/characters/Asteria_Priconne_Dragon_Knight_Rig"
SV_DIR = REPO / "asset_library/sv_actors/Asteria_Priconne_Dragon_Knight"

CW, CH = 192, 192
STAGE = 220
ORIGIN_X, ORIGIN_Y = 110, 196


def sv_cell(sheet: Image.Image, fi: int) -> Image.Image:
    r, c = fi // 9, fi % 9
    return sheet.crop((c * CW, r * CH, (c + 1) * CW, (r + 1) * CH)).copy()


def _grad_mag(img: Image.Image) -> np.ndarray:
    """Compute alpha-masked luminance gradient magnitude (invariant to pink hit flash & brightness shifts)."""
    arr = np.array(img).astype(np.float32)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    a = (arr[:, :, 3] > 60).astype(np.float32)
    lum *= a
    gx = np.zeros_like(lum)
    gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1, :] = lum[2:, :] - lum[:-2, :]
    g = np.hypot(gx, gy) * a
    # Zero mean / unit energy normalization per window handled at match time
    return g


def _match_head_scale(im: Image.Image, tpl_grad: np.ndarray, tpl_h: int, tpl_w: int) -> tuple[float, float, float]:
    """Find best (scale, head_cx, head_top_y) of rig head inside an original 192x192 SV frame.

    Searches scales in [0.76, 1.24] over upper 68% of the frame using fast FFT-free strided NCC
    on the golden-crown + eyes + hair edge template (immune to VFX & hit-flash color tint!).
    """
    # Use upper region of the frame (crop out legs)
    src = im.crop((0, 0, CW, int(CH * 0.78)))
    # Precompute source gradient once per scale by scaling template (faster!)
    src_g = _grad_mag(src)
    # Downsample by 2x for super fast robust correlation
    s_small = np.array(Image.fromarray(src_g.astype(np.float32)).resize((src_g.shape[1] // 2, src_g.shape[0] // 2), Image.BILINEAR))
    best_score = -1.0
    best = (1.0, CW * 0.5, 16.0)
    # Note: template represents the target rig head (height tpl_h).
    # If original SV head is smaller by factor `k`, template scaled by `k` matches it best,
    # so we must multiply original SV frame by `1/k` to match rig head size!
    for sv_to_rig in np.linspace(0.84, 1.22, 20):
        k = 1.0 / sv_to_rig
        tw = max(12, int(round((tpl_w * k) / 2)))
        th = max(12, int(round((tpl_h * k) / 2)))
        if th >= s_small.shape[0] or tw >= s_small.shape[1]:
            continue
        t_sm = np.array(Image.fromarray(tpl_grad.astype(np.float32)).resize((tw, th), Image.BILINEAR))
        t_norm = float(np.linalg.norm(t_sm)) + 1e-6
        t_flat = t_sm / t_norm
        # Stride 2px in half-res (=4px full res) then fine check isn't even needed for scale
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
                    best = (float(sv_to_rig), (x + tw * 0.5) * 2.0, y * 2.0)
    return best


def normalize_sv_frame(
    im: Image.Image,
    head_tpl: Image.Image,
    anchor_feet: bool = True,
    y_offset: float = 0.0,
    foot_baseline: float = ORIGIN_Y,
    forced_scale: float | None = None,
) -> tuple[Image.Image, dict]:
    """Scale an original SV frame so its head crown+hair matches rig head_neutral EXACTLY!"""
    # Crop just the crown + eyes + bangs box (most consistent rigid region across ALL poses!)
    tw, th = head_tpl.size
    tpl_grad = _grad_mag(head_tpl)
    sv_to_rig, hcx, htop = _match_head_scale(im, tpl_grad, th, tw)
    sc = forced_scale if forced_scale is not None else sv_to_rig
    # Keep scales tightly believable (prevents any outlier frame from distorting!)
    sc = max(0.86, min(1.18, sc))

    arr = np.array(im)
    a = arr[:, :, 3] > 35
    ys, _xs = np.where(a)

    nw = max(1, int(round(im.width * sc)))
    nh = max(1, int(round(im.height * sc)))
    scaled = im.resize((nw, nh), Image.LANCZOS)

    dx = int(round((ORIGIN_X - 2) - hcx * sc))
    if anchor_feet and len(ys) > 0:
        y_bot = float(ys.max())
        dy = int(round((foot_baseline + y_offset) - y_bot * sc))
    else:
        dy = int(round((ORIGIN_Y - 166 + y_offset) - htop * sc))

    out = Image.new("RGBA", (STAGE, STAGE), (0, 0, 0, 0))
    out.alpha_composite(scaled, (dx, dy))
    return out, {"match_scale": round(sv_to_rig, 3), "scale": round(sc, 3), "head_cx": round(hcx, 1), "head_top": round(htop, 1)}


def build_hybrid_atlas(sv_sheet: Image.Image, head_tpl: Image.Image) -> tuple[dict, Image.Image, dict]:
    """Pack normalized Hybrid SV frames + raw SV frames into one compact atlas."""
    hyb_specs = {
        "swing_12": (12, True, 0.0, None),
        "swing_13": (13, True, 0.0, None),
        "swing_14": (14, True, 0.0, None),
        "js_3": (3, True, 0.0, None),
        "js_4": (4, False, -16.0, None),  # airborne peak — exact rig head size!
        "js_5": (5, True, 0.0, None),
        "guard_27": (27, True, 0.0, None),
        "guard_28": (28, True, 0.0, None),
        "guard_29": (29, True, 0.0, None),
        "hit_36": (36, True, 0.0, None),
        "hit_37": (37, True, 0.0, None),
        "hit_38": (38, True, 0.0, None),
        "sleep_39": (39, True, 0.0, None),
        "sleep_40": (40, True, 0.0, None),
        "sleep_41": (41, True, 0.0, None),
    }
    raw_indices = sorted({
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14,
        15, 16, 17, 27, 28, 29, 36, 37, 38, 39, 40, 41,
    })

    tiles: list[tuple[str, Image.Image]] = []
    stats = {}
    for key, (fi, anchor, yoff, fsc) in hyb_specs.items():
        norm_im, info = normalize_sv_frame(sv_cell(sv_sheet, fi), head_tpl, anchor_feet=anchor, y_offset=yoff, forced_scale=fsc)
        tiles.append((f"hyb_{key}", norm_im))
        stats[key] = info
        print(f"  Hybrid {key:10s} (fi={fi:2d}): match={info['match_scale']:.3f} -> scale={info['scale']:.3f} hcx={info['head_cx']:.1f} htop={info['head_top']:.1f}")

    # Raw SV cells (un-normalized, straight from dragon_knight_battle.png)
    for fi in raw_indices:
        cell = sv_cell(sv_sheet, fi)
        st = Image.new("RGBA", (STAGE, STAGE), (0, 0, 0, 0))
        st.alpha_composite(cell, ((STAGE - CW) // 2, ORIGIN_Y - 178))
        tiles.append((f"raw_{fi}", st))

    cols = 8
    rows = math.ceil(len(tiles) / cols)
    atlas = Image.new("RGBA", (cols * STAGE, rows * STAGE), (0, 0, 0, 0))
    rects = {}
    for i, (name, im) in enumerate(tiles):
        r, c = i // cols, i % cols
        atlas.alpha_composite(im, (c * STAGE, r * STAGE))
        rects[name] = [c * STAGE, r * STAGE, STAGE, STAGE]
    return rects, atlas, stats


def main() -> None:
    rig_atlas = Image.open(RIG_DIR / "dragon_knight_parts.png").convert("RGBA")
    rig_frames = json.loads((RIG_DIR / "dragon_knight_parts_sheet.json").read_text(encoding="utf-8"))["frames"]
    skel = load_skeleton(RIG_DIR / "dragon_knight_skeleton.json")
    sv_sheet = Image.open(SV_DIR / "dragon_knight_battle.png").convert("RGBA")

    # Extract rig's exact head_neutral sprite as the single source of truth template!
    hf = rig_frames[0]
    head_tpl = rig_atlas.crop((hf["x"], hf["y"], hf["x"] + hf["width"], hf["y"] + hf["height"])).copy()
    print(f"Using rig head_neutral template: {head_tpl.size}")

    rects, sv_atlas, stats = build_hybrid_atlas(sv_sheet, head_tpl)

    # Save crisp static 3-row x 8-column visual comparison sheet!
    cols_spec = [
        ("walk", 0.0, "hyb_rig", 0),
        ("escape", 0.0, "hyb_rig", 6),
        ("swing", 0.36, "hyb_swing_13", 13),
        ("jump_slash", 0.54, "hyb_js_4", 4),
        ("guard", 0.45, "hyb_guard_28", 28),
        ("hit", 0.14, "hyb_hit_37", 37),
        ("victory", 0.28, "hyb_rig", 16),
        ("sleep", 0.45, "hyb_sleep_40", 40),
    ]
    sheet_im = Image.new("RGBA", (8 * STAGE, 3 * STAGE), (22, 28, 40, 255))
    d = ImageDraw.Draw(sheet_im)
    for ci, (cn, rt, hkey, rfi) in enumerate(cols_spec):
        # Row 0: Pure 2-Bone IK Rig v5
        rig_im = render_pose_pil(skel, rig_atlas, rig_frames, cn, rt, STAGE, (ORIGIN_X, ORIGIN_Y))
        sheet_im.alpha_composite(rig_im, (ci * STAGE, 0))
        # Row 1: Hybrid Swap (Rig for walk/escape/victory, Normalized original SV for action!)
        if hkey == "hyb_rig":
            sheet_im.alpha_composite(rig_im, (ci * STAGE, STAGE))
        else:
            rx, ry, rw, rh = rects[hkey]
            sheet_im.alpha_composite(sv_atlas.crop((rx, ry, rx + rw, ry + rh)), (ci * STAGE, STAGE))
        # Row 2: Original SV (raw un-normalized)
        rx, ry, rw, rh = rects[f"raw_{rfi}"]
        sheet_im.alpha_composite(sv_atlas.crop((rx, ry, rx + rw, ry + rh)), (ci * STAGE, 2 * STAGE))

        for row in range(3):
            y0 = row * STAGE
            d.line([(ci * STAGE, y0 + ORIGIN_Y), ((ci + 1) * STAGE, y0 + ORIGIN_Y)], fill=(80, 240, 170, 115))
            d.line([(ci * STAGE, y0 + ORIGIN_Y - 166), ((ci + 1) * STAGE, y0 + ORIGIN_Y - 166)], fill=(255, 190, 80, 80))

    row_labels = ["Pure Rig v5", "Hybrid Swap", "Original SV"]
    for row, lb in enumerate(row_labels):
        d.rectangle([4, row * STAGE + 4, 108, row * STAGE + 24], fill=(10, 14, 22, 210))
        d.text((10, row * STAGE + 8), lb, fill=(130, 235, 190, 255))
    for ci, (cn, _rt, _hk, _rf) in enumerate(cols_spec):
        d.text((ci * STAGE + 116, 8), cn, fill=(220, 230, 245, 255))
    sheet_im.save(ART / "dk_hybrid_compare.png", "PNG")
    print("Saved dk_hybrid_compare.png")

    # Encode both atlases as WebP/PNG? Use PNG lossless (small & crisp) for rig, WebP/JPEG-alpha?
    # Keep PNG for rig atlas (~200KB) and compact PNG/WebP for SV atlas (test size!).
    rbuf = io.BytesIO()
    rig_atlas.save(rbuf, format="PNG", optimize=True)
    rig_b64 = "data:image/png;base64," + base64.b64encode(rbuf.getvalue()).decode()

    sbuf = io.BytesIO()
    sv_atlas.save(sbuf, format="WEBP", quality=86, method=4)
    sv_b64 = "data:image/webp;base64," + base64.b64encode(sbuf.getvalue()).decode()

    skel_json = json.dumps(skeleton_to_data(skel), ensure_ascii=False)
    frames_json = json.dumps(rig_frames, ensure_ascii=False)
    rects_json = json.dumps(rects, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>三方對比：純雙骨骨架 v5 vs 公連標準 Hybrid vs 原版 SV</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 8px 0; background: transparent; color: var(--foreground, #e8edf5); font: 12px/1.4 system-ui, -apple-system, sans-serif; }}
  .bar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; padding-bottom: 8px; border-bottom: 1px solid var(--card-border, #334155); margin-bottom: 8px; }}
  .title {{ font-weight: 600; font-size: 13px; }}
  .btns {{ display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 8px; }}
  button {{ background: var(--card, #1e293b); color: var(--foreground, #e8edf5); border: 1px solid var(--border, #475569); border-radius: 6px; padding: 4px 8px; font-size: 12px; cursor: pointer; }}
  button.active {{ background: var(--primary, #3b82f6); color: #fff; border-color: var(--primary, #3b82f6); font-weight: 600; }}
  .grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }}
  .card {{ border: 1px solid var(--card-border, #334155); border-radius: 8px; background: #182030; padding: 6px; text-align: center; }}
  .card.hl {{ border-color: #34d399; box-shadow: 0 0 0 1px rgba(52,211,153,0.35); }}
  .lbl {{ font-weight: 600; font-size: 11px; margin-bottom: 2px; color: #e2e8f0; }}
  .sub {{ font-size: 10px; color: #94a3b8; margin-bottom: 4px; }}
  canvas {{ width: 100%; max-width: 196px; height: auto; aspect-ratio: 1 / 1; display: block; margin: 0 auto; border-radius: 4px; background: #161e2c; }}
  .controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 8px; font-size: 11px; color: var(--muted-foreground, #94a3b8); }}
  label {{ display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }}
  @media (max-width: 520px) {{ .grid {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
  <div class="bar">
    <span class="title">三方同步對比：純骨架 v5 vs 公連標準 Hybrid vs 原版 SV</span>
    <span id="status" style="color:#34d399;font-size:11px;">載入圖集中...</span>
  </div>
  <div class="btns" id="btns"></div>
  <div class="grid">
    <div class="card">
      <div class="lbl">① 純雙骨骨架 v5</div>
      <div class="sub">最絲滑・0.0px 誤差・張力較保守</div>
      <canvas id="cRig" width="220" height="220"></canvas>
    </div>
    <div class="card hl">
      <div class="lbl" style="color:#34d399;">② 公連標準 Hybrid（推薦）</div>
      <div class="sub" id="hybSrc">滑順骨架＋統一比例原版關鍵格</div>
      <canvas id="cHyb" width="220" height="220"></canvas>
    </div>
    <div class="card">
      <div class="lbl">③ 原版逐格 SV</div>
      <div class="sub">姿勢最帥・頭身大小會跳動</div>
      <canvas id="cRaw" width="220" height="220"></canvas>
    </div>
  </div>
  <div class="controls">
    <button id="playBtn" type="button">暫停</button>
    <span>速度</span>
    <input id="spd" type="range" min="0.2" max="2.0" step="0.1" value="1.0" style="width:100px;" />
    <span id="spdTxt" style="font-family:ui-monospace,monospace;">1.0×</span>
    <label><input id="guides" type="checkbox" checked /> 頭頂／腳底基準線</label>
  </div>
<script>
(function() {{
  var SKEL = {skel_json};
  var RFRAMES = {frames_json};
  var RECTS = {rects_json};
  var RIG_SRC = {json.dumps(rig_b64)};
  var SV_SRC = {json.dumps(sv_b64)};

  var ACTIONS = [
    {{ id: "swing",      label: "雙手斬擊", mode: "sv",  hyb: ["hyb_swing_12","hyb_swing_13","hyb_swing_14"], raw: [12,13,14], durs: [0.22,0.16,0.22], note: "套用原版帥氣揮斬（已統一頭高＋基準線）" }},
    {{ id: "jump_slash", label: "四段跳斬", mode: "sv",  hyb: ["hyb_js_3","hyb_js_3","hyb_js_4","hyb_js_5"], raw: [3,3,4,5], durs: [0.20,0.22,0.24,0.26], jsY: [0,-26,-24,0], note: "套用原版帥氣跳斬（頭不縮小＋拋物線跳起再砍）" }},
    {{ id: "guard",      label: "雙手防禦", mode: "sv",  hyb: ["hyb_guard_27","hyb_guard_28","hyb_guard_29","hyb_guard_28"], raw: [27,28,29,28], durs: [0.20,0.20,0.20,0.20], note: "套用原版防禦＋金色光盾（已統一頭高）" }},
    {{ id: "hit",        label: "受擊閃白", mode: "sv",  hyb: ["hyb_hit_36","hyb_hit_37","hyb_hit_38"], raw: [36,37,38], durs: [0.14,0.18,0.18], note: "套用原版受擊姿勢（已統一頭高）" }},
    {{ id: "sleep",      label: "坐睡+Zzz", mode: "sv",  hyb: ["hyb_sleep_39","hyb_sleep_40","hyb_sleep_41","hyb_sleep_40"], raw: [39,40,41,40], durs: [0.30,0.30,0.30,0.30], note: "套用原版坐睡姿勢（已對齊地面）" }},
    {{ id: "idle",       label: "待機",     mode: "rig", hyb: [], raw: [9,10,11,10], durs: [0.24,0.24,0.24,0.24], note: "沿用雙骨 IK 骨架（滑順呼吸）" }},
    {{ id: "walk",       label: "走路",     mode: "rig", hyb: [], raw: [0,1,2,1], durs: [0.16,0.16,0.16,0.16], note: "沿用雙骨 IK 骨架（對側步態・零同手同腳）" }},
    {{ id: "escape",     label: "撤退",     mode: "rig", hyb: [], raw: [6,7,8,7], durs: [0.12,0.12,0.12,0.12], note: "沿用雙骨 IK 骨架（劍不脫手・頭不縮小）" }},
    {{ id: "victory",    label: "勝利",     mode: "rig", hyb: [], raw: [15,16,17,16], durs: [0.18,0.18,0.18,0.18], note: "沿用雙骨 IK 骨架（歡呼跳躍）" }}
  ];

  var clipMap = {{}};
  for (var ci = 0; ci < SKEL.clips.length; ci++) clipMap[SKEL.clips[ci].name] = SKEL.clips[ci];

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
        world[b.bone_id] = {{ x: p.x + px * c - py * s, y: p.y + px * s + py * c, r: p.r + lr, sx: p.sx * lsx, sy: p.sy * lsy }};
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
  function seqIndex(durs, t) {{
    var total = 0;
    for (var i = 0; i < durs.length; i++) total += durs[i];
    var u = t % total, acc = 0;
    for (var j = 0; j < durs.length; j++) {{
      acc += durs[j];
      if (u <= acc) return j;
    }}
    return durs.length - 1;
  }}

  var cRig = document.getElementById("cRig").getContext("2d");
  var cHyb = document.getElementById("cHyb").getContext("2d");
  var cRaw = document.getElementById("cRaw").getContext("2d");
  var statusEl = document.getElementById("status");
  var hybSrcEl = document.getElementById("hybSrc");
  var guidesEl = document.getElementById("guides");
  var playBtn = document.getElementById("playBtn");
  var spdEl = document.getElementById("spd");
  var spdTxt = document.getElementById("spdTxt");
  var btnsEl = document.getElementById("btns");
  var active = ACTIONS[0];
  var btnNodes = [];

  for (var ai = 0; ai < ACTIONS.length; ai++) {{
    (function(act) {{
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = act.label;
      b.dataset.id = act.id;
      b.onclick = function() {{ active = act; animT = 0; syncBtns(); drawAll(); }};
      btnsEl.appendChild(b);
      btnNodes.push(b);
    }})(ACTIONS[ai]);
  }}
  function syncBtns() {{
    for (var i = 0; i < btnNodes.length; i++) {{
      btnNodes[i].className = btnNodes[i].dataset.id === active.id ? "active" : "";
    }}
    hybSrcEl.textContent = active.note;
  }}
  syncBtns();

  var ready = 0;
  var rigImg = new Image();
  var svImg = new Image();
  function onLoad() {{
    ready++;
    if (ready === 2) {{ statusEl.textContent = "已同步載入 3 組渲染"; drawAll(); }}
  }}
  rigImg.onload = onLoad; svImg.onload = onLoad;
  rigImg.src = RIG_SRC; svImg.src = SV_SRC;

  var playing = true, animT = 0, lastTs = Date.now();
  playBtn.onclick = function() {{ playing = !playing; playBtn.textContent = playing ? "暫停" : "播放"; }};

  function drawGuides(ctx) {{
    if (!guidesEl.checked) return;
    ctx.strokeStyle = "rgba(80,240,170,0.55)";
    ctx.beginPath(); ctx.moveTo(0, 196); ctx.lineTo(220, 196); ctx.stroke();
    ctx.strokeStyle = "rgba(255,190,80,0.45)";
    ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(0, 30); ctx.lineTo(220, 30); ctx.stroke();
    ctx.setLineDash([]);
  }}

  function renderRig(ctx, clipName, t) {{
    var cl = clipMap[clipName];
    var lt = cl.loop ? (t % cl.duration) : Math.min(cl.duration, t);
    var pose = samplePose(cl, lt);
    var sorted = SKEL.slots.slice().sort(function(a, b) {{ return a.z - b.z; }});
    var flash = (clipName === "hit" && lt >= 0.10 && lt <= 0.24);
    var target = ctx;
    if (flash) {{
      if (!window.__hcFlash) {{ window.__hcFlash = document.createElement("canvas"); window.__hcFlash.width = 220; window.__hcFlash.height = 220; }}
      target = window.__hcFlash.getContext("2d");
      target.globalCompositeOperation = "source-over";
      target.clearRect(0, 0, 220, 220);
    }}
    for (var i = 0; i < sorted.length; i++) {{
      var sl = sorted[i];
      if (!sl.visible) continue;
      var fi = frameFor(cl, sl.slot_id, lt, sl.frame);
      var fr = RFRAMES[fi];
      var w = pose[sl.bone_id];
      target.save();
      target.translate(110 + w.x, 196 + w.y);
      target.rotate((w.r + sl.rotation) * Math.PI / 180);
      target.scale(w.sx, w.sy);
      target.drawImage(rigImg, fr.x, fr.y, fr.width, fr.height, -fr.pivot_x, -fr.pivot_y, fr.width, fr.height);
      target.restore();
    }}
    if (flash) {{
      target.globalCompositeOperation = "source-atop";
      target.fillStyle = "rgba(255,215,215,0.60)";
      target.fillRect(0, 0, 220, 220);
      target.globalCompositeOperation = "source-over";
      ctx.save(); ctx.globalAlpha = 0.88; ctx.drawImage(window.__hcFlash, 0, 0); ctx.restore();
    }}
  }}

  function renderRect(ctx, key, yOff) {{
    var r = RECTS[key];
    if (!r) return;
    ctx.drawImage(svImg, r[0], r[1], r[2], r[3], 0, yOff || 0, 220, 220);
  }}

  function drawAll() {{
    spdTxt.textContent = parseFloat(spdEl.value).toFixed(1) + "×";
    cRig.clearRect(0, 0, 220, 220);
    cHyb.clearRect(0, 0, 220, 220);
    cRaw.clearRect(0, 0, 220, 220);
    drawGuides(cRig); drawGuides(cHyb); drawGuides(cRaw);
    if (ready < 2) return;

    renderRig(cRig, active.id, animT);

    var idx = seqIndex(active.durs, animT);
    if (active.mode === "rig") {{
      renderRig(cHyb, active.id, animT);
    }} else {{
      var dy = active.jsY ? active.jsY[idx] : 0;
      renderRect(cHyb, active.hyb[idx], dy);
    }}
    renderRect(cRaw, "raw_" + active.raw[idx], 0);
  }}

  setInterval(function() {{
    var now = Date.now(), dt = Math.min(0.05, (now - lastTs) / 1000); lastTs = now;
    if (playing) animT += dt * parseFloat(spdEl.value);
    drawAll();
  }}, 33);
}})();
</script>
</body>
</html>"""
    out_html = ART / "dk_hybrid_compare.html"
    out_html.write_text(html, encoding="utf-8")
    print(f"Wrote dk_hybrid_compare.html: {len(html)/1024:.1f} KB")


if __name__ == "__main__":
    main()
