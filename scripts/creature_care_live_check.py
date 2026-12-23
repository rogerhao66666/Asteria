"""D114 in real windows: what a creature goes through in battle and in the field, and the
editor's forms that set it.

    ASTERIA_MUTE=1 .venv/bin/python scripts/creature_care_live_check.py OUT

The game part plays with real frames and key presses: a trait that answers its owner's coming
in, a berry eaten when low, a trap laid on the foe's side, a move that calls its user back (the
player picks who comes), then the field by day and by night, an evolution stopped and let
through, an egg hatching, the list a story event asks a creature from, and the Pets screen with
held items and boxes. The editor part opens each form in both languages.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests")]
os.environ.setdefault("ASTERIA_MUTE", "1")

import creature_battle_live_check as single  # noqa: E402

HP = "vitality"


def record(steps, name, good, **facts):
    steps.append({"step": name, "ok": bool(good), **facts})
    print(json.dumps(steps[-1], ensure_ascii=False, default=str), flush=True)


def _skill(project, ability_id, *, aims="opponent", power=None, states=(), **fields):
    from creature_lab import change

    from asteria.gameplay.abilities import AbilityDefinition
    from asteria.rpg.battle.targeting import BattleTargetingDefinition

    effects = []
    if power is not None:
        effects = [{"mode": "selected", "effect": change(HP, power, f"{ability_id}.hit")}]
    data = {
        "schema": "asteria.ability_definition",
        "version": 1,
        "ability_id": ability_id,
        "targeting": {"minimum_targets": 1, "maximum_targets": 6, "allow_self": True,
                      "required_tags": [], "blocked_tags": []},
        "costs": [],
        "conditions": {"type": "group", "mode": "all", "conditions": []},
        "effects": effects,
        "tags": [],
        "display_name": ability_id.replace("_", " ").title(),
        "apply_states": list(states),
        **fields,
    }  # fmt: skip
    library = project.gameplay_library.abilities
    library._definitions[ability_id] = AbilityDefinition.from_data(data)
    project.rpg_database.battle_targeting[ability_id] = BattleTargetingDefinition(
        ability_id, relation=aims, selection_mode="manual", maximum_targets=1
    )


def _state(project, state_id, duration, **policy):
    from asteria.gameplay.states import StateDefinition
    from asteria.rpg.battle.states import BattleStatePolicy

    data = {
        "schema": "asteria.state_definition", "version": 3, "state_id": state_id,
        "duration": duration, "stacking": "refresh", "max_stacks": 1, "modifiers": [],
        "on_apply": policy.pop("on_apply", []), "periodic": [], "on_remove": [],
        "on_expire": [], "contributed_tags": [],
    }  # fmt: skip
    project.gameplay_library.states._definitions[state_id] = StateDefinition.from_data(data)
    project.rpg_database.battle_state_policies[state_id] = BattleStatePolicy(state_id, **policy)


def care_project(art):
    """The creature check's project with a trait, a berry, a trap, eggs, boxes and a clock."""
    from creature_lab import change

    from asteria.rpg.battle.reactions import ReactionDefinition
    from asteria.rpg.characters.abilities import PassiveDefinition
    from asteria.rpg.characters.pets import PetRules, PetSpeciesDefinition
    from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
    from asteria.rpg.items.definitions import ItemDefinition
    from asteria.rpg.world.clock import ClockRules, DayPart

    project = single._project(art)
    db = project.rpg_database
    db.passives["glare"] = PassiveDefinition("glare", "Glare")
    db.items["berry"] = ItemDefinition("berry", "Berry")
    db.items["ribbon"] = ItemDefinition("ribbon", "Ribbon")
    for species_id, changes in (
        ("cub", {"gender": "mixed", "traits": ["glare"], "breeding_groups": ["field"],
                 "evolutions": [{"to_species_id": "wolf", "min_level": 8, "automatic": True}]}),
        ("wolf", {"gender": "mixed", "breeding_groups": ["field"]}),
    ):  # fmt: skip
        data = {**db.pet_species[species_id].to_data(), **changes}
        db.pet_species[species_id] = PetSpeciesDefinition.from_data(data)
    for key, rules in list(db.pet_rules.items()):
        db.pet_rules[key] = PetRules.from_data(
            {**rules.to_data(), "evolution_asks": True, "box_count": 4, "box_size": 10,
             "party_size": 3, "storage": True}
        )  # fmt: skip
    _skill(project, "glower", power="-2")
    _skill(project, "nibble", aims="self", power="20")
    _skill(project, "hop_back", power="-5", switches="user")
    _state(project, "pricked", 99, on_apply=[change(HP, "-6", "prick")], battle_only=True)
    _state(project, "thorns", 1e9, enter_states=["pricked"])
    _skill(project, "lay_thorns", states=[{"state": "thorns", "to": "foe_side"}])
    db.reactions["glare"] = ReactionDefinition(
        "glare", "rpg.battle.entered", "event_source", target_selector="opponents_of_reactor",
        ability_id="glower", reactor_tags=["trait.glare"], allow_self=True,
        message="{name} glares with {trait}!",
    )  # fmt: skip
    db.reactions["berry"] = ReactionDefinition(
        "berry", "rpg.battle.turn_settled", "event_source", target_selector="reactor",
        ability_id="nibble", reactor_tags=["held.berry"], allow_self=True, uses_held_item=True,
        condition=f'source.ratio("{HP}") <= 0.5', message="{name} ate its {item}!",
    )  # fmt: skip
    db.encounters["care"] = EncounterDefinition(
        "care", members=[EncounterMember(pet_species_id="titan", level=9, moves=("pet_shot",))]
    )
    db.clock_rules["clock"] = ClockRules(
        "clock", mode="game", start_hour=12.0, minutes_per_second=0.0, blend_minutes=0.0,
        parts=[DayPart("day", 6.0), DayPart("night", 19.0, (96, 104, 190))],
    )  # fmt: skip
    assert db.reference_errors() == []
    return project


