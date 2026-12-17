"""Real-window check of the creature battle with several a side (D113).

    python scripts/creature_doubles_live_check.py OUTPUT_DIR

Opens the Full Verification demo in a real (Cocoa) window with the trial creatures laid over it
in memory and plays, with real frames and key presses: two against two (a command for each,
going back, aiming, a move on everyone around, a ball refused while two stand there, a fall and
the next one in), a guest beside the player, a foe that uses an item and one that is called
back, a foe that changes at half health and a battle that ends by itself, and the same screen
mirrored with its words, windows and balls moved. The creatures are moving strips (CC0 Foozle
critters from ``asset_library/``, written to OUTPUT_DIR/art). Every step is saved as
``doubles_<step>.png``; ``doubles_results.json`` lists what each showed.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

import creature_battle_live_check as single  # noqa: E402 - the one-on-one check's helpers

HP = single.HP
MIRRORED = {
    "foe_at": [64, 66],
    "mine_at": [176, 66],
    "foe_box": [126, 6],
    "foe_name": [134, 7],
    "foe_level": [220, 7],
    "foe_hp": [166, 23],
    "mine_box": [8, 4],
    "mine_name": [22, 5],
    "mine_level": [108, 5],
    "mine_hp": [56, 21],
    "mine_hp_text": [104, 26],
    "exp": [40, 38],
    "ball_from_mine": [214, 70],
    "ball_from_foe": [20, 40],
    "throw_from": [204, 80],
    "message1_at": [10, 121],
    "message2_at": [10, 137],
    "commands_box": [100, 112],
    "command1_at": [114, 121],
    "command2_at": [180, 121],
    "command3_at": [114, 137],
    "command4_at": [180, 137],
    "move1_at": [14, 121],
    "move2_at": [92, 121],
    "move3_at": [14, 137],
    "move4_at": [92, 137],
    "move_info_box": [150, 112],
    "pp_at": [156, 121],
    "type_at": [156, 137],
}


def _strips(out):
    """Each stand-in's whole idle sheet cut to the creature, all frames side by side, and the
    ``strips`` rows that play them (the back is the front turned round)."""
    import pygame

    art, rows = out / "art", []
    art.mkdir(parents=True, exist_ok=True)
    for species, (relative, faces_left) in single.STAND_INS.items():
        sheet = pygame.image.load(str(single.FOOZLE / relative))
        tall = sheet.get_height()
        wide = 64 if species == "cub" else tall  # (the mouse's frames are wider than tall)
        count = sheet.get_width() // wide
        frames = [sheet.subsurface((i * wide, 0, wide, tall)) for i in range(count)]
        box = frames[0].get_bounding_rect().unionall([f.get_bounding_rect() for f in frames])
        strip = pygame.Surface((box.width * count, box.height), pygame.SRCALPHA)
        for i, frame in enumerate(frames):
            strip.blit(frame.subsurface(box), (i * box.width, 0))
        pygame.image.save(strip, str(art / f"{species}.png"))
        scale = max(1, 56 // max(box.width, box.height))
        for side in ("front", "back"):
            rows.append({"species": species, "side": side, "frames": count, "seconds": 0.12,
                         "scale": scale, "flip": (side == "front") != faces_left})  # fmt: skip
    return art, rows


def _back(art):
    """The player seen from behind: three plain frames of a figure (no art is shipped for it)."""
    import pygame

    sheet = pygame.Surface((64, 192), pygame.SRCALPHA)
    for i in range(3):
        top = i * 64
        pygame.draw.circle(sheet, (96, 64, 48), (32, top + 18), 11)
        pygame.draw.rect(sheet, (72, 104, 168), (20, top + 28, 24, 34), border_radius=6)
        pygame.draw.line(sheet, (72, 104, 168), (42, top + 34), (52, top + 44 - i * 16), 6)
    pygame.image.save(sheet, str(art / "player_back.png"))
    return str(art / "player_back.png")


def _encounters(project):
    from creature_stage import add_move

    from asteria.rpg.battle.scheduler import BattleSchedulerDefinition
    from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
    from asteria.rpg.enemies.encounter_parts import EncounterItem, EncounterPhase

    schedulers = project.rpg_database.battle_schedulers
    default = next(iter(schedulers))  # a round goes by speed
    schedulers[default] = BattleSchedulerDefinition(default, mode="speed_ordered")
    add_move(project, "quake", aims="around", maximum_targets=6, spread_power=0.5)
    db = project.rpg_database

    def foe(species, level=6, **fields):
        fields.setdefault("moves", ("pet_shot",))
        return EncounterMember(pet_species_id=species, level=level, **fields)

    for encounter in (
        EncounterDefinition(
            "two_wild", members=[foe("cub"), foe("wolf"), foe("cub", reserve=True)],
            hero_slots=2, foe_slots=2,
        ),
        EncounterDefinition(
            "three_wild", members=[foe("cub"), foe("wolf"), foe("cub")],
            hero_slots=3, foe_slots=3,
        ),
        EncounterDefinition(
            "with_guest", members=[foe("wolf"), foe("cub")], hero_slots=2, foe_slots=2,
            guests=[foe("titan", 8, nickname="Boulder")], guest_name="Ranger Oda",
        ),
        EncounterDefinition(
            "thinking", members=[foe("wolf"), foe("cub", reserve=True)],
            foe_items=[EncounterItem("pet_salve", count=1, below=0.5)],
            tags=("move_ai.switch_hurt", "no_capture"),
        ),
        EncounterDefinition(
            "turning", members=[foe("cub", 8)],
            battle_phases=[
                EncounterPhase("half", below=0.5, hold=True, pet_species_id="titan", heal=0.5,
                               lines=("The ground shakes...", "{name} is growing!")),
                EncounterPhase("gives_up", from_round=3, ending="won",
                               lines=("{name} has had enough and lies down.",)),
            ],
        ),
    ):  # fmt: skip
        db.encounters.pop(encounter.encounter_id, None)
        db.add_encounter(encounter)
    assert db.reference_errors() == []


def _salve(project):
    """An item that gives health back, for the foe to use."""
    from asteria.gameplay import Effect
    from asteria.rpg.items.definitions import ItemDefinition

    heal = {
        "schema": "asteria.effect",
        "version": 1,
        "effect_id": "pet_salve.use",
        "operations": [{"kind": "resource_delta", "target": HP, "value": 40.0}],
        "required_tags": [],
        "blocked_tags": [],
    }
    project.rpg_database.add_item(
        ItemDefinition("pet_salve", "Salve", use_effects=(Effect.from_data(heal),))
    )


def encounter_form(out, project):
    """The editor's encounter form with guests, a foe's item and a turning point, in both
    languages; returns ``(platform, results)``."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.records.form import RecordForm
    from asteria.editor.records.hub import with_optional_fields
    from asteria.editor.ui import i18n

    app = QApplication.instance() or QApplication([])
    i18n.install(app)
    results = []
    encounter = project.rpg_database.encounters["turning"]
    for language in ("en", "zh_TW"):
        i18n.set_language(language)
        form = RecordForm(document=EditorDocument(project))
        data = with_optional_fields(encounter.to_data(), encounter)
        form.set_record(data, "Turning", category="encounters")
        for part in ("guests", "foe_items"):
            form.add_entry((part,))
        form.resize(900, 1500)
        form.show()
        QTest.qWait(600)
        form.grab().save(str(out / f"editor_encounter_{language}.png"))
        held = form.record()
        ok = len(held["guests"]) == len(held["foe_items"]) == 1 and form.isVisible()
        results.append({"step": f"editor_encounter_{language}", "ok": ok})
        form.close()
    i18n.set_language("en")
    return app.platformName(), results


