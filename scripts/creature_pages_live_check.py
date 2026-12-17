"""D113 in real windows: the party, bag, summary and species list where a project puts them, the
editor's pages that set them, animated tiles that run back, and a long choice.

    ASTERIA_MUTE=1 .venv/bin/python scripts/creature_pages_live_check.py OUT
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests")]
os.environ.setdefault("ASTERIA_MUTE", "1")

import creature_battle_live_check as single  # noqa: E402

INK, PALE = [40, 60, 48], [226, 232, 200]
PARTY = {
    "places": {
        **{f"slot{n}": [6 + 116 * ((n - 1) // 3), 6 + 40 * ((n - 1) % 3), 112, 36]
           for n in range(1, 7)},
        **{f"icon{n}": [8 + 116 * ((n - 1) // 3), 8 + 40 * ((n - 1) % 3)] for n in range(1, 7)},
        **{f"{w}_{k}": v for w in ("first", "other") for k, v in
           {"name": [38, 4], "level": [38, 20], "bar": [60, 18], "hp_max": [108, 22],
            "hp": [80, 22]}.items()},
    },
}  # fmt: skip
BAG = {
    "places": {"list": [108, 8, 124, 64], "description": [12, 110, 216, 42]},
    "colours": {"list": [INK, PALE], "description": [INK, PALE], "pocket": [INK, PALE]},
}
MENU = {
    "entries": [{"id": k, "label": k.upper(), "screen": k} for k in ("party", "bag", "dex")],
    "summary": {"places": {"info.memo": [96, 90]}, "colours": {"words": [INK, PALE]},
                "memo_rows": 4},
    "dex": {"entry_words_width": 200},
}  # fmt: skip
ABOUT = "It sleeps through storms and wakes at the smell of bread."


def record(steps, name, good, **facts):
    steps.append({"step": name, "ok": bool(good), **facts})
    print(json.dumps(steps[-1], ensure_ascii=False, default=str), flush=True)


def described(project):
    from asteria.rpg.characters.pets import PetSpeciesDefinition

    species = project.rpg_database.pet_species
    species["cub"] = PetSpeciesDefinition.from_data(
        {**species["cub"].to_data(), "description": ABOUT}
    )


def game_pages(out, steps):
    """The start menu's pages opened with keys."""
    import pygame

    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    helper = single._helpers()
    pygame.init()
    with tempfile.TemporaryDirectory() as made:
        project = single._project(Path(made))
        described(project)
        rt = PlayableTestRuntime(
            project, project.game_start.instantiate(project), single.DEMO, width=960, height=640
        )
        rt.open()
        rt.manifest.setdefault("battle", {})["creature_screen"] = {"party": PARTY, "bag": BAG}
        rt.manifest["field"]["creature_menu"] = MENU
        for species, level, name in (("cub", 12, "MOCHI"), ("wolf", 12, "TOFU"),
                                     ("cub", 11, "BEAN")):  # fmt: skip
            rt.game.add_pet(species, level=level, nickname=name)
        rt._ui_mode = "field"
        helper._pump(rt, 0.4)

        def press(*keys):
            for k in keys:
                helper._key(k)
                helper._pump(rt, 0.06)
                helper._key(k, up=True)
                helper._pump(rt, 0.15)

        def shot(name, phase):
            pygame.image.save(rt.capture(), str(out / f"game_{name}.png"))
            screen = rt._creature_menu
            record(steps, name, screen is not None and screen.phase == phase,
                   phase=getattr(screen, "phase", None))  # fmt: skip

        ok, back, down = pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_DOWN
        press(back)
        shot("start", "start")
        press(ok)
        shot("party", "party")
        press(ok, ok)
        shot("summary", "summary")
        while rt._creature_menu is not None and rt._creature_menu.phase != "start":
            press(back)
        press(down, ok)
        shot("bag", "bag")
        press(back, down, ok)
        shot("species_list", "dex")
        press(down, down, ok)
        shot("species", "dex_entry")
        driver = pygame.display.get_driver()
        rt.close()
    return driver


def field_tiles(out, steps):
    """A river whose pictures run back once its switch is on, and twelve options."""
    import pygame
    import small_field as field

    from asteria.events.program import EventInstruction

    options = [{"text": f"Floor {n}", "value": n} for n in range(1, 13)]
    ask = EventInstruction("CHOICE", {"prompt": "Where to?", "choices": options,
                                      "variable_name": "floor"})  # fmt: skip
    with tempfile.TemporaryDirectory() as made:
        rt = field.build(
            Path(made), {"Bank": ["########", "#......#", "#.>>>>~#", "########"]},
            programs={"ask": [ask]}, size=(960, 640), zoom=4.0,
            field={"tile_animations": [{"tag": "river", "play": "backward", "switch": "tide"}]},
        )  # fmt: skip
        view = rt._tile_view
        for tile_id, tile in view.tileset.tiles.items():
            if "river" in tile.tags:
                view._tile_animations[tile_id] = ((2, 3, 4, 5), 250)
        seen = {}
        for name, on in (("forward", False), ("backward", True)):
            rt.game.save.event_context.set_switch("tide", on)
            order = []

            def note(_rt, order=order):
                tile = next(k for k, t in view.tileset.tiles.items() if "river" in t.tags)
                at = view._tile_rect(tile).x // 16
                if not order or order[-1] != at:
                    order.append(at)

            field.run(rt, 1.2, each=note)
            seen[name] = order
            pygame.image.save(rt.capture(), str(out / f"field_river_{name}.png"))

        def way(order, step):
            return len(order) > 3 and all(
                (b - a) % 4 == step % 4 for a, b in zip(order, order[1:], strict=False)
            )

        record(steps, "river", way(seen["forward"], 1) and way(seen["backward"], -1), **seen)
        rt.game.events.start("ask")
        field.run(rt, 0.2)
        pygame.image.save(rt.capture(), str(out / "field_choice_1.png"))
        for _ in range(10):
            field.tap(rt, "down")
        field.run(rt, 0.1)
        pygame.image.save(rt.capture(), str(out / "field_choice_2.png"))
        field.tap(rt, "ok")
        field.run(rt, 0.1)
        picked = rt.game.save.event_context.get_variable("floor")
        record(steps, "choice", picked == 11, picked=picked)
        rt.close()


