"""Dual-format Asteria JSON exporter & agent-sprite-forge QA envelope writer.

Exports BOTH:
1. Canonical Asset Packages (*.asset.json) encoded via Asteria's standard_asset_codecs()
   plus project.asteria.json drop-in CanonicalAsset entries (with material.normal_asset_id,
   LightSource2D / ShadowCaster2D presets, and battle combatant / VFX metadata).
2. Field Legacy JSONs (*_sheet.json, *_clips.json, *_tileset.json) directly loadable by
   asteria.reference_data (TileSceneView, SpriteSheet, AnimationClipSet, Tileset, AutotileSet).
3. Packed Atlas JSON ({image, regions}) matching asteria.assets.autofix.repack_atlas.
4. Machine-readable QA Envelope (*.qa.json) with SHA-256 hashes & validation results.
"""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from asteria.assets.canonical import AssetSource, CanonicalAsset
from asteria.assets.kinds.monster import MonsterAnimation, MonsterAsset
from asteria.assets.kinds.prop import (
    CollisionShape,
    InteractionPoint,
    PropVisual,
    prop_asset,
)
from asteria.assets.kinds.sprite_sheets import (
    CharacterAsset,
    NpcAsset,
    SpriteClipData,
    SpriteData,
    standard_asset_codecs,
)
from asteria.assets.kinds.tileset import (
    TileCollision,
    tileset_asset,
)
from asteria.assets.kinds.tileset import TileDef as CanonicalTileDef
from asteria.assets.kinds.vfx import VFXAnchor, VFXAsset, VFXVariant
from asteria.presentation.visuals.fidelity import FrameTiming, HighFidelityClip

CODECS = standard_asset_codecs()
NAMESPACE = uuid.UUID("c21e0a6e-59a4-4f2d-a4b8-7a2a47a5e801")


def stable_uuid(key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, key))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _grid_frames(
    img_w: int,
    img_h: int,
    frame_w: int,
    frame_h: int,
    pivot: tuple[float, float],
) -> list[dict[str, Any]]:
    cols = img_w // frame_w
    rows = img_h // frame_h
    frames: list[dict[str, Any]] = []
    for r in range(rows):
        for c in range(cols):
            frames.append(
                {
                    "x": c * frame_w,
                    "y": r * frame_h,
                    "width": frame_w,
                    "height": frame_h,
                    "pivot_x": pivot[0],
                    "pivot_y": pivot[1],
                }
            )
    return frames


def write_field_sheet_and_clips(
    out_dir: Path,
    stem: str,
    image_size: tuple[int, int],
    frame_size: tuple[int, int],
    pivot: tuple[float, float],
    clips: dict[str, dict[str, Any]],
    *,
    scaling: str = "pixel",
    texture_asset_id: str | None = None,
) -> tuple[Path, Path]:
    """Write Asteria Field Legacy *_sheet.json and *_clips.json."""
    tex_id = texture_asset_id or stable_uuid(f"texture:{stem}")
    sheet_data = {
        "texture_asset_id": tex_id,
        "scaling": scaling,
        "frames": _grid_frames(image_size[0], image_size[1], frame_size[0], frame_size[1], pivot),
    }
    clips_data: dict[str, Any] = {"clips": {}}
    for name, spec in clips.items():
        frames = spec["frames"]
        dur = float(spec["frame_duration"])
        events_map = spec.get("events", {})
        keyframes = []
        for idx, frame_index in enumerate(frames):
            kf: dict[str, Any] = {"frame_index": int(frame_index), "duration": dur}
            ev = events_map.get(str(idx)) or events_map.get(idx)
            if ev:
                kf["events"] = list(ev)
            keyframes.append(kf)
        clips_data["clips"][name] = {
            "keyframes": keyframes,
            "loop": bool(spec.get("loop", True)),
        }
    sheet_path = write_json(out_dir / f"{stem}_sheet.json", sheet_data)
    clips_path = write_json(out_dir / f"{stem}_clips.json", clips_data)
    return sheet_path, clips_path