def main(argv=None):  # noqa: C901 - one long play-through
    import pygame

    from asteria.runtime.creature.battle import CreatureBattleScreen
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    helper = single._helpers()
    pump, key = helper._pump, helper._key
    pygame.init()
    art, strips = _strips(out)
    project = single._project(art)
    _salve(project)
    _encounters(project)
    runtime = PlayableTestRuntime(
        project, project.game_start.instantiate(project), single.DEMO, width=960, height=640
    )
    runtime.open()
    runtime.manifest.setdefault("battle", {})["style"] = "creature"
    settings = runtime.manifest["battle"]["creature_screen"] = {
        "front": str(art / "{species}.png"),
        "back": str(art / "{species}.png"),
        "player_back": _back(art),
        "strips": strips,
    }
    driver = pygame.display.get_driver()
    game, steps, failed = runtime.game, [], []
    said = []  # every line told since the last picture
    looking = []  # words a line is waited for with: such a line stays until a key
    for species, level, name in (("cub", 12, "MOCHI"), ("wolf", 12, "TOFU"), ("cub", 11, "BEAN")):
        pet = game.add_pet(species, level=level, nickname=name)
        pet.moves = ["pet_shot", "quake"]
    game.save.rpg_state.inventory.add("pet_ball", 5)
    runtime._ui_mode = "title"
    pump(runtime, 0.3)
    key(pygame.K_n)
    pump(runtime, 0.1)
    key(pygame.K_n, up=True)
    pump(runtime, 0.4)

    def screen():
        return runtime._creature_battle

    def shot(name, good=True, **facts):
        pygame.image.save(runtime.capture(), str(out / f"doubles_{name}.png"))
        current = screen()
        entry = {"step": name, "ok": bool(good), **facts, "read": list(said)}
        said.clear()
        if current is not None:
            entry.update(phase=current.phase, message=current.message)
        steps.append(entry)
        if not good:
            failed.append(name)
        print(json.dumps(entry, ensure_ascii=False, default=str), flush=True)

    def press(*keys):
        for k in keys:
            key(k)
            pump(runtime, 0.05)
            key(k, up=True)
            pump(runtime, 0.1)

    def typed():
        s = screen()
        return (s is not None and s.step is not None and s.step.kind == "text"
                and s.shown_chars >= len(s.message))  # fmt: skip

    def story(*fragments, phase=None, seconds=40.0):
        """Read on until a line holds one of ``fragments`` or the menu ``phase`` opens."""
        looking[:] = fragments
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline:
            s = screen()
            if s is None:
                return "closed"
            if phase is not None and s.phase == phase and not s.steps:
                return phase
            if typed():
                found = next((f for f in fragments if f in s.message.replace("\n", " ")), None)
                if found:
                    return found
                press(pygame.K_RETURN)
            elif s.phase == "party" and phase != "party":
                return "party"
            else:
                pump(runtime, 0.05)
        return None

    def battle(encounter_id, **more):
        runtime.manifest["battle"]["creature_screen"] = {**settings, **more}
        game.heal_pets()
        game.start_encounter(encounter_id, opening="normal")  # (no side sits the first round out)
        runtime._creature_battle = s = CreatureBattleScreen(runtime)
        begin = s._begin

        def noted(step):
            if step.kind == "text":
                line = step.text.replace("\n", " ")
                said.append(line)
                step.wait = step.wait or any(f in line for f in looking)
            begin(step)

        s._begin = noted
        pump(runtime, 0.2)

    def leave():
        game.mode, game.battle, runtime._creature_battle = "field", None, None
        pump(runtime, 0.2)

    def set_health(member, value):
        game.battle.member(member).subject.resources.set_current(HP, float(value))
        screen().shown_hp[member] = screen().target_hp[member] = float(value)

    def sturdy():
        for member in game.battle.members:
            pool = game.battle.member(member).subject.resources
            pool.get(HP).set_maximum(160.0)
            set_health(member, 160.0)
            screen().max_hp[member] = 160.0

    up, left, right = pygame.K_UP, pygame.K_LEFT, pygame.K_RIGHT
    ok, back = pygame.K_RETURN, pygame.K_ESCAPE

    # -- two against two ------------------------------------------------------------------------
    battle("two_wild")
    story("appeared")
    shot("01_two_appeared", "and" in screen().message)
    story(phase="command")
    sturdy()
    first = screen()._actor()
    shot("02_first_command", "MOCHI" in screen().message)
    press(ok, up, left, ok)
    shot("03_aim_first", screen().phase == "target")
    press(right)
    shot("04_aim_second", screen().phase == "target")
    press(ok)
    shot("05_second_command", screen()._actor() != first and "TOFU" in screen().message)
    press(back)
    shot("06_back_to_first", screen()._actor() == first)
    foes = game.stage_ids("enemies")
    set_health(foes[0], 1)
    press(ok, up, left, ok, ok)  # the first: a shot at the first foe, about to fall
    press(ok, up, left, right, ok)  # the second: the move on everyone around
    told = story("fainted")
    shot("07_one_fell", told == "fainted")
    told = story("Quake")
    shot("08_everyone_around", told == "Quake")
    told = story(phase="command")
    now = game.stage_ids("enemies")
    shot("09_the_next_is_in", told == "command" and len(now) == 2 and now != foes)
    press(up, left, right, ok, right)
    shot("10_bag")
    press(ok)
    told = story("at", "can't", phase="command", seconds=5)
    shot("11_two_stand_there", game.battle is not None)
    leave()

    # -- a guest --------------------------------------------------------------------------------
    battle("with_guest")
    told = story("Ranger Oda")
    shot("12_guest_comes", told == "Ranger Oda")
    story(phase="command")
    sturdy()
    guest = next(m for m in game.stage_places("heroes") if game.is_guest(m))
    shot("13_guest_stands", guest is not None)
    press(ok, up, left, ok, ok)
    told = story("Boulder used")
    shot("14_guest_plays_itself", told == "Boulder used")
    leave()

    # -- a foe that thinks ----------------------------------------------------------------------
    battle("thinking")
    story(phase="command")
    sturdy()
    set_health(game.stage_ids("enemies")[0], 60)
    press(ok, up, left, ok)
    told = story("Salve")
    shot("15_foe_uses_an_item", told == "Salve")
    story(phase="command")
    foe = game.stage_ids("enemies")[0]
    set_health(foe, 4)
    press(ok, up, left, ok)
    told = story("sent out", "withdrew", "come back", phase="command")
    shot("16_foe_is_called_back", told not in (None, "command"), reached=told)
    story(phase="command")
    shot("17_another_stands_there", game.stage_ids("enemies")[0] != foe)
    leave()

    # -- a foe that changes ---------------------------------------------------------------------
    battle("turning")
    story(phase="command")
    set_health(game.stage_ids("enemies")[0], 13)
    game.battle.member(game.stage_ids("heroes")[0]).subject.stats.set("speed", 999.0)
    press(ok, up, left, ok)
    told = story("ground shakes", phase="command")
    shot("18_turning_point", told == "ground shakes")
    story(phase="command")
    shot("19_new_form", screen()._species_key(game.stage_ids("enemies")[0]) == "titan")
    told = "command"
    for _ in range(4):
        press(up, left, ok, up, left, ok)
        told = story("had enough", phase="command")
        if told != "command":
            break
    shot("20_ends_by_itself", told == "had enough")
    for _ in range(40):
        if screen() is None:
            break
        press(ok)
    shot("21_back_on_the_field", screen() is None and game.battle is None)

    # -- mirrored, with everything moved --------------------------------------------------------
    trainers = {"trainer_youngster": {"title": "GUARD", "name": "MO", "sprite": "youngster"}}
    battle("trainer_youngster", layout=MIRRORED, trainers=trainers)
    until = time.perf_counter() + 20
    while screen()._progress("trainer_out") is None and time.perf_counter() < until:
        press(ok) if typed() else pump(runtime, 0.03)
    pump(runtime, 0.12)
    shot("22_trainer_leaves_left", 0 < (screen()._progress("trainer_out") or 0) <= 1)
    while screen()._progress("back_out") is None and time.perf_counter() < until:
        press(ok) if typed() else pump(runtime, 0.03)
    while (screen()._progress("back_out") or 0) < 0.75 and time.perf_counter() < until:
        pump(runtime, 0.02)
    shot("23_player_leaves_right", (screen()._progress("back_out") or 0) >= 0.75)
    while screen().ball is None and time.perf_counter() < until:
        pump(runtime, 0.02)
    shot("24_ball_from_the_right", screen().ball is not None)
    story(phase="command")
    shot("25_mirrored_commands")
    spots = screen()._pointer_spots()
    scale, (sw, sh) = 4, runtime.screen.get_size()
    x, y, w, h = spots[3][0]
    at = ((sw - 960) // 2 + (x + w // 2) * scale, (sh - 640) // 2 + (y + h // 2) * scale)
    pygame.event.post(
        pygame.event.Event(pygame.MOUSEMOTION, pos=at, rel=(1, 1), buttons=(0, 0, 0))
    )
    pump(runtime, 0.2)
    shot("26_mouse_on_run", screen().cursor == 3, cursor=screen().cursor)
    press(up, left, ok)
    shot("27_mirrored_moves", screen().phase == "fight")
    leave()

    # -- three against three --------------------------------------------------------------------
    battle("three_wild")
    story(phase="command")
    sturdy()
    places = [len([m for m in game.stage_places(s) if m]) for s in ("heroes", "enemies")]
    shot("28_three_a_side", places == [3, 3], places=places)
    press(ok, up, left, ok)
    shot("29_aim_among_three", screen().phase == "target")
    press(right, right, ok)
    press(ok, up, left, ok, ok)
    shot("30_third_command", "BEAN" in screen().message)
    leave()
    runtime.close()
    platform, forms = encounter_form(out, project)
    steps += forms
    failed += [s["step"] for s in forms if not s["ok"]]

    result = {
        "check": "D113 several creatures a side in a real window",
        "driver": driver,
        "editor": platform,
        "steps": steps,
        "failed": failed,
        "pass": not failed and driver == platform == "cocoa",
    }
    (out / "doubles_results.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({"driver": driver, "steps": len(steps), "failed": failed}))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    for name in ("SDL_VIDEODRIVER", "SDL_AUDIODRIVER", "QT_QPA_PLATFORM"):
        os.environ.pop(name, None)
    raise SystemExit(main())