def editor_pages(out, steps):
    """The editor's own windows, in both languages."""
    import small_field as field
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from asteria.editor.assets.resource_resolver import resolve_project_resources
    from asteria.editor.menus.creature_screens_dialog import ROW_TEMPLATES, CreatureScreensDialog
    from asteria.editor.project.model import EditorDocument
    from asteria.editor.project.storage import load_document
    from asteria.editor.tools.game_folder_settings_dialog import GameFolderSettingsDialog
    from asteria.editor.ui import i18n
    from asteria.presentation.screens.creature import CreatureScreenSettings
    from asteria.runtime.menus.preview import MenuPreview

    app = QApplication.instance() or QApplication([])
    i18n.install(app)
    with tempfile.TemporaryDirectory() as made:
        made = Path(made)
        field.build(made / "small", {"Hall": ["#####", "#.>~#", "#####"]}).close()
        small = EditorDocument()
        load_document(small, made / "small" / "project.asteria.json")
        resolve_project_resources(small)
        project = single._project(made)
        described(project)
        document = EditorDocument()
        document.project = project
        preview = MenuPreview(project, single.DEMO)

        def render(screen_id, settings, sides=1, show="command"):
            from PySide6.QtGui import QImage, QPixmap

            surface = preview.render_creature(screen_id, settings, sides, show)
            if surface is None:
                return None
            data, (w, h) = preview.runtime.pg.image.tobytes(surface, "RGBA"), surface.get_size()
            return QPixmap.fromImage(QImage(data, w, h, w * 4, QImage.Format_RGBA8888).copy())

        current = {
            "battle.creature_screen": CreatureScreenSettings(
                "battle.creature_screen",
                {"party": PARTY, "bag": BAG, "backgrounds": [ROW_TEMPLATES["backgrounds"]]},
            ),
            "field.creature_menu": CreatureScreenSettings("field.creature_menu", MENU),
        }
        places = (
            ("battle.creature_screen", ("backgrounds", 0, "weather"), "command"),
            ("field.creature_menu", ("entries", 0, "screen"), "start"),
            ("battle.creature_screen", ("party", "places", "slot4"), "party"),
            ("battle.creature_screen", ("bag", "places", "list"), "bag"),
            ("field.creature_menu", ("summary", "places", "info.memo"), "summary1"),
            ("field.creature_menu", ("summary", "places", "skills.exp"), "summary2"),
            ("field.creature_menu", ("card", "places", "name"), "card"),
            ("field.creature_menu", ("dex", "colours", "words"), "dex"),
        )
        for language in ("en", "zh_TW"):
            i18n.set_language(language)
            dialog = GameFolderSettingsDialog(small, made / "small")
            names = [dialog.list.item(i).text() for i in range(dialog.list.count())]
            dialog.list.setCurrentRow(next(i for i, n in enumerate(names) if "field" in n))
            dialog.tree.add("tile_animations")
            dialog.show()
            QTest.qWait(500)
            dialog.grab().save(str(out / f"editor_tiles_{language}.png"))
            row = dialog.tree.fields.get(("tile_animations", 0, "play"))
            record(steps, f"editor_tiles_{language}", row is not None and dialog.isVisible())
            dialog.close()
            dialog = CreatureScreensDialog(document, current, render=render)
            dialog.show()
            for screen_id, path, moment in places:
                keys = [dialog.screens.item(i).data(0x0100) for i in range(dialog.screens.count())]
                dialog.screens.setCurrentRow(keys.index(screen_id))
                dialog.tree.setCurrentItem(dialog.tree.item_of(path))
                QTest.qWait(500)
                name = f"editor_{moment}_{language}"
                dialog.grab().save(str(out / f"{name}.png"))
                drawn = not dialog.drawn.isNull()
                record(steps, name, drawn and dialog.moment == moment, moment=dialog.moment,
                       status=dialog.status.text())  # fmt: skip
            dialog.close()
        i18n.set_language("en")
        preview.close()
    return app.platformName()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    steps = []
    driver = game_pages(out, steps)
    field_tiles(out, steps)
    platform = editor_pages(out, steps)
    failed = [s["step"] for s in steps if not s["ok"]]
    result = {"check": "D113 pages, tiles and their editor settings in real windows",
              "driver": driver, "editor": platform, "steps": steps, "failed": failed,
              "pass": not failed and driver == platform == "cocoa"}  # fmt: skip
    (out / "pages_results.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({"driver": driver, "editor": platform, "failed": failed}))
    sys.stdout.flush()
    os._exit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