def write_canonical_document(
    out_path: Path,
    asset: Any,
    *,
    tags: tuple[str, ...] = (),
    dependencies: tuple[str, ...] = (),
    metadata: dict[str, Any] | None = None,
) -> Path:
    """Encode an Asteria typed asset via standard_asset_codecs() into *.asset.json."""
    c = asset.canonical
    doc: dict[str, Any] = {
        "schema_version": 1,
        "asset_id": c.asset_id,
        "kind": c.kind,
        "source": c.source.uri,
        "tags": sorted(tags),
        "dependencies": list(dependencies),
        "payload": CODECS.encode_asset(c.kind, asset),
    }
    if metadata:
        doc["metadata"] = metadata
    return write_json(out_path, doc)


def build_character_dual_export(
    out_dir: Path,
    asset_id: str,
    rel_albedo: str,
    rel_normal: str | None,
    image_size: tuple[int, int],
    frame_size: tuple[int, int],
    pivot: tuple[float, float],
    clips: dict[str, dict[str, Any]],
    *,
    default_clip: str = "idle_down",
    tags: tuple[str, ...] = ("hd2d", "field", "character"),
    npc_spec: dict[str, Any] | None = None,
    scaling: str = "pixel",
) -> dict[str, Any]:
    """Export field character/NPC/enemy in both Canonical (.asset.json) and Legacy JSON."""
    sheet_path, clips_path = write_field_sheet_and_clips(
        out_dir, asset_id, image_size, frame_size, pivot, clips, scaling=scaling
    )
    clip_objs = []
    for cname, spec in clips.items():
        ev_pairs = tuple((int(k), tuple(v)) for k, v in (spec.get("events") or {}).items())
        clip_objs.append(
            SpriteClipData(
                cname,
                tuple(int(f) for f in spec["frames"]),
                float(spec["frame_duration"]),
                bool(spec.get("loop", True)),
                ev_pairs,
            )
        )
    meta: dict[str, Any] = {"scaling": scaling, "directions": ["down", "left", "right", "up"]}
    normal_id = f"{asset_id}.normal" if rel_normal else None
    if normal_id:
        meta["material"] = {"normal_asset_id": normal_id, "normal_space": "opengl_y_up"}

    canon = CanonicalAsset(asset_id, "character", AssetSource(rel_albedo))
    char_asset = CharacterAsset(
        canon,
        SpriteData(rel_albedo, frame_size, pivot, tuple(clip_objs)),
        default_clip,
    )
    asset_path = write_canonical_document(
        out_dir / f"{asset_id}.asset.json",
        char_asset,
        tags=tags,
        metadata=meta,
    )

    npc_path: Path | None = None
    if npc_spec:
        npc_id = npc_spec["npc_id"]
        npc_asset = NpcAsset(
            CanonicalAsset(npc_id, "npc", AssetSource(rel_albedo)),
            asset_id,
            npc_spec["display_name"],
            npc_spec["interaction_event"],
            npc_spec.get("prompt", "Talk"),
            npc_spec.get("behaviour", "idle"),
            tuple(tuple(pt) for pt in npc_spec.get("patrol_path", ())),
        )
        npc_path = write_canonical_document(
            out_dir / f"{npc_id}.asset.json",
            npc_asset,
            tags=("hd2d", "npc"),
            dependencies=(asset_id,),
        )

    # Project canonical_assets drop-in record (for FieldViewMixin normal lookup).
    project_entry = _project_sprite_sheet_entry(
        asset_id=f"field.{asset_id}",
        rel_albedo=rel_albedo,
        frame_size=frame_size,
        pivot=pivot,
        clips=clips,
        tags=list(tags),
        normal_asset_id=normal_id,
        scaling=scaling,
    )
    entry_path = write_json(out_dir / f"{asset_id}_canonical_entry.json", project_entry)
    return {
        "asset_json": str(asset_path),
        "npc_asset_json": str(npc_path) if npc_path else None,
        "sheet_json": str(sheet_path),
        "clips_json": str(clips_path),
        "canonical_entry_json": str(entry_path),
        "normal_asset_id": normal_id,
    }


