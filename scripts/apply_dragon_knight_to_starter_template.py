"""Replace the protagonist swordsman (Roger / hero_01) in Starter Template
with the Smooth Anime Dragon Knight via Asteria's canonical GUI config files.

Updates ``reference_projects/starter_template/project.asteria.json`` (loaded and edited
by Asteria Editor across Scene, Assets, Database, Battle, Presentation, and Events) as well as
``playable_test_manifest.json`` and ``playable_assets/``:

1. Field Character (Scene -> Hearthfold -> Player, Assets -> Characters):
   - Copies smooth 4x4 96x96 field sheet + normal map + 3x4 MV fallback into
     ``playable_assets/characters/``.
   - Writes paired ``dragon_knight_field_sheet.json`` (``scaling: "smooth"``, exact
     ``feet_pivot_y``) and ``dragon_knight_field_clips.json`` (4-dir ``idle_*`` / ``walk_*``).
   - Registers texture, normal, sprite_sheet, and animation records in ``assets.assets`` and
     switches the Player entity's ``SpriteRenderer2D``, ``Animator2D`` (preserving
     ``stride=24.0``), and ``Transform`` (``scale_x = scale_y = 0.42`` so the 96x96 smooth figure
     stands ~36 world px tall beside 32 px townsfolk).
2. Battle Combatant (Presentation -> Sprite Animation & Battle -> Combatant Visuals):
   - Copies smooth 9x6 192x192 battle sheet + normal map into ``playable_assets/battle/``.
   - Updates canonical asset ``battle.combatant.hero_01`` with ``scaling: "smooth"``,
     ``frame_size: [192, 192]``, ``body_height``, ``pivot``, ``material.normal_asset_id``, and
     all 18 RPG Maker MV + JRPG combat clips (including ``attack2`` jump slash, ``attack3`` /
     ``skill`` Dragon-Flame sword enchant, grounded ``ko``, ``revive``, ``transform``, ``victory``,
     ``evade``).
   - Updates ``combatant_visuals["hero_01"]`` with portrait/small-portrait/icon bindings,
     ``scale_x = scale_y = 0.32`` (~44.5 battle layout units), and full visual state table.
3. Character Portraits (Database -> Actors, Battle HUD, Events -> Dialogue):
   - Copies all 8 high-res anime expressions into ``playable_assets/portraits/`` (and updates
     ``hero_01.png``) and registers canonical ``portrait`` assets (``portrait.hero_01`` +
     ``portrait.hero_01.<expression>``) so every expression appears in Editor portrait pickers.
   - Wires Roger's camp dialogue portrait in ``event_programs["common.camp"]``.
4. Battle VFX & Ability Timelines (Presentation -> Ability Timelines):
   - Copies smooth ``fx_dragon_slash.png`` (6f) and ``fx_dragon_wave.png`` (4f), registers
     ``battle.fx.dragon_slash`` and ``battle.fx.dragon_wave`` (``scaling: "smooth"``), and wires
     them onto Roger's signature sword/dragon skills.
5. Playtest Manifest (``playable_test_manifest.json``):
   - Updates ``field.player_sheet``, ``field.player_frame_size``, ``field.player_scaling``,
     ``field.player_render_width``, and ``battle.heroes[0]``.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import sys
import uuid
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SRC_SLICE = REPO / "asset_library" / "vertical_slices" / "anime_hd2d_hero"
DEMO = REPO / "reference_projects" / "starter_template"

sys.path.insert(0, str(REPO / "src"))

from asteria.assets import AssetRecord  # noqa: E402
from asteria.assets.canonical import AssetSource, CanonicalAsset  # noqa: E402
from asteria.core import Transform  # noqa: E402
from asteria.graphics.character_placement import feet_pivot_y  # noqa: E402
from asteria.presentation.battle.combatant_visuals import (  # noqa: E402
    BattleCombatantVisualProfile,
    BattleVisualAssetSet,
    BattleVisualStateDefinition,
    BattleVisualTransform,
)
from asteria.presentation.battle.motion_sequence import BattleMotionBeat  # noqa: E402
from asteria.project import Project  # noqa: E402
from asteria.runtime import Animator2DComponent, SpriteRenderer2D  # noqa: E402
from asteria.runtime.component_registry import default_component_registry  # noqa: E402

NS = uuid.NAMESPACE_URL
TEX_FIELD_ID = str(uuid.uuid5(NS, "asteria://full-verification/dragon-knight/field-texture"))
TEX_FIELD_NORMAL_ID = str(
    uuid.uuid5(NS, "asteria://full-verification/dragon-knight/field-normal-texture")
)
SHEET_FIELD_ID = str(uuid.uuid5(NS, "asteria://full-verification/dragon-knight/field-sheet"))
ANIM_FIELD_ID = str(uuid.uuid5(NS, "asteria://full-verification/dragon-knight/field-clips"))

PROVENANCE = (
    ("license", "Project Original"),
    ("source", "asset_library/vertical_slices/anime_hd2d_hero"),
)

FACE_EXPRESSIONS = (
    ("neutral", "face_0_neutral.png"),
    ("happy", "face_1_happy.png"),
    ("battle_shout", "face_2_battle_shout.png"),
    ("serious", "face_3_serious.png"),
    ("surprised", "face_4_surprised.png"),
    ("hurt", "face_5_hurt.png"),
    ("sad", "face_6_sad.png"),
    ("awakened_flame", "face_7_awakened_flame.png"),
)

# Slash/wave VFX cues stripped from clean physical swing & jump-slash attacks.
STRIP_PHYSICAL_VFX = frozenset(
    {
        "battle.fx.dragon_slash",
        "battle.fx.dragon_wave",
        "battle.fx.slash",
        "battle.fx.slash2",
        "battle.fx.cut",
        "battle.fx.cutx",
        "battle.fx.cutd",
    }
)

# Clean physical strikes: NO sword-wave VFX overlay on normal swing or jump slash.
CLEAN_PHYSICAL_SKILLS = {
    "attack_sword": "attack",
    "quick_slash": "attack",
    "versatile_strike": "attack",
    "brave_slash": "attack2",
    "valiant_slash": "attack2",
    "momentum_strike": "attack2",
    "rush_blow": "attack2",
    "cleave": "attack2",
}

# Special sword-wave & Dragon-Flame sword skills: keep smooth anime VFX + special motions.
SPECIAL_SWORD_SKILLS = {
    "brave_slash_ii": ("attack3", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "art_rending_gale": ("attack3", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "art_whirlwind": ("attack3", "battle.fx.dragon_slash", None),
    "dragon_breath": ("attack3", "battle.fx.dragon_wave", None),
    "gigaslash": ("attack3", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "dragon_slayer": ("dragon_flame_slash", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "hero_finale": ("dragon_flame_slash", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "dragon_claw": ("dragon_flame_slash", "battle.fx.dragon_slash", None),
    "holy_blade": ("dragon_flame_slash", "battle.fx.dragon_slash", None),
    "art_dawn_edge": ("dragon_flame_slash", "battle.fx.dragon_slash", "battle.fx.dragon_wave"),
    "valiant_slash__ember": (
        "dragon_flame_slash",
        "battle.fx.dragon_slash",
        "battle.fx.dragon_wave",
    ),
    "dragon_form": ("transform", None, None),
}

# Magic / spell / support abilities: play Chant (0.0s) -> Cast (0.18s).
CHANT_CAST_SKILLS = (
    "fire_bolt",
    "fire_storm",
    "ice_bolt",
    "ice_storm",
    "lightning_bolt",
    "lightning_storm",
    "light_bolt",
    "light_storm",
    "dark_bolt",
    "dark_storm",
    "wind_bolt",
    "wind_storm",
    "earth_bolt",
    "earth_storm",
    "prismatic_cataclysm",
    "fireball",
    "fireball_ii",
    "frost_lance",
    "thunder_chain",
    "holy_light",
    "holy_nova",
    "mend",
    "arcane_barrier",
    "mana_shield",
    "arcane_surge",
    "aegis_of_courage",
    "rallying_cry",
    "sanctuary",
    "blessing",
    "smite",
    "meteor_fall",
    "genesis",
    "elemental_weave",
)

GUARD_SKILLS = ("guard_stance", "shield_wall", "counter_stance", "art_iron_vow")
ITEM_SKILLS = ("concoct",)


def _upsert_asset_record(project: Project, record: AssetRecord) -> None:
    old = project.assets.get(record.id)
    if old is not None:
        project.assets._by_id.pop(old.id, None)
        project.assets._by_path.pop(old.source_path, None)
    project.assets.add(record)


def _measure_body_height(image: Image.Image, frame_w: int, frame_h: int) -> int:
    cell = image.crop((0, 0, frame_w, frame_h)).convert("RGBA")
    bbox = cell.getbbox()
    if bbox is None:
        return frame_h
    return int(bbox[3] - bbox[1])


def _copy_assets() -> dict[str, float | int]:
    assets_root = DEMO / "playable_assets"
    chars_dir = assets_root / "dragon_knight"
    battle_dir = assets_root / "battle"
    portraits_dir = assets_root / "portraits"
    chars_dir.mkdir(parents=True, exist_ok=True)
    battle_dir.mkdir(parents=True, exist_ok=True)
    portraits_dir.mkdir(parents=True, exist_ok=True)

    # 1. Field walking sheets (4x4 for TileSceneView/Editor + 3x4 MV for manifest fallback)
    field_src = SRC_SLICE / "01_hero_field"
    field_png = chars_dir / "dragon_knight_field.png"
    shutil.copy2(field_src / "hero_field.png", field_png)
    shutil.copy2(field_src / "hero_field_normal.png", chars_dir / "dragon_knight_field_normal.png")
    shutil.copy2(field_src / "$hero_field_mv.png", chars_dir / "dragon_knight_field_mv.png")
    shutil.copy2(
        field_src / "$hero_field_mv_normal.png", chars_dir / "dragon_knight_field_mv_normal.png"
    )

    with Image.open(field_png) as field_img:
        field_img = field_img.convert("RGBA")
        cell = 96
        field_frames = [(c * cell, r * cell, cell, cell) for r in range(4) for c in range(4)]
        field_pivot_y = round(float(feet_pivot_y(field_img, field_frames)), 4)

    field_sheet = {
        "texture_asset_id": TEX_FIELD_ID,
        "scaling": "smooth",
        "frames": [
            {
                "x": x,
                "y": y,
                "width": w,
                "height": h,
                "pivot_x": 0.5,
                "pivot_y": field_pivot_y,
            }
            for x, y, w, h in field_frames
        ],
    }
    (chars_dir / "dragon_knight_field_sheet.json").write_text(
        json.dumps(field_sheet, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    field_clips = {
        "clips": {
            "idle_down": {"keyframes": [{"frame_index": 0, "duration": 0.25}], "loop": True},
            "idle_left": {"keyframes": [{"frame_index": 4, "duration": 0.25}], "loop": True},
            "idle_right": {"keyframes": [{"frame_index": 8, "duration": 0.25}], "loop": True},
            "idle_up": {"keyframes": [{"frame_index": 12, "duration": 0.25}], "loop": True},
            "walk_down": {
                "keyframes": [{"frame_index": i, "duration": 0.12} for i in (0, 1, 2, 3)],
                "loop": True,
            },
            "walk_left": {
                "keyframes": [{"frame_index": i, "duration": 0.12} for i in (4, 5, 6, 7)],
                "loop": True,
            },
            "walk_right": {
                "keyframes": [{"frame_index": i, "duration": 0.12} for i in (8, 9, 10, 11)],
                "loop": True,
            },
            "walk_up": {
                "keyframes": [{"frame_index": i, "duration": 0.12} for i in (12, 13, 14, 15)],
                "loop": True,
            },
        }
    }
    (chars_dir / "dragon_knight_field_clips.json").write_text(
        json.dumps(field_clips, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 2. Battle sheet (9x6 192x192 smooth anime, all 18 MV motions) + normal map
    battle_src = SRC_SLICE / "04_hero_battle"
    battle_png = battle_dir / "dragon_knight_battle.png"
    shutil.copy2(battle_src / "hero_battle.png", battle_png)
    shutil.copy2(
        battle_src / "hero_battle_normal.png", battle_dir / "dragon_knight_battle_normal.png"
    )
    with Image.open(battle_png) as battle_img:
        battle_img = battle_img.convert("RGBA")
        # Measure feet pivot from the standing idle row (frames 0..2) so jumping/ko frames
        # do not distort ground alignment.
        stand_frames = [(c * 192, 0, 192, 192) for c in range(3)]
        battle_pivot_y = round(float(feet_pivot_y(battle_img, stand_frames)), 4)
        battle_body_height = _measure_body_height(battle_img, 192, 192)

    # 3. Battle VFX (smooth forward amber slash + dragon wave)
    # Asteria's battle renderer treats `face_attacker: True` sheets as travelling RIGHT and
    # flips them horizontally when striking an enemy on the left (battle/frame.py:353).
    # Our source strips travel LEFT, so flip each 192x192 frame horizontally on export.
    vfx_src = SRC_SLICE / "06_vfx_amber_slash"
    for src_name, dst_name in (
        ("vfx_amber_slash.png", "fx_dragon_slash.png"),
        ("vfx_dragon_wave.png", "fx_dragon_wave.png"),
    ):
        with Image.open(vfx_src / src_name) as vfx_im:
            vfx_im = vfx_im.convert("RGBA")
            cell_w = vfx_im.height
            n_frames = max(1, vfx_im.width // cell_w)
            flipped = Image.new("RGBA", vfx_im.size, (0, 0, 0, 0))
            for i in range(n_frames):
                fr = vfx_im.crop((i * cell_w, 0, (i + 1) * cell_w, cell_w))
                flipped.paste(fr.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (i * cell_w, 0))
            flipped.save(battle_dir / dst_name)

    # 4. Portraits (8 anime expressions + default hero_01.png + 4x2 HD facesheet)
    faces_src = SRC_SLICE / "02_hero_faces"
    shutil.copy2(
        faces_src / "individual_256" / "face_0_neutral.png", portraits_dir / "hero_01.png"
    )
    shutil.copy2(
        faces_src / "hero_faces_hd_1024x512.png", portraits_dir / "dragon_knight_faces_hd.png"
    )
    for expr, filename in FACE_EXPRESSIONS:
        shutil.copy2(
            faces_src / "individual_256" / filename,
            portraits_dir / f"dragon_knight_{expr}.png",
        )

    return {
        "field_pivot_y": field_pivot_y,
        "battle_pivot_y": battle_pivot_y,
        "battle_body_height": battle_body_height,
    }


def _battle_clips() -> dict[str, dict]:
    """All 18 RPG Maker MV motions + Asteria Starter Template battle clip roles on 9x6 grid.

    9x6 layout in hero_battle.png:
      Row 0: [0..2] wait/idle,   [3..5] jump_slash,    [6..8] escape
      Row 1: [9..11] walk,       [12..14] swing,       [15..17] victory
      Row 2: [18..20] chant,     [21..23] sword_wave,  [24..26] dying
      Row 3: [27..29] guard,     [30..32] skill flame, [33..35] status/abnormal
      Row 4: [36..38] hit,       [39..41] cast/spell,  [42..44] sleep
      Row 5: [45..47] evade,     [48..50] item,        [51..53] ko/dead (grounded)
    """
    return {
        "idle": {"frames": [0, 1, 2, 1], "frame_duration": 0.22, "loop": True},
        "wait": {"frames": [0, 1, 2, 1], "frame_duration": 0.22, "loop": True},
        "walk": {"frames": [9, 10, 11, 10], "frame_duration": 0.14, "loop": True},
        "chant": {"frames": [18, 19, 20, 19], "frame_duration": 0.18, "loop": True},
        "guard": {"frames": [27, 28, 29, 28], "frame_duration": 0.24, "loop": True},
        "hit": {"frames": [36, 37, 38, 0], "frame_duration": 0.09, "loop": False},
        "evade": {"frames": [45, 46, 47, 0], "frame_duration": 0.09, "loop": False},
        "attack": {
            "frames": [12, 13, 14, 0],
            "frame_duration": 0.09,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "attack2": {
            "frames": [3, 4, 5, 0],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "attack3": {
            "frames": [21, 22, 23, 0],
            "frame_duration": 0.12,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "dragon_flame_slash": {
            "frames": [30, 31, 32, 21, 22, 23, 0],
            "frame_duration": 0.095,
            "loop": False,
            "events": {"4": ["hit"]},
        },
        "thrust": {
            "frames": [3, 4, 5, 0],
            "frame_duration": 0.10,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "missile": {"frames": [21, 22, 23, 0], "frame_duration": 0.12, "loop": False},
        "skill": {
            "frames": [30, 31, 32, 0],
            "frame_duration": 0.11,
            "loop": False,
            "events": {"1": ["hit"]},
        },
        "cast": {"frames": [39, 40, 41, 0], "frame_duration": 0.11, "loop": False},
        "item": {"frames": [48, 49, 50, 0], "frame_duration": 0.11, "loop": False},
        "escape": {"frames": [6, 7, 8], "frame_duration": 0.14, "loop": True},
        "victory": {"frames": [15, 16, 17], "frame_duration": 0.18, "loop": True},
        "dying": {"frames": [24, 25, 26], "frame_duration": 0.26, "loop": True},
        "status": {"frames": [33, 34, 35], "frame_duration": 0.22, "loop": True},
        "sleep": {"frames": [42, 43, 44], "frame_duration": 0.28, "loop": True},
        "ko": {"frames": [51, 52, 53], "frame_duration": 0.14, "loop": False},
        "revive": {"frames": [53, 52, 24, 0], "frame_duration": 0.11, "loop": False},
        "transform": {
            "frames": [30, 31, 32],
            "frame_duration": 0.12,
            "loop": False,
        },
    }


def _hero_visual_states() -> tuple[BattleVisualStateDefinition, ...]:
    return (
        BattleVisualStateDefinition("idle", "idle", persistent=True),
        BattleVisualStateDefinition("attack", "attack"),
        BattleVisualStateDefinition("attack2", "attack2"),
        BattleVisualStateDefinition("attack3", "attack3"),
        BattleVisualStateDefinition("dragon_flame_slash", "dragon_flame_slash"),
        BattleVisualStateDefinition("skill", "skill"),
        BattleVisualStateDefinition("chant", "chant", persistent=True),
        BattleVisualStateDefinition("cast", "cast"),
        BattleVisualStateDefinition("guard", "guard", persistent=True),
        BattleVisualStateDefinition("item", "item"),
        BattleVisualStateDefinition("evade", "evade"),
        BattleVisualStateDefinition("hit", "hit"),
        BattleVisualStateDefinition("ko", "ko", persistent=True, priority=100),
        BattleVisualStateDefinition("revive", "revive"),
        BattleVisualStateDefinition("status", "status"),
        BattleVisualStateDefinition("transform", "transform"),
        BattleVisualStateDefinition("victory", "victory", persistent=True),
        BattleVisualStateDefinition("dying", "dying", persistent=True),
        BattleVisualStateDefinition("sleep", "sleep", persistent=True),
    )


def _upgrade_motion_sequences(project: Project) -> int:
    library = project.battle_presentation_library
    known_ids = set(library.ids("motion_sequences"))
    updated = 0

    # 1. Clean physical swing & jump slash: remove sword-wave VFX overlays.
    for seq_key, anim_cue in CLEAN_PHYSICAL_SKILLS.items():
        if seq_key not in known_ids:
            continue
        seq = library.require("motion_sequences", seq_key)
        new_beats = []
        for beat in seq.beats:
            if beat.channel == "vfx" and beat.cue in STRIP_PHYSICAL_VFX:
                continue
            if beat.channel == "animation" and beat.member_id == "@source":
                beat = dataclasses.replace(beat, cue=anim_cue)
            new_beats.append(beat)
        library.set("motion_sequences", seq_key, dataclasses.replace(seq, beats=tuple(new_beats)))
        updated += 1

    # 2. Special sword-wave & Dragon-Flame skills: keep smooth anime VFX + special motions.
    for seq_key, (anim_cue, fx_primary, fx_secondary) in SPECIAL_SWORD_SKILLS.items():
        if seq_key not in known_ids:
            continue
        seq = library.require("motion_sequences", seq_key)
        new_beats = []
        vfx_index = 0
        for beat in seq.beats:
            if beat.channel == "animation" and beat.member_id == "@source":
                beat = dataclasses.replace(beat, cue=anim_cue)
            elif beat.channel == "vfx" and beat.member_id == "@target":
                if vfx_index == 0 and fx_primary:
                    beat = dataclasses.replace(beat, cue=fx_primary)
                elif vfx_index == 1 and fx_secondary:
                    beat = dataclasses.replace(beat, cue=fx_secondary)
                vfx_index += 1
            new_beats.append(beat)
        library.set("motion_sequences", seq_key, dataclasses.replace(seq, beats=tuple(new_beats)))
        updated += 1

    # 3. Magic / spell / support skills: Chant (0.0s) -> Cast (0.18s) while keeping elemental VFX.
    for seq_key in CHANT_CAST_SKILLS:
        if seq_key not in known_ids:
            continue
        seq = library.require("motion_sequences", seq_key)
        new_beats = []
        replaced_source = False
        for beat in seq.beats:
            if beat.beat_id == "cast_release":
                continue  # idempotent re-runs
            if beat.channel == "animation" and beat.member_id == "@source" and not replaced_source:
                new_beats.append(dataclasses.replace(beat, cue="chant"))
                new_beats.append(
                    BattleMotionBeat(
                        "cast_release",
                        round(float(beat.at) + 0.18, 3),
                        "animation",
                        "cast",
                        member_id="@source",
                    )
                )
                replaced_source = True
            else:
                new_beats.append(beat)
        new_beats.sort(key=lambda b: b.at)
        library.set("motion_sequences", seq_key, dataclasses.replace(seq, beats=tuple(new_beats)))
        updated += 1

    # 4. Guard stances & item/concoct skills.
    for seq_key in GUARD_SKILLS:
        if seq_key not in known_ids:
            continue
        seq = library.require("motion_sequences", seq_key)
        new_beats = [
            dataclasses.replace(b, cue="guard")
            if b.channel == "animation" and b.member_id == "@source"
            else b
            for b in seq.beats
        ]
        library.set("motion_sequences", seq_key, dataclasses.replace(seq, beats=tuple(new_beats)))
        updated += 1

    for seq_key in ITEM_SKILLS:
        if seq_key not in known_ids:
            continue
        seq = library.require("motion_sequences", seq_key)
        new_beats = []
        for beat in seq.beats:
            if beat.channel == "vfx" and beat.cue in STRIP_PHYSICAL_VFX:
                continue
            if beat.channel == "animation" and beat.member_id == "@source":
                beat = dataclasses.replace(beat, cue="item")
            new_beats.append(beat)
        library.set("motion_sequences", seq_key, dataclasses.replace(seq, beats=tuple(new_beats)))
        updated += 1

    return updated


def _update_manifest() -> None:
    path = DEMO / "playable_test_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["title"] = "Starter Template"
    manifest["field"]["player_sheet"] = "playable_assets/dragon_knight/dragon_knight_field_mv.png"
    manifest["field"]["player_frame_size"] = [96, 96]
    manifest["field"]["player_scaling"] = "smooth"
    manifest["field"]["player_render_width"] = 112
    heroes = list(manifest["battle"].get("heroes", []))
    if heroes:
        heroes[0] = "playable_assets/battle/dragon_knight_battle.png"
    else:
        heroes = ["playable_assets/battle/dragon_knight_battle.png"]
    manifest["battle"]["heroes"] = heroes
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    metrics = _copy_assets()
    registry = default_component_registry()
    project_path = DEMO / "project.asteria.json"
    project = Project.load_json(project_path, registry)
    project.name = "Starter Template"

    # 1. Register field AssetRecords (Assets browser + Scene SpriteRenderer2D / Animator2D)
    _upsert_asset_record(
        project,
        AssetRecord(
            id=TEX_FIELD_ID,
            kind="texture",
            source_path="playable_assets/dragon_knight/dragon_knight_field.png",
            name="Dragon Knight",
            importer="sprite_forge",
            metadata={"category": "characters", "style": "anime_smooth"},
        ),
    )
    _upsert_asset_record(
        project,
        AssetRecord(
            id=TEX_FIELD_NORMAL_ID,
            kind="texture",
            source_path="playable_assets/dragon_knight/dragon_knight_field_normal.png",
            name="Dragon Knight Normal",
            importer="sprite_forge",
            metadata={"category": "characters", "normal_space": "opengl_y_up"},
        ),
    )
    _upsert_asset_record(
        project,
        AssetRecord(
            id=SHEET_FIELD_ID,
            kind="sprite_sheet",
            source_path="playable_assets/dragon_knight/dragon_knight_field_sheet.json",
            name="Dragon Knight Sheet",
            importer="sprite_forge",
            metadata={"category": "characters", "scaling": "smooth"},
        ),
    )
    _upsert_asset_record(
        project,
        AssetRecord(
            id=ANIM_FIELD_ID,
            kind="animation",
            source_path="playable_assets/dragon_knight/dragon_knight_field_clips.json",
            name="Dragon Knight Animations",
            importer="sprite_forge",
            metadata={"category": "characters"},
        ),
    )

    # 2. Update Player entity on Hearthfold (Scene -> Hearthfold -> Player)
    player_id = project.game_start.player_entity_id
    player = None
    for scene in project.scenes():
        player = scene.get_entity(player_id)
        if player is not None:
            break
    if player is None:
        raise RuntimeError(f"Player entity {player_id!r} not found in Starter Template")

    transform = player.get(Transform)
    transform.scale_x = 0.42
    transform.scale_y = 0.42

    sprite = player.get(SpriteRenderer2D)
    sprite.sprite_sheet_asset_id = SHEET_FIELD_ID
    sprite.frame_index = 0

    animator = player.get(Animator2DComponent)
    animator.clip_set_id = ANIM_FIELD_ID
    animator.default_clip = "idle_down"
    animator.playing = True
    animator.speed = 1.0
    animator.stride = 24.0

    # 3. Register CanonicalAssets: field normal binding, battle combatant, portraits, smooth VFX
    project.assets.register(
        CanonicalAsset(
            "field.hero_01.normal",
            "texture",
            AssetSource(
                "playable_assets/dragon_knight/dragon_knight_field_mv_normal.png",
                "project",
                PROVENANCE,
            ),
            tags=frozenset({"field", "normal", "hero"}),
        ),
        replace=True,
    )
    project.assets.register(
        CanonicalAsset(
            "field.hero_01",
            "texture",
            AssetSource(
                "playable_assets/dragon_knight/dragon_knight_field_mv.png",
                "project",
                PROVENANCE,
            ),
            tags=frozenset({"field", "hero"}),
            metadata=(
                ("frame_size", [96, 96]),
                ("pivot", [0.5, metrics["field_pivot_y"]]),
                ("scaling", "smooth"),
                ("material", {"normal_asset_id": "field.hero_01.normal"}),
            ),
        ),
        replace=True,
    )

    project.assets._assets.pop("battle.combatant.hero_01.normal", None)
    project.assets.register(
        CanonicalAsset(
            "battle.normal.hero_01",
            "texture",
            AssetSource(
                "playable_assets/battle/dragon_knight_battle_normal.png",
                "project",
                PROVENANCE,
            ),
            tags=frozenset({"battle", "normal", "hero"}),
        ),
        replace=True,
    )
    project.assets.register(
        CanonicalAsset(
            "battle.combatant.hero_01",
            "sprite_sheet",
            AssetSource(
                "playable_assets/battle/dragon_knight_battle.png",
                "project",
                PROVENANCE,
            ),
            tags=frozenset({"battle", "combatant", "hero"}),
            metadata=(
                ("clips", _battle_clips()),
                ("frame_size", [192, 192]),
                ("pivot", [0.5, metrics["battle_pivot_y"]]),
                ("facing", "left"),
                ("body_height", int(metrics["battle_body_height"])),
                ("scaling", "smooth"),
                ("material", {"normal_asset_id": "battle.normal.hero_01"}),
            ),
        ),
        replace=True,
    )

    # Portraits (default + all 8 anime expressions)
    project.assets.register(
        CanonicalAsset(
            "portrait.hero_01",
            "portrait",
            AssetSource("playable_assets/portraits/hero_01.png", "project", PROVENANCE),
            tags=frozenset({"portrait", "hero", "expression:neutral"}),
            metadata=(("scaling", "smooth"),),
        ),
        replace=True,
    )
    for expr, _filename in FACE_EXPRESSIONS:
        project.assets.register(
            CanonicalAsset(
                f"portrait.hero_01.{expr}",
                "portrait",
                AssetSource(
                    f"playable_assets/portraits/dragon_knight_{expr}.png",
                    "project",
                    PROVENANCE,
                ),
                tags=frozenset({"portrait", "hero", f"expression:{expr}"}),
                metadata=(("scaling", "smooth"),),
            ),
            replace=True,
        )

    # Smooth Battle VFX
    project.assets.register(
        CanonicalAsset(
            "battle.fx.dragon_slash",
            "sprite_sheet",
            AssetSource("playable_assets/battle/fx_dragon_slash.png", "project", PROVENANCE),
            tags=frozenset({"battle", "vfx"}),
            metadata=(
                (
                    "clips",
                    {
                        "play": {
                            "frames": [0, 1, 2, 3, 4, 5],
                            "frame_duration": 0.055,
                            "loop": False,
                        }
                    },
                ),
                ("frame_size", [192, 192]),
                ("pivot", [0.5, 0.5]),
                ("scaling", "smooth"),
                ("vfx", {"anchor": "center", "scale": 0.44}),
                ("face_attacker", True),
            ),
        ),
        replace=True,
    )
    project.assets.register(
        CanonicalAsset(
            "battle.fx.dragon_wave",
            "sprite_sheet",
            AssetSource("playable_assets/battle/fx_dragon_wave.png", "project", PROVENANCE),
            tags=frozenset({"battle", "vfx"}),
            metadata=(
                (
                    "clips",
                    {"play": {"frames": [0, 1, 2, 3], "frame_duration": 0.065, "loop": False}},
                ),
                ("frame_size", [192, 192]),
                ("pivot", [0.5, 0.5]),
                ("scaling", "smooth"),
                ("vfx", {"anchor": "center", "scale": 0.5}),
                ("face_attacker", True),
            ),
        ),
        replace=True,
    )

    # 4. Update Battle -> Combatant Visuals -> hero_01
    project.battle_presentation_library.set(
        "combatant_visuals",
        "hero_01",
        BattleCombatantVisualProfile(
            profile_id="hero_01",
            assets=BattleVisualAssetSet(
                battlefield_asset_id="battle.combatant.hero_01",
                portrait_asset_id="portrait.hero_01",
                small_portrait_asset_id="portrait.hero_01",
                icon_asset_id="portrait.hero_01",
            ),
            states=_hero_visual_states(),
            transform=BattleVisualTransform(
                scale_x=0.32,
                scale_y=0.32,
                anchor_x=0.5,
                anchor_y=1.0,
            ),
            battlefield_visible=True,
            hud_visible=True,
        ),
    )

    # 5. Upgrade Roger's signature sword/dragon motion sequences
    seq_count = _upgrade_motion_sequences(project)

    # 6. Wire Roger's portrait into camp dialogue event
    camp = project.event_programs.get("common.camp")
    if camp is not None:
        new_instructions = []
        for ins in camp.instructions:
            args = dict(ins.args)
            if str(args.get("speaker", "")).strip() == "Roger":
                args["portrait_asset_id"] = "portrait.hero_01.neutral"
                ins = dataclasses.replace(ins, args=args)
            new_instructions.append(ins)
        project.event_programs.replace(
            "common.camp", type(camp)(tuple(new_instructions), name=camp.name)
        )

    # 7. Save canonical project.asteria.json and reload to verify round-trip
    project.save_json(project_path)
    reloaded = Project.load_json(project_path, registry)
    assert reloaded.game_start.player_entity_id == player_id

    # 8. Update playable_test_manifest.json & publish packs to asset_library/
    _update_manifest_and_report(metrics, seq_count)


def _publish_to_asset_library() -> tuple[Path, Path]:
    """Publish reusable Dragon Knight character & VFX packs into asset_library/ so any project
    can import them via File -> Import from Asset Library..."""
    lib_root = REPO / "asset_library"
    char_pack = lib_root / "characters" / "Asteria_Anime_Dragon_Knight"
    fx_pack = lib_root / "effects" / "Asteria_Anime_Dragon_Effects"

    (char_pack / "field").mkdir(parents=True, exist_ok=True)
    (char_pack / "battle").mkdir(parents=True, exist_ok=True)
    (char_pack / "portraits").mkdir(parents=True, exist_ok=True)
    fx_pack.mkdir(parents=True, exist_ok=True)

    license_txt = (
        "Asteria Anime Dragon Knight Pack\n"
        "License: CC0 1.0 Universal (Public Domain Dedication) / Project Original for Asteria.\n"
        "Free for use across all Asteria projects via File -> Import from Asset Library...\n"
    )
    (char_pack / "LICENSE.txt").write_text(license_txt, encoding="utf-8")
    (fx_pack / "LICENSE.txt").write_text(license_txt, encoding="utf-8")

    # Copy field sheets + metadata from Starter Template & vertical slice
    demo_assets = DEMO / "playable_assets"
    for fname in (
        "dragon_knight_field.png",
        "dragon_knight_field_normal.png",
        "dragon_knight_field_mv.png",
        "dragon_knight_field_mv_normal.png",
        "dragon_knight_field_sheet.json",
        "dragon_knight_field_clips.json",
    ):
        src = demo_assets / "dragon_knight" / fname
        if src.is_file():
            shutil.copy2(src, char_pack / "field" / fname)

    # Copy 9x6 battle sheet + standalone strips + JSON metadata
    for fname in ("dragon_knight_battle.png", "dragon_knight_battle_normal.png"):
        src = demo_assets / "battle" / fname
        if src.is_file():
            shutil.copy2(src, char_pack / "battle" / fname)
    battle_slice = SRC_SLICE / "04_hero_battle"
    for fname in (
        "hero_attack_swing_6f.png",
        "hero_jump_slash_6f.png",
        "hero_evade_4f.png",
        "hero_walk_4f.png",
        "hero_skill_4f.png",
        "hero_battle_sheet.json",
        "hero_battle_clips.json",
    ):
        src = battle_slice / fname
        if src.is_file():
            shutil.copy2(src, char_pack / "battle" / fname)

    # Copy portraits (HD 4x2, MV 4x2, and 8 individual expressions)
    shutil.copy2(
        SRC_SLICE / "02_hero_faces" / "hero_faces_hd_1024x512.png",
        char_pack / "portraits" / "dragon_knight_faces_hd.png",
    )
    shutil.copy2(
        SRC_SLICE / "02_hero_faces" / "hero_faces_mv_576x288.png",
        char_pack / "portraits" / "dragon_knight_faces_mv.png",
    )
    for expr, _ in FACE_EXPRESSIONS:
        src = demo_assets / "portraits" / f"dragon_knight_{expr}.png"
        if src.is_file():
            shutil.copy2(src, char_pack / "portraits" / f"dragon_knight_{expr}.png")

    # Copy Dragon Slash & Dragon Wave VFX into asset_library/effects/
    for fname in ("fx_dragon_slash.png", "fx_dragon_wave.png"):
        src = demo_assets / "battle" / fname
        if src.is_file():
            shutil.copy2(src, fx_pack / fname)
    vfx_slice = SRC_SLICE / "06_vfx_amber_slash"
    for fname in (
        "vfx_amber_slash.png",
        "vfx_amber_slash_sheet.json",
        "vfx_amber_slash_clips.json",
        "vfx_dragon_wave.png",
        "vfx_dragon_wave_sheet.json",
        "vfx_dragon_wave_clips.json",
    ):
        src = vfx_slice / fname
        if src.is_file():
            shutil.copy2(src, fx_pack / fname)

    return char_pack, fx_pack


def _update_manifest_and_report(metrics: dict[str, float | int], seq_count: int) -> None:
    _update_manifest()
    char_pack, fx_pack = _publish_to_asset_library()
    body_h = metrics["battle_body_height"]
    print(
        f"Updated Starter Template:\n"
        f"  field_pivot_y={metrics['field_pivot_y']} (scale 0.42 -> ~36px world height)\n"
        f"  battle_pivot_y={metrics['battle_pivot_y']}, body_height={body_h} "
        f"(scale 0.32 -> ~{round(body_h * 0.32, 1)} layout units)\n"
        f"  portraits registered: 1 default + {len(FACE_EXPRESSIONS)} expressions\n"
        f"  motion_sequences upgraded: {seq_count}\n"
        f"  asset_library packs published:\n"
        f"    - {char_pack.relative_to(REPO)}\n"
        f"    - {fx_pack.relative_to(REPO)}"
    )


if __name__ == "__main__":
    main()