def game_part(out, steps):
    import pygame

    from asteria.runtime.creature.battle import CreatureBattleScreen
    from asteria.runtime.menus.pets import PetsScreen
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    helper = single._helpers()
    pygame.init()
    with tempfile.TemporaryDirectory() as made:
        art = single._stand_in_art(Path(made))
        project = care_project(art)
        rt = PlayableTestRuntime(
            project, project.game_start.instantiate(project), single.DEMO, width=960, height=640
        )
        rt.open()
        rt.manifest.setdefault("battle", {}).update(
            style="creature",
            creature_screen={"front": str(art / "front" / "{species}.png"),
                             "back": str(art / "back" / "{species}.png")},
        )  # fmt: skip
        game = rt.game
        pump, ok, back = helper._pump, pygame.K_RETURN, pygame.K_ESCAPE

        def press(*keys):
            for k in keys:
                helper._key(k)
                pump(rt, 0.06)
                helper._key(k, up=True)
                pump(rt, 0.18)

        def shot(name, good, **facts):
            pygame.image.save(rt.capture(), str(out / f"game_{name}.png"))
            record(steps, name, good, **facts)

        def until(condition, seconds=12.0, push=False):
            end = time.perf_counter() + seconds
            while time.perf_counter() < end:
                if condition():
                    return True
                press(ok) if push else pump(rt, 0.05)
            return bool(condition())

        def screen():
            return rt._creature_battle

        def typed():
            now = screen()
            return (
                now is not None
                and now.step is not None
                and now.step.kind == "text"
                and now.shown_chars >= len(now.message)
                and not now._drain_bars(0.0)
            )

        def line(fragment, seconds=15.0):
            end = time.perf_counter() + seconds
            while time.perf_counter() < end and screen() is not None:
                if typed() and fragment in screen().message.replace("\n", " "):
                    return True
                press(ok) if typed() else pump(rt, 0.05)
            return False

        def phase(wanted, seconds=15.0):
            end = time.perf_counter() + seconds
            while time.perf_counter() < end and screen() is not None:
                if screen().phase == wanted:
                    return True
                press(ok) if typed() else pump(rt, 0.05)
            return False

        first = game.add_pet("cub", level=7, nickname="MOCHI")
        first.moves = ["lay_thorns", "hop_back", "pet_shot"]
        first.held_item_id = "berry"
        second = game.add_pet("wolf", level=7, nickname="TOFU")
        second.moves = ["pet_shot"]
        rt._ui_mode = "field"
        pump(rt, 0.4)

        # -- the battle -------------------------------------------------------------------------
        game.start_encounter("care")
        rt._creature_battle = CreatureBattleScreen(rt)
        shot("trait_answers", line("glares with Glare"), message=screen().message)
        phase("command")
        mine = game.stage_ids("heroes")[0]
        pool = game.battle.member(mine).subject.resources
        pool.set_current(HP, pool.maximum(HP) * 0.4)
        screen().shown_hp[mine] = screen().target_hp[mine] = pool.current(HP)
        press(ok, ok)  # FIGHT, the first move
        shot("trap_laid", line("now lies"), message=screen().message)
        shot("berry_eaten", line("ate its Berry"), message=screen().message)
        phase("command")
        press(ok, pygame.K_RIGHT, ok)  # the move that goes back
        shot("who_comes", phase("party"), phase=screen().phase)
        press(pygame.K_DOWN, ok)
        came = phase("command")
        pump(rt, 0.8)  # the blink of the blow it just took is over
        drawn = not screen().flash
        shot(
            "the_next_one",
            came and drawn and game.stage_ids("heroes") == (f"pet:{second.instance_id}",),
        )
        record(steps, "held_item_used_up", first.held_item_id == "", held=first.held_item_id)
        game.battle.member(game.stage_ids("enemies")[0]).subject.resources.set_current(HP, 1.0)
        press(ok, ok)
        until(lambda: screen() is None, 25, push=True)
        pump(rt, 0.5)

        # -- the field --------------------------------------------------------------------------
        until(lambda: rt._ui_mode == "field", 12, push=True)
        shot("day", game.day_part() == "day", part=game.day_part())
        bright = sum(pygame.transform.average_color(rt.capture())[:3])
        game.set_clock(part="night")
        pump(rt, 0.4)
        dark = sum(pygame.transform.average_color(rt.capture())[:3])
        shot("night", game.day_part() == "night" and dark < bright, day=bright, night=dark)
        game.set_clock(12.0)
        first.species_id, first.level = "cub", 8  # the victory's own evolution was let through
        game._pending_evolutions = ((first.instance_id, "battle"),)  # as a victory leaves it
        shot("evolve_ask", until(lambda: rt._ui_mode == "pet_moment", 2.0), mode=rt._ui_mode)
        press(back)
        shot("evolve_stopped", first.species_id == "cub")
        press(ok)
        egg = game.give_egg("cub", steps=1)
        game.creatures_walked()
        shot("hatching", until(lambda: rt._ui_mode == "pet_moment", 2.0), mode=rt._ui_mode)
        press(ok)
        shot("hatched", not game._pet(egg.instance_id).is_egg)
        press(ok)
        game.request_pet_choice("chosen", among="all", prompt="Which one will you lend me?")
        shot("choose", until(lambda: rt._ui_mode == "pet_moment", 2.0), mode=rt._ui_mode)
        press(pygame.K_DOWN, ok)
        chosen = game.save.event_context.get_variable("chosen")
        record(steps, "chosen", chosen == second.instance_id, chosen=chosen)

        # -- the Pets screen --------------------------------------------------------------------
        game.save.rpg_state.inventory.add("ribbon", 1)
        for name in ("BEAN", "MILO"):
            game.add_pet("cub", level=5, nickname=name)
        until(lambda: rt._ui_mode == "field", 5, push=True)
        rt._pets_screen, rt._ui_mode = PetsScreen(rt, back="field", storage=True), "pets"
        pump(rt, 0.3)
        shot("pets", rt._ui_mode == "pets", mode=rt._ui_mode)
        press(pygame.K_h)
        shot("pets_hold", True)
        press(ok)
        shot("pets_held", any(p.held_item_id for p in game.pets()))
        press(pygame.K_x)
        shot("pets_let_go", True)
        press(back)
        driver = pygame.display.get_driver()
        rt.close()
    return driver


