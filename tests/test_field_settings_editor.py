"""The field features in the editor: Game Folder Settings ▸ Field adds whole rows for sliding
floors, currents, fishing, rides and tile actions; the World Command form builds a lift's floors;
the lift's words are in the Translations page."""

import json

import pytest
import small_field as field

from asteria.events import EventProgram
from asteria.events.program import EventInstruction

ROWS = ["......", ".i>~..", "......"]


@pytest.fixture
def document(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.assets.resource_resolver import resolve_project_resources
    from asteria.editor.project.storage import load_document
    from asteria.rpg import ItemDefinition

    QApplication.instance() or QApplication([])

    def more(project):
        project.rpg_database.items["carp"] = ItemDefinition("carp", "Silver Carp")

    programs = {"tide": [EventInstruction("SET_SWITCH", {"name": "high_tide", "value": True})]}
    field.build(tmp_path, {"Hall": ROWS, "Attic": ROWS}, programs=programs, change=more)
    document = EditorDocument()
    load_document(document, tmp_path / "project.asteria.json")
    resolve_project_resources(document)
    return document


@pytest.fixture
def dialog(document, tmp_path):
    from asteria.editor.tools.game_folder_settings_dialog import GameFolderSettingsDialog

    dialog = GameFolderSettingsDialog(document, tmp_path)
    names = [dialog.list.item(i).text() for i in range(dialog.list.count())]
    dialog.list.setCurrentRow(next(i for i, n in enumerate(names) if "field" in n))
    return dialog


def saved(tmp_path):
    return json.loads((tmp_path / "playable_test_manifest.json").read_text())["field"]


def test_added_rows_start_on_the_tiles_that_say_so_and_write_only_what_was_set(dialog, tmp_path):
    tree = dialog.tree
    for table in ("slides", "currents", "fishing", "rides", "tile_actions"):
        tree.add(table)
    assert tree.fields[("slides", 0, "tag")].currentText() == "ice"
    assert tree.fields[("currents", 0, "tag")].currentText() == "river"
    tree.fields[("currents", 0, "reverse_switch")].setCurrentText("high_tide")
    tree.fields[("slides", 0, "speed")].setValue(120)
    tree.fields[("fishing", 0, "catches", 0, "item")].setCurrentText("carp")
    tree.fields[("fishing", 0, "scenes")].menu().actions()[0].setChecked(True)
    dialog._accept()
    now = saved(tmp_path)
    assert now["slides"] == [{"tag": "ice", "speed": 120.0}]
    assert now["currents"] == [{"tag": "river", "reverse_switch": "high_tide"}]
    assert now["fishing"] == [
        {"tag": "water", "scenes": ["Hall"], "catches": [{"item": "carp"}]}
    ]  # fmt: skip
    assert now["rides"] == [{"variable": "ride", "value": 1, "tag": "water"}]
    assert now["tile_actions"] == [{}]


def test_the_choices_are_the_projects_own(dialog):
    tree = dialog.tree
    tree.add("currents")

    def offered(path):
        box = tree.fields[path]
        return {box.itemData(i) for i in range(box.count())}

    assert {"river", "ice", "water", "river_right"} <= offered(("currents", 0, "tag"))
    assert {"up", "down", "left", "right", ""} == offered(("currents", 0, "way"))
    assert "high_tide" in offered(("currents", 0, "reverse_switch"))
    assert "fish" in offered(("currents", 0, "clip"))
    tree.add("fishing")
    assert "carp" in offered(("fishing", 0, "catches", 0, "item"))
    item = tree.item_of(("fishing", 0, "catches", 0))
    assert item.text(0) == "#1  Nothing Bites"
    tree.fields[("fishing", 0, "catches", 0, "item")].setCurrentText("carp")
    assert item.text(0) == "#1  Silver Carp"


def test_a_second_row_is_whole_too_and_depends_are_kept(dialog, tmp_path):
    tree = dialog.tree
    tree.add("slides")
    tree._add_row(("slides",))
    tree.fields[("slides", 1, "variable")].setCurrentText("boat")
    dialog._accept()
    assert saved(tmp_path)["slides"] == [{"tag": "ice"}, {"tag": "ice", "variable": "boat",
                                                          "value": 0}]  # fmt: skip


def test_rows_written_by_hand_stay_as_they_were(document, tmp_path):
    from asteria.editor.tools.field_rows import with_defaults, without_defaults

    written = {
        "slides": [{"speed": 0, "tag": "ice", "note": "mine"}, {"tag": "oil", "scenes": []}],
        "rides": [{"variable": "boat", "value": "", "tag": "water"}],
        "tile_actions": [{"tag": "x", "program": "p", "unless": "v", "unless_value": 0}],
        "fishing": [{"tag": "water", "catches": [{"item": "carp", "weight": 1}]}],
        "walk_speed": 60,
    }
    shown = with_defaults(written)
    assert without_defaults(shown, written) == written
    shown["slides"][0]["speed"] = 90.0
    now = without_defaults(shown, written)
    assert now["slides"] == [{"speed": 90.0, "tag": "ice", "note": "mine"}, written["slides"][1]]
    assert now["fishing"] == written["fishing"]


def test_every_option_the_engine_reads_is_in_the_row(document):
    """The module descriptions name every option; the editor lists the same ones."""
    import re

    from asteria.editor.tools.field_rows import CATCHES, HELP, LABELS, TABLES, TITLES
    from asteria.runtime.field import fishing, forced_movement, tile_rows

    own = {"field", "FISH", "rpg"}
    listed = set(TABLES["slides"]) | set(TABLES["currents"]) | set(TABLES["fishing"])
    listed |= set(TABLES[CATCHES])
    for module in (forced_movement, tile_rows, fishing):
        for name in re.findall(r"^\*\s+``(\w+)``", module.__doc__, re.M):
            assert name in listed | own, name
    for table, row in TABLES.items():
        for key in row:
            assert key in LABELS or key in TITLES, (table, key)
    assert set(HELP) <= {key for row in TABLES.values() for key in row}


# -- the lift -------------------------------------------------------------------------------------
def test_a_lift_is_built_by_clicking(document):
    from asteria.editor.events.world_command_form import WorldCommandForm

    form = WorldCommandForm(document, command="LIFT")
    assert form.missing() == ["Floors"]
    floors = form.fields["floors"]
    floors.add.click()
    floors.add.click()
    floors.rows[0].set_place((field.scene_id("Hall"), 24, 24))
    floors.rows[1].label.setText("Attic")
    floors.rows[1].label.textEdited.emit("Attic")
    floors.rows[1].open_once.setCurrentText("high_tide")
    assert floors.rows[0].place.text() == "Hall  (24, 24)"
    floors.rows[1].up.click()
    form.fields["duration"].set_value(2)
    form.fields["fade"].setCurrentText("yes")
    assert form.missing() == []
    assert form.result_args() == {
        "floors": [
            {"label": "Attic", "switch": "high_tide"},
            {"label": "1F", "scene_id": field.scene_id("Hall"), "x": 24, "y": 24},
        ],
        "duration": 2,
        "fade": True,
    }
    floors.rows[0].remove.click()
    assert [f["label"] for f in form.result_args()["floors"]] == ["1F"]


def test_a_lift_opens_with_what_it_holds_and_loses_nothing(document):
    from asteria.editor.events.world_command_form import WorldCommandForm

    args = {
        "floors": [{"label": "Roof", "label_key": "dlg.r", "value": "top", "mine": 3,
                    "unless_switch": "fire", "facing": "up"}],
        "prompt": "Where to?", "prompt_key": "dlg.p", "variable": "floor", "sound": "hum",
        "cancel": False, "fade": False, "intensity": 2.5,
    }  # fmt: skip
    form = WorldCommandForm(document, command="LIFT", args=args)
    assert form.result_args() == args and form.other.text() == ""
    form.fields["prompt"].setText("Which way?")
    row = form.fields["floors"].rows[0]
    row.label.textEdited.emit("Sky")
    now = form.result_args()
    assert "prompt_key" not in now and "label_key" not in now["floors"][0]  # new words


def test_the_place_is_the_middle_of_the_tile_clicked(document):
    from asteria.editor.events.lift_floors import LiftPlaceDialog

    dialog = LiftPlaceDialog(document)
    dialog.scene_box.setCurrentText(field.scene_id("Attic"))
    dialog.canvas.picked.emit(20, 37)
    assert dialog.place() == (field.scene_id("Attic"), 24, 40) and not dialog.warning.text()
    dialog.canvas.picked.emit(24, 8)  # right under the map's edge: a cell is all that counts
    assert not dialog.warning.text()
    dialog.canvas.picked.emit(50, 20)  # on the deep water
    assert dialog.warning.text()
    dialog.scene_box.setCurrentText(field.scene_id("Hall"))
    from PySide6.QtWidgets import QDialogButtonBox

    assert not dialog.buttons.button(QDialogButtonBox.Ok).isEnabled()  # a place there first
    dialog._without()
    assert dialog.place() is None


def test_a_lifts_words_are_translated_like_any_line(document):
    from asteria.editor.project.data_translation import data_groups, keyed_programs

    project = document.project
    args = {"floors": [{"label": "Lobby"}, {"label": "Roof"}], "prompt": "Up or down?"}
    program = EventProgram((field.world("LIFT", **args), EventInstruction("END")), name="ride")
    project.event_programs.register("ride", program)
    changed = {key: new for key, new, _old in keyed_programs(project)}
    keyed = changed["ride"].instructions[0].args["args"]
    assert keyed["prompt_key"] == "dlg.ride.0.prompt"
    assert [f["label_key"] for f in keyed["floors"]] == ["dlg.ride.0.1", "dlg.ride.0.2"]
    project.event_programs.replace("ride", changed["ride"])
    rows = dict(kv for _title, group in data_groups(project) for kv in group)
    assert rows["dlg.ride.0.1"] == "Lobby" and rows["dlg.ride.0.prompt"] == "Up or down?"
    assert "ride" not in {key for key, *_ in keyed_programs(project)}


def test_the_new_words_have_chinese():
    from asteria.editor.events.world_command_form import argument_label, command_words
    from asteria.editor.tools import field_rows as rows
    from asteria.editor.ui import i18n
    from asteria.runtime.session.world_commands import WORLD_COMMAND_ARGUMENTS

    said = {command_words("LIFT"), command_words("FISH")}
    said |= {argument_label(k) for k in WORLD_COMMAND_ARGUMENTS["LIFT"] if k != "prompt_key"}
    for table in (rows.TITLES, rows.LABELS, rows.LABELS_IN, rows.HELP, rows.HELP_IN):
        said |= set(table.values())
    for pairs, none in rows.CHOICES.values():
        said |= {word for _value, word in pairs} | ({none} if none else set())
    said |= {name for _key, name in (*rows.ADD, *rows.KEYS)}
    said |= {name for more in rows.KEYS_MORE.values() for _key, name in more}
    said |= {"+ Add", "Nothing Bites", "Every Scene", "Any Tile", "+ Add Floor", "Label",
             "Comes Out At", "Open Once", "Closed Once", "Remembered As", "As They Were",
             "Always", "Never", "Choose…", "No Place"}  # fmt: skip
    missing = sorted(word for word in said if i18n.translate(word, "zh_TW") == word)
    assert missing == []