def build_battle_combatant_dual_export(
    out_dir: Path,
    asset_id: str,
    rel_albedo: str,
    rel_normal: str | None,
    image_size: tuple[int, int],
    frame_size: tuple[int, int],
    pivot: tuple[float, float],
    body_height: int,
    facing: str,
    clips: dict[str, dict[str, Any]],
    *,
    role_tag: str = "hero",
    collision_bounds: tuple[float, float, float, float] = (12.0, 12.0, 72.0, 84.0),
    scaling: str = "pixel",
) -> dict[str, Any]:
    """Export side-view battle combatant as MonsterAsset (.asset.json) + Legacy + Battle entry."""
    sheet_path, clips_path = write_field_sheet_and_clips(
        out_dir, asset_id, image_size, frame_size, pivot, clips, scaling=scaling
    )
    anims = []
    for cname, spec in clips.items():
        ms = max(16, int(round(float(spec["frame_duration"]) * 1000.0)))
        hclip = HighFidelityClip(
            cname,
            frame_size,
            tuple(str(int(f)) for f in spec["frames"]),
            (FrameTiming(ms),),
            loop=bool(spec.get("loop", True)),
        )
        anims.append(MonsterAnimation(cname, hclip, (facing,)))

    anchor_px = (frame_size[0] * pivot[0], frame_size[1] * pivot[1])
    monster_obj = MonsterAsset(
        CanonicalAsset(asset_id, "monster", AssetSource(rel_albedo)),
        tuple(anims),
        "idle",
        collision_bounds,
        anchor_px,
    )
    normal_id = f"{asset_id}.normal" if rel_normal else None
    meta: dict[str, Any] = {
        "frame_size": list(frame_size),
        "pivot": list(pivot),
        "body_height": int(body_height),
        "facing": facing,
        "scaling": scaling,
    }
    if normal_id:
        meta["material"] = {"normal_asset_id": normal_id, "normal_space": "opengl_y_up"}

    asset_path = write_canonical_document(
        out_dir / f"{asset_id}.asset.json",
        monster_obj,
        tags=("hd2d", "battle", "combatant", role_tag),
        metadata=meta,
    )
    project_entry = _project_sprite_sheet_entry(
        asset_id=f"battle.combatant.{asset_id}",
        rel_albedo=rel_albedo,
        frame_size=frame_size,
        pivot=pivot,
        clips=clips,
        tags=["battle", "combatant", role_tag, "hd2d"],
        normal_asset_id=normal_id,
        extra_meta={"body_height": int(body_height), "facing": facing},
        scaling=scaling,
    )
    entry_path = write_json(out_dir / f"{asset_id}_canonical_entry.json", project_entry)
    return {
        "asset_json": str(asset_path),
        "sheet_json": str(sheet_path),
        "clips_json": str(clips_path),
        "canonical_entry_json": str(entry_path),
        "normal_asset_id": normal_id,
    }