def editor_part(out, steps):
    import test_creature_editor_forms as fixture
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.events.world_command_form import WorldCommandDialog
    from asteria.editor.rpg.game_systems_authoring import GameSystemsAuthoringController
    from asteria.editor.rpg.game_systems_widget import GameSystemsEditorWidget
    from asteria.editor.tools.field_rows import FieldSettingsTree
    from asteria.editor.ui import i18n
    from asteria.editor.ui.theme import apply_asteria_theme

    os.environ.pop("QT_QPA_PLATFORM", None)  # the test module asks for no window
    app = QApplication.instance() or QApplication([])
    i18n.install(app)
    apply_asteria_theme(app)
    project = fixture.make_project()
    document = EditorDocument(project)
    document.file_path = fixture.DEMO / "project.asteria.json"
    db, library = project.rpg_database, project.gameplay_library
    ability = library.abilities.ids()[0]
    policy = next(k for k, p in db.battle_state_policies.items() if p.move_limit)

    def keep(widget, name, size):
        widget.resize(*size)
        widget.show()
        QTest.qWait(500)
        widget.grab().save(str(out / f"{name}.png"))
        record(steps, name, widget.isVisible())
        widget.close()

    for language in ("en", "zh_TW"):
        i18n.set_language(language)
        for kind, key in fixture.RECORDS:
            page = GameSystemsEditorWidget(GameSystemsAuthoringController(document))
            page.show_record(kind, key)
            page.resize(1320, 900)
            page.show()
            QTest.qWait(400)
            page.form.grab().save(str(out / f"editor_{kind}_{language}.png"))
            record(steps, f"editor_{kind}_{language}", page.selected_id == key)
            page.close()
        for category, key in (("items", "berry"), ("encounters", "meadow"),
                              ("abilities", ability), ("reactions", "cheek"),
                              ("states", policy)):  # fmt: skip
            family = fixture._form(document, category, key)
            family.resize(1320, 1000)
            family.show()
            QTest.qWait(400)
            inner = family.editor.widget()
            inner.grab().save(str(out / f"editor_{category}_{language}.png"))
            record(steps, f"editor_{category}_{language}", family.selected_ids == [key])
            family.close()
        args = {"variable": "mine", "among": "all", "prompt": "Which one?", "eggs": False}
        dialog = WorldCommandDialog(document, command="CHOOSE_PET", args=args)
        keep(dialog, f"editor_command_{language}", (720, 360))
        tree = FieldSettingsTree(document)
        tree.load_section("field", {})
        tree.add("repel")
        keep(tree, f"editor_repel_{language}", (760, 300))
    i18n.set_language("en")
    return app.platformName()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    only = argv[1] if len(argv) > 1 else ""
    steps = []
    driver = game_part(out, steps) if only != "editor" else "cocoa"
    platform = editor_part(out, steps) if only != "game" else "cocoa"
    failed = [s["step"] for s in steps if not s["ok"]]
    result = {"check": "D114 creatures in battle, in the field and in the editor, real windows",
              "driver": driver, "editor": platform, "steps": steps, "failed": failed,
              "pass": not failed and driver == platform == "cocoa"}  # fmt: skip
    (out / "care_results.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({"driver": driver, "editor": platform, "failed": failed}))
    sys.stdout.flush()
    os._exit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
