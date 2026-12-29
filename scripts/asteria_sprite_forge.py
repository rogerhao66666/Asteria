#!/usr/bin/env python3
"""Asteria Sprite Forge CLI — pixel/HD-2D asset converter, normal map builder & validator.

Examples:
    # Convert a raw chroma-keyed high-res master into a crisp Hi-bit sprite cell
    python3 scripts/asteria_sprite_forge.py convert-master hero_raw.png hero_48.png \\
        --cell 48x48 --body-height 40 --colors 20 --outline auto

    # Quantize & export a 4x4 field character sheet into dual Asteria JSON + Normal Map
    python3 scripts/asteria_sprite_forge.py convert-sheet hero_field.png \\
        --out-dir asset_library/vertical_slices/hd2d_rpg/01_hero_field \\
        --asset-id hero_field --kind character --frame-size 48x48 --colors 24 --normal

    # Generate an OpenGL Y-up normal map for any existing Asteria sprite sheet
    python3 scripts/asteria_sprite_forge.py gen-normal sheet.png sheet_normal.png \\
        --frame-size 48x48

    # Validate all dual-format Asteria assets & pixel hygiene under a directory
    python3 scripts/asteria_sprite_forge.py validate asset_library/vertical_slices/hd2d_rpg
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sprite_forge.asteria_export import (
    build_battle_combatant_dual_export,
    build_character_dual_export,
    build_prop_dual_export,
    build_vfx_dual_export,
    pack_shelf_atlas,
    write_qa_envelope,
)
from sprite_forge.normals import generate_sprite_normal_map
from sprite_forge.oklab import hex_to_rgb, rgb_to_hex
from sprite_forge.pixel_ops import (
    apply_alpha_hygiene,
    chroma_key_clean,
    fit_master_to_cell,
    quantize_sheet_frames,
    run_pixel_qa,
)

from asteria.assets.kinds.sprite_sheets import standard_asset_codecs
from asteria.graphics.autotile import build_autotile_set
from asteria.reference_data import load_animation_set, load_sprite_sheet, load_tileset


def _parse_wh(spec: str) -> tuple[int, int]:
    parts = spec.lower().split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"Expected WxH, got {spec!r}")
    return int(parts[0]), int(parts[1])


def _default_field_clips(cols: int, rows: int) -> dict[str, dict]:
    dirs = ("down", "left", "right", "up")
    clips: dict[str, dict] = {}
    for r, d in enumerate(dirs[:rows]):
        base = r * cols
        if cols == 3:
            clips[f"idle_{d}"] = {"frames": [base + 1], "frame_duration": 0.45, "loop": True}
            clips[f"walk_{d}"] = {
                "frames": [base, base + 1, base + 2, base + 1],
                "frame_duration": 0.14,
                "loop": True,
                "events": {"0": ["footstep"], "2": ["footstep"]},
            }
        else:
            walk_seq = [base + c for c in range(cols)]
            clips[f"idle_{d}"] = {"frames": [base], "frame_duration": 0.45, "loop": True}
            clips[f"walk_{d}"] = {
                "frames": walk_seq,
                "frame_duration": 0.14,
                "loop": True,
                "events": {"1": ["footstep"], "3": ["footstep"]} if cols >= 4 else {},
            }
    return clips


def cmd_convert_master(args: argparse.Namespace) -> int:
    src = Image.open(args.input).convert("RGBA")
    matte_info = {}
    if not args.no_key:
        key_rgb = hex_to_rgb(args.key_color) if args.key_color else None
        src, matte_info = chroma_key_clean(src, key_rgb=key_rgb)
    cw, ch = _parse_wh(args.cell)
    outline_rgb = hex_to_rgb(args.outline_color) if args.outline_color else None
    out, palette, used_outline = fit_master_to_cell(
        src,
        cw,
        ch,
        args.body_height,
        bottom_margin=args.bottom_margin,
        palette_size=args.colors,
        outline_mode=args.outline,
        outline_rgb=outline_rgb,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path)
    qa = run_pixel_qa(out, cw, ch, max_colors=args.colors + 4)
    print(
        json.dumps(
            {
                "status": qa["status"],
                "output": str(out_path),
                "matte": matte_info,
                "palette_hex": [rgb_to_hex(c) for c in palette],
                "outline_hex": rgb_to_hex(used_outline) if used_outline else None,
                "qa": qa,
            }
        )
    )
    return 0 if qa["status"] != "fail" else 4


def cmd_convert_sheet(args: argparse.Namespace) -> int:
    src = Image.open(args.input).convert("RGBA")
    if args.chroma_key:
        key_rgb = hex_to_rgb(args.key_color) if args.key_color else None
        src, _ = chroma_key_clean(src, key_rgb=key_rgb)

    fw, fh = _parse_wh(args.frame_size)
    binary = args.kind != "vfx"
    if args.quantize:
        src, _ = quantize_sheet_frames(src, fw, fh, palette_size=args.colors, binary_alpha=binary)
    else:
        src = apply_alpha_hygiene(src, binary_alpha=binary, drop_specks=binary)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    albedo_path = out_dir / f"{args.asset_id}.png"
    src.save(albedo_path)

    rel_albedo = f"{out_dir.name}/{albedo_path.name}"
    normal_path: Path | None = None
    rel_normal: str | None = None
    if args.normal and args.kind != "vfx":
        nrm = generate_sprite_normal_map(src, fw, fh)
        normal_path = out_dir / f"{args.asset_id}_normal.png"
        nrm.save(normal_path)
        rel_normal = f"{out_dir.name}/{normal_path.name}"

    qa = run_pixel_qa(src, fw, fh, expect_binary_alpha=binary, max_colors=max(32, args.colors + 8))
    pivot = (
        tuple(float(v) for v in args.pivot.split(","))
        if args.pivot
        else tuple(qa["recommended_pivot"])
    )
    cols = src.width // fw
    rows = src.height // fh

    if args.clips_json:
        clips = json.loads(Path(args.clips_json).read_text(encoding="utf-8"))
    elif args.kind == "character":
        clips = _default_field_clips(cols, rows)
    else:
        clips = {
            "idle": {
                "frames": list(range(cols * rows)),
                "frame_duration": 0.14,
                "loop": True,
            }
        }

    if args.kind == "character":
        exported = build_character_dual_export(
            out_dir, args.asset_id, rel_albedo, rel_normal, src.size, (fw, fh), pivot, clips
        )
    elif args.kind == "battle":
        exported = build_battle_combatant_dual_export(
            out_dir,
            args.asset_id,
            rel_albedo,
            rel_normal,
            src.size,
            (fw, fh),
            pivot,
            qa["median_body_height_px"],
            args.facing,
            clips,
        )
    elif args.kind == "prop":
        exported = build_prop_dual_export(
            out_dir,
            args.asset_id,
            rel_albedo,
            rel_normal,
            src.size,
            (fw, fh),
            pivot,
            clips,
            collision_rect=(fw * 0.2, fh * 0.65, fw * 0.6, fh * 0.3),
        )
    else:
        exported = build_vfx_dual_export(
            out_dir, args.asset_id, rel_albedo, src.size, (fw, fh), cols * rows
        )

    out_files = [albedo_path] + ([normal_path] if normal_path else [])
    for v in exported.values():
        if v and Path(v).exists():
            out_files.append(Path(v))
    qa_path = write_qa_envelope(
        out_dir / f"{args.asset_id}.qa.json",
        asset_id=args.asset_id,
        qa_metrics=qa,
        output_files=out_files,
    )
    print(json.dumps({"status": qa["status"], "exported": exported, "qa_json": str(qa_path)}))
    return 0 if qa["status"] != "fail" else 4


def cmd_gen_normal(args: argparse.Namespace) -> int:
    albedo = Image.open(args.input).convert("RGBA")
    fw, fh = _parse_wh(args.frame_size) if args.frame_size else albedo.size
    nrm = generate_sprite_normal_map(
        albedo,
        fw,
        fh,
        cushion_strength=args.cushion,
        luma_strength=args.luma,
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    nrm.save(out)
    print(json.dumps({"status": "pass", "output": str(out), "size": list(nrm.size)}))
    return 0


def cmd_pack_atlas(args: argparse.Namespace) -> int:
    in_dir = Path(args.input_dir)
    imgs = {p.stem: Image.open(p).convert("RGBA") for p in sorted(in_dir.glob("*.png"))}
    if not imgs:
        print(json.dumps({"status": "fail", "error": "no png files found"}))
        return 1
    out_png = Path(args.out_png)
    out_json = Path(args.out_json)
    res = pack_shelf_atlas(imgs, out_png, out_json, padding=args.padding, max_width=args.max_width)
    print(json.dumps({"status": "pass", "count": len(imgs), "atlas": res["image"]}))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.target_dir)
    codecs = standard_asset_codecs()
    results: list[dict] = []
    failures = 0

    for p in sorted(root.rglob("*.asset.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            obj = codecs.decode_document(doc)
            results.append({"file": str(p), "type": type(obj).__name__, "status": "pass"})
        except Exception as exc:
            failures += 1
            results.append({"file": str(p), "status": "fail", "error": str(exc)})

    for p in sorted(root.rglob("*_sheet.json")):
        try:
            sheet = load_sprite_sheet(p)
            sheet.validate()
            results.append(
                {"file": str(p), "type": f"SpriteSheet({len(sheet.frames)})", "status": "pass"}
            )
        except Exception as exc:
            failures += 1
            results.append({"file": str(p), "status": "fail", "error": str(exc)})

    for p in sorted(root.rglob("*_clips.json")):
        try:
            cset = load_animation_set(p)
            sheet_p = p.with_name(p.name.replace("_clips.json", "_sheet.json"))
            if sheet_p.exists():
                sheet = load_sprite_sheet(sheet_p)
                for clip in cset.clips.values():
                    clip.validate(sheet)
            results.append(
                {"file": str(p), "type": f"AnimationClipSet({len(cset.clips)})", "status": "pass"}
            )
        except Exception as exc:
            failures += 1
            results.append({"file": str(p), "status": "fail", "error": str(exc)})

    for p in sorted(root.rglob("*_tileset.json")):
        try:
            ts = load_tileset(p)
            terrains = sorted({td.terrain for td in ts.tiles.values() if td.terrain})
            auto_counts = {}
            for tr in terrains:
                has_masks = any(
                    t.startswith("mask:")
                    for td in ts.tiles.values()
                    if td.terrain == tr
                    for t in td.tags
                )
                if has_masks:
                    aset = build_autotile_set(ts, tr, mode="edge4")
                    auto_counts[tr] = len(aset.masks)
            results.append(
                {
                    "file": str(p),
                    "type": f"Tileset({len(ts.tiles)}, autotiles={auto_counts})",
                    "status": "pass",
                }
            )
        except Exception as exc:
            failures += 1
            results.append({"file": str(p), "status": "fail", "error": str(exc)})

    # Verify paired normal maps match albedo pixel dimensions exactly.
    for np_file in sorted(root.rglob("*_normal.png")):
        albedo_file = np_file.with_name(np_file.name.replace("_normal.png", ".png"))
        if not albedo_file.exists():
            failures += 1
            results.append({"file": str(np_file), "status": "fail", "error": "missing albedo"})
            continue
        with Image.open(albedo_file) as a_im, Image.open(np_file) as n_im:
            ok = a_im.size == n_im.size
            if not ok:
                failures += 1
            results.append(
                {
                    "file": str(np_file),
                    "type": f"NormalMap({n_im.size[0]}x{n_im.size[1]})",
                    "status": "pass" if ok else "fail",
                }
            )

    summary = {
        "status": "pass" if failures == 0 else "fail",
        "checked": len(results),
        "failures": failures,
        "results": results,
    }
    print(json.dumps(summary, indent=2))
    return 0 if failures == 0 else 4


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Asteria Sprite Forge CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_m = sub.add_parser("convert-master", help="Chroma-key + Hi-bit downscale a master still")
    p_m.add_argument("input")
    p_m.add_argument("output")
    p_m.add_argument("--cell", default="48x48")
    p_m.add_argument("--body-height", type=int, default=40)
    p_m.add_argument("--bottom-margin", type=int, default=2)
    p_m.add_argument("--colors", type=int, default=20)
    p_m.add_argument("--outline", choices=("auto", "selective", "fixed", "none"), default="auto")
    p_m.add_argument("--outline-color", default=None)
    p_m.add_argument("--key-color", default=None)
    p_m.add_argument("--no-key", action="store_true")
    p_m.set_defaults(func=cmd_convert_master)

    p_s = sub.add_parser(
        "convert-sheet",
        help="Process & export a sprite sheet to dual Asteria JSON",
    )
    p_s.add_argument("input")
    p_s.add_argument("--out-dir", required=True)
    p_s.add_argument("--asset-id", required=True)
    p_s.add_argument("--kind", choices=("character", "battle", "prop", "vfx"), required=True)
    p_s.add_argument("--frame-size", required=True)
    p_s.add_argument("--pivot", default=None, help="Normalized x,y e.g. 0.5,0.96")
    p_s.add_argument("--facing", default="left")
    p_s.add_argument("--colors", type=int, default=24)
    p_s.add_argument("--quantize", action="store_true")
    p_s.add_argument("--chroma-key", action="store_true")
    p_s.add_argument("--key-color", default=None)
    p_s.add_argument("--normal", action="store_true")
    p_s.add_argument("--clips-json", default=None)
    p_s.set_defaults(func=cmd_convert_sheet)

    p_n = sub.add_parser("gen-normal", help="Generate OpenGL Y-up normal map for a sprite sheet")
    p_n.add_argument("input")
    p_n.add_argument("output")
    p_n.add_argument("--frame-size", default=None)
    p_n.add_argument("--cushion", type=float, default=0.65)
    p_n.add_argument("--luma", type=float, default=0.55)
    p_n.set_defaults(func=cmd_gen_normal)

    p_a = sub.add_parser("pack-atlas", help="Pack PNGs into Asteria shelf atlas + JSON")
    p_a.add_argument("input_dir")
    p_a.add_argument("--out-png", required=True)
    p_a.add_argument("--out-json", required=True)
    p_a.add_argument("--padding", type=int, default=1)
    p_a.add_argument("--max-width", type=int, default=1024)
    p_a.set_defaults(func=cmd_pack_atlas)

    p_v = sub.add_parser("validate", help="Validate Asteria assets, loaders, and normal map pairs")
    p_v.add_argument("target_dir")
    p_v.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