def build_vfx_dual_export(
    out_dir: Path,
    asset_id: str,
    rel_albedo: str,
    image_size: tuple[int, int],
    frame_size: tuple[int, int],
    frame_count: int,
    *,
    frame_duration: float = 0.065,
    blend: str = "add",
    anchor_mode: str = "center",
    presentation_tags: tuple[str, ...] = ("slash", "holy", "impact"),
    scaling: str = "pixel",
) -> dict[str, Any]:
    """Export additive VFX sheet as VFXAsset (.asset.json) + Legacy + Battle VFX entry."""
    frames = list(range(frame_count))
    clips = {
        "play": {
            "frames": frames,
            "frame_duration": frame_duration,
            "loop": False,
        }
    }
    sheet_path, clips_path = write_field_sheet_and_clips(
        out_dir, asset_id, image_size, frame_size, (0.5, 0.5), clips, scaling=scaling
    )
    ms = max(16, int(round(frame_duration * 1000.0)))
    vfx_obj = VFXAsset(
        CanonicalAsset(asset_id, "vfx", AssetSource(rel_albedo)),
        (
            VFXVariant(
                "play",
                HighFidelityClip(
                    "play",
                    frame_size,
                    tuple(str(i) for i in frames),
                    (FrameTiming(ms),),
                    loop=False,
                ),
                VFXAnchor(mode="target", offset=(0.0, 0.0), bone_or_socket=None),
                properties=(("blend", blend), ("align", "content")),
            ),
        ),
        "play",
        presentation_tags=frozenset(presentation_tags),
    )
    asset_path = write_canonical_document(
        out_dir / f"{asset_id}.asset.json",
        vfx_obj,
        tags=("hd2d", "vfx", "battle"),
    )
    project_entry = _project_sprite_sheet_entry(
        asset_id=f"battle.fx.{asset_id}",
        rel_albedo=rel_albedo,
        frame_size=frame_size,
        pivot=(0.5, 0.5),
        clips=clips,
        tags=["battle", "vfx", "hd2d"],
        normal_asset_id=None,
        extra_meta={
            "vfx": {
                "anchor": anchor_mode,
                "offset": [0.0, 0.0],
                "scale": 1.0,
                "opacity": 1.0,
                "blend": blend,
                "align": "content",
            },
            "face_attacker": True,
        },
        scaling=scaling,
    )
    entry_path = write_json(out_dir / f"{asset_id}_canonical_entry.json", project_entry)
    return {
        "asset_json": str(asset_path),
        "sheet_json": str(sheet_path),
        "clips_json": str(clips_path),
        "canonical_entry_json": str(entry_path),
    }


def build_prop_dual_export(
    out_dir: Path,
    asset_id: str,
    rel_albedo: str,
    rel_normal: str | None,
    image_size: tuple[int, int],
    frame_size: tuple[int, int],
    pivot: tuple[float, float],
    clips: dict[str, dict[str, Any]],
    *,
    collision_rect: tuple[float, float, float, float],
    interactions: list[dict[str, Any]] | None = None,
    light_preset: dict[str, Any] | None = None,
    shadow_caster: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("hd2d", "prop"),
) -> dict[str, Any]:
    """Export HD-2D prop (including point-light & shadow-caster presets) in dual Asteria format."""
    sheet_path, clips_path = write_field_sheet_and_clips(
        out_dir, asset_id, image_size, frame_size, pivot, clips
    )
    normal_id = f"{asset_id}.normal" if rel_normal else None
    cx, cy, cw, ch = collision_rect
    inter_objs = tuple(
        InteractionPoint(
            name=it["name"],
            position=(float(it["position"][0]), float(it["position"][1])),
            tags=frozenset(it.get("tags", ())),
            metadata=tuple(sorted((it.get("metadata") or {}).items())),
        )
        for it in (interactions or [])
    )
    props_kv: dict[str, Any] = {"frame_size": list(frame_size), "scaling": "pixel"}
    if light_preset:
        props_kv["asteria.LightSource2D"] = light_preset
    if shadow_caster:
        props_kv["asteria.ShadowCaster2D"] = shadow_caster
    if normal_id:
        props_kv["normal_asset_id"] = normal_id

    prop_obj = prop_asset(
        asset_id,
        rel_albedo,
        (
            PropVisual(
                rel_albedo,
                frame_size,
                pivot,
                z_offset=0.0,
                opacity=1.0,
                material=normal_id,
            ),
        ),
        collisions=(CollisionShape(kind="rect", points=(), size=(cw, ch), offset=(cx, cy)),),
        interactions=inter_objs,
        properties=tuple(sorted(props_kv.items())),
    )
    meta: dict[str, Any] = {"scaling": "pixel"}
    if normal_id:
        meta["material"] = {"normal_asset_id": normal_id, "normal_space": "opengl_y_up"}
    if light_preset:
        meta["light_source_2d"] = light_preset
    if shadow_caster:
        meta["shadow_caster_2d"] = shadow_caster

    asset_path = write_canonical_document(
        out_dir / f"{asset_id}.asset.json",
        prop_obj,
        tags=tags,
        metadata=meta,
    )
    project_entry = _project_sprite_sheet_entry(
        asset_id=f"prop.{asset_id}",
        rel_albedo=rel_albedo,
        frame_size=frame_size,
        pivot=pivot,
        clips=clips,
        tags=list(tags),
        normal_asset_id=normal_id,
        extra_meta={
            k: v
            for k, v in (
                ("light_source_2d", light_preset),
                ("shadow_caster_2d", shadow_caster),
            )
            if v is not None
        },
    )
    entry_path = write_json(out_dir / f"{asset_id}_canonical_entry.json", project_entry)
    return {
        "asset_json": str(asset_path),
        "sheet_json": str(sheet_path),
        "clips_json": str(clips_path),
        "canonical_entry_json": str(entry_path),
        "normal_asset_id": normal_id,
    }


def build_tileset_dual_export(
    out_dir: Path,
    asset_id: str,
    rel_albedo: str,
    rel_normal: str | None,
    image_size: tuple[int, int],
    tile_size: tuple[int, int],
    tile_defs: list[dict[str, Any]],
    *,
    tags: tuple[str, ...] = ("hd2d", "tileset", "autotile"),
) -> dict[str, Any]:
    """Export Tileset as Canonical TilesetAsset (.asset.json) + Legacy *_sheet/_tileset.json."""
    tw, th = tile_size
    cols = image_size[0] // tw
    rows = image_size[1] // th
    tex_id = stable_uuid(f"texture:{asset_id}")
    sheet_id = stable_uuid(f"sprite_sheet:{asset_id}")

    sheet_data = {
        "texture_asset_id": tex_id,
        "scaling": "pixel",
        "frames": _grid_frames(image_size[0], image_size[1], tw, th, (0.0, 0.0)),
    }
    sheet_path = write_json(out_dir / f"{asset_id}_sheet.json", sheet_data)

    legacy_tiles: dict[str, Any] = {}
    canon_tiles: list[CanonicalTileDef] = []
    for td in tile_defs:
        tid = int(td["tile_id"])
        fidx = int(td.get("frame_index", tid))
        coll = str(td.get("collision", "none"))
        terrain = str(td.get("terrain", ""))
        ttags = list(td.get("tags", ()))
        anim = [int(a) for a in td.get("animation", ())]
        fms = float(td.get("frame_ms", 0.0))

        legacy_entry: dict[str, Any] = {
            "frame_index": fidx,
            "collision": coll,
            "terrain": terrain,
            "tags": ttags,
        }
        if anim:
            legacy_entry["animation"] = anim
            legacy_entry["frame_ms"] = fms
        legacy_tiles[str(tid)] = legacy_entry

        if coll in ("solid", "water"):
            tcoll = TileCollision("rect", ((0, 0), (tw, 0), (tw, th), (0, th)))
        else:
            tcoll = TileCollision("none", ())
        props = tuple(sorted((("tags", ttags), ("collision_kind", coll))))
        canon_tiles.append(
            CanonicalTileDef(
                tile_id=tid,
                terrain=terrain or None,
                collision=tcoll,
                properties=props,
                animation=tuple(anim),
                frame_ms=float(fms) if anim and fms > 0 else None,
            )
        )

    tileset_legacy = {
        "sprite_sheet_asset_id": sheet_id,
        "tile_width": tw,
        "tile_height": th,
        "tiles": legacy_tiles,
    }
    tileset_json_path = write_json(out_dir / f"{asset_id}_tileset.json", tileset_legacy)

    normal_id = f"{asset_id}.normal" if rel_normal else None
    meta: dict[str, Any] = {"scaling": "pixel", "autotile_mode": "edge4"}
    if normal_id:
        meta["material"] = {"normal_asset_id": normal_id, "normal_space": "opengl_y_up"}

    ts_asset = tileset_asset(
        asset_id,
        rel_albedo,
        image_size,
        tile_size,
        cols,
        rows,
        tiles=tuple(canon_tiles),
    )
    asset_path = write_canonical_document(
        out_dir / f"{asset_id}.asset.json",
        ts_asset,
        tags=tags,
        metadata=meta,
    )
    return {
        "asset_json": str(asset_path),
        "sheet_json": str(sheet_path),
        "tileset_json": str(tileset_json_path),
        "normal_asset_id": normal_id,
    }


def _project_sprite_sheet_entry(
    *,
    asset_id: str,
    rel_albedo: str,
    frame_size: tuple[int, int],
    pivot: tuple[float, float],
    clips: dict[str, dict[str, Any]],
    tags: list[str],
    normal_asset_id: str | None,
    extra_meta: dict[str, Any] | None = None,
    scaling: str = "pixel",
) -> dict[str, Any]:
    meta_dict: dict[str, Any] = {
        "frame_size": list(frame_size),
        "pivot": list(pivot),
        "scaling": scaling,
        "clips": clips,
    }
    if normal_asset_id:
        meta_dict["material"] = {"normal_asset_id": normal_asset_id}
    if extra_meta:
        meta_dict.update(extra_meta)
    return {
        "asset_id": asset_id,
        "kind": "sprite_sheet",
        "source": {"uri": rel_albedo},
        "tags": sorted(tags),
        "metadata": [[k, meta_dict[k]] for k in sorted(meta_dict)],
    }


def pack_shelf_atlas(
    inputs: dict[str, Image.Image],
    out_png: Path,
    out_json: Path,
    *,
    padding: int = 1,
    max_width: int = 1024,
) -> dict[str, Any]:
    """Deterministic shelf atlas packer matching asteria.assets.autofix.repack_atlas."""
    ordered = sorted(inputs.items(), key=lambda kv: (-kv[1].height, kv[0]))
    x = padding
    y = padding
    row_h = 0
    placements: dict[str, tuple[int, int, int, int]] = {}
    used_w = padding

    for name, im in ordered:
        w, h = im.size
        if x + w + padding > max_width and x > padding:
            x = padding
            y += row_h + padding
            row_h = 0
        placements[name] = (x, y, w, h)
        x += w + padding
        used_w = max(used_w, x)
        row_h = max(row_h, h)

    atlas_w = max(1, used_w)
    atlas_h = max(1, y + row_h + padding)
    canvas = Image.new("RGBA", (atlas_w, atlas_h), (0, 0, 0, 0))
    for name, (px, py, _, _) in placements.items():
        canvas.paste(inputs[name].convert("RGBA"), (px, py))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    atlas_json = {
        "image": out_png.name,
        "regions": {k: list(v) for k, v in sorted(placements.items())},
    }
    write_json(out_json, atlas_json)
    return atlas_json


def write_qa_envelope(
    out_path: Path,
    *,
    asset_id: str,
    qa_metrics: dict[str, Any],
    output_files: list[Path],
    not_proven: list[str] | None = None,
) -> Path:
    """Write an agent-sprite-forge style machine-readable QA envelope with SHA-256 outputs."""
    envelope = {
        "schema": "asteria.sprite_forge.qa.v1",
        "asset_id": asset_id,
        "status": qa_metrics.get("status", "pass"),
        "method": "asteria_sprite_forge_v1",
        "metrics": qa_metrics,
        "notProven": not_proven or ["manual visual art-direction review"],
        "outputs": [
            {
                "path": p.name,
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
            }
            for p in output_files
            if p.exists()
        ],
        "tool": {"name": "asteria_sprite_forge", "version": "1.0.0"},
    }
    return write_json(out_path, envelope)
