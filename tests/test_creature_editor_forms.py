"""The editor's side of the creature systems (D114): every setting has a field, what a field
shows is what is saved, values are picked in words, and every word has its Chinese."""

import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from asteria.gameplay.abilities import AbilityDefinition  # noqa: E402
from asteria.rpg.battle.capture import CaptureRule  # noqa: E402
from asteria.rpg.battle.reactions import ReactionDefinition  # noqa: E402
from asteria.rpg.battle.states import BattleStatePolicy  # noqa: E402
from asteria.rpg.characters.abilities import PassiveDefinition  # noqa: E402
from asteria.rpg.characters.pets import (  # noqa: E402
    PetEvolution,
    PetRules,
    PetSpeciesDefinition,
)
from asteria.rpg.enemies.definitions import (  # noqa: E402
    EncounterDefinition,
    EncounterMember,
)
from asteria.rpg.items.definitions import ItemDefinition  # noqa: E402
from asteria.rpg.world.clock import ClockRules, DayPart  # noqa: E402
from asteria.rpg.world.map_rules import AreaRule, MapRuleSet  # noqa: E402

DEMO = Path(__file__).resolve().parents[1] / "reference_projects" / "full_verification_demo"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def make_project():
    """The demo with one of everything a creature game adds."""
    from asteria.project import Project
    from asteria.runtime.component_registry import default_component_registry

    project = Project.load_json(DEMO / "project.asteria.json", default_component_registry())
    db, library = project.rpg_database, project.gameplay_library
    skills, states = library.abilities.ids(), sorted(library.states._definitions)
    scenes = [s.id for s in project.scenes()]
    stats = list(db.stat_definitions)
    db.passives["keen_eye"] = PassiveDefinition("keen_eye", "Keen Eye")
    db.items["berry"] = ItemDefinition(
        "berry",
        "Berry",
        held_passive_id="keen_eye",
        raises_levels=1,
        raises_affinity=-3.0,
        trains_effort={stats[0]: 10},
        restores_uses=-1,
        revives_share=0.5,
    )
    db.pet_species["moth"] = PetSpeciesDefinition("moth", "Moth")
    db.pet_species["grub"] = PetSpeciesDefinition(
        "grub",
        "Grub",
        exp_curve={"table": [0, 15, 52, 122.5]},
        evolutions=[
            PetEvolution(
                "moth",
                min_level=7,
                held_item_id="berry",
                consume_held=False,
                move_id=skills[0],
                gender="female",
                switch="cave.lit",
                day_part="night",
                party_species_id="moth",
                condition='self.level > 3 and self.gene("iv.x") >= 2',
                moment="trade",
                weight=2.5,
            )
        ],
        gender="mixed",
        female_share=0.25,
        traits=["keen_eye"],
        effort_yield={stats[0]: 2},
        wild_items=[{"item_id": "berry", "chance": 0.05}],
        variant_visual_profile_id="enemy.a",
        variant_back_visual_profile_id="enemy.b",
        breeding_groups=["bug", "field"],
        egg_species_id="moth",
        hatch_steps=900,
        egg_moves=[skills[1]],
    )
    db.pet_rules.clear()
    db.pet_rules["main"] = PetRules(
        "main",
        evolution_asks=True,
        variant_chance=0.01,
        effort_gene="ev",
        effort_per_stat=255,
        effort_total=510,
        affinity_level_up=3.0,
        affinity_fainted=-1.0,
        affinity_steps=128,
        exp_trainer_scale=1.5,
        exp_outsider_scale=1.7,
        exp_share_tag="exp.share",
        exp_fainted=False,
        exp_per_foe=True,
        obedience=[{"switch": "badge.one", "level": 30}],
        obey_outsiders_only=False,
        disobey_chance=0.25,
        step_states=[{"state_id": states[0], "steps": 4, "amount": 2.0, "can_faint": False}],
        egg_steps=300,
        egg_chance=0.7,
        breeds_with_any="field",
        inherited_genes=3,
        egg_hatch_steps=1000,
        egg_level=5,
        box_count=14,
        box_size=30,
        lead_passives=[{"passive_id": "keen_eye", "encounter_scale": 0.5, "egg_scale": 2.0}],
    )
    db.capture_rules["*"] = CaptureRule(
        "*", pet_species_id="moth", item_formulas={"berry": "3.5 if owned else 1"}
    )
    db.clock_rules["clock"] = ClockRules(
        "clock",
        mode="game",
        start_hour=6.5,
        minutes_per_second=2.0,
        parts=[DayPart("day", 6.0), DayPart("night", 18.5, (90, 100, 180))],
        blend_minutes=45.0,
        indoor_scenes=[scenes[0]],
    )
    db.encounters["meadow"] = EncounterDefinition(
        "meadow",
        members=[
            EncounterMember(
                pet_species_id="grub",
                level=4,
                held_item_id="berry",
                gender="male",
                trait_id="keen_eye",
                variant=True,
            )
        ],
        stand_in_species_id="moth",
        usable_items=["berry"],
        foe_flee="0.1 * rounds",
    )
    db.map_rule_sets["wilds"] = MapRuleSet(
        "wilds",
        rules=[
            AreaRule(
                "region:9",
                encounter_chance=0.1,
                part_encounters=[{"day_part": "night", "encounter_id": "meadow", "weight": 3.0}],
            )
        ],
        roamers=[
            {"encounter_id": "meadow", "scenes": scenes[:2], "chance": 0.2, "switch": "legend"}
        ],
    )
    db.reactions["cheek"] = ReactionDefinition(
        "cheek",
        "rpg.battle.turn_settled",
        "event_source",
        ability_id=skills[0],
        target_selector="reactor",
        allow_self=True,
        condition='source.ratio("vitality") <= 0.5',
        chance=0.3,
        uses_held_item=True,
        message="{name} ate its {item}!",
    )
    db.battle_state_policies[states[0]] = BattleStatePolicy(
        states[0],
        move_limit="only_last",
        source_share=0.5,
        end_states=[states[1]],
        enter_states=[states[1], states[2]],
    )
    old = library.abilities.get(skills[0]).to_data()
    old.update(
        switches="user",
        switch_keeps=True,
        calls="own_moves",
        calls_except=["no_echo"],
        copies="form",
        held_item="swap",
        later_ability=skills[1],
        later_rounds=2,
        strikes_leaving=2.0,
        apply_states=[{"state": states[0], "to": "foe_side", "remove": False}],
    )
    library.abilities._definitions[skills[0]] = AbilityDefinition.from_data(old)
    return project


@pytest.fixture(scope="module")
def project():
    return make_project()


@pytest.fixture(scope="module")
def document(project):
    from asteria.editor import EditorDocument

    found = EditorDocument(project)
    found.file_path = DEMO / "project.asteria.json"
    return found


RECORDS = (
    ("pet_species", "grub"),
    ("pet_rules", "main"),
    ("capture_rules", "*"),
    ("clock_rules", "clock"),
    ("map_rule_sets", "wilds"),
)


@pytest.mark.parametrize("kind, key", RECORDS)
def test_what_a_game_systems_form_shows_is_what_it_saves(app, document, kind, key):
    from asteria.editor.rpg.game_systems_authoring import GameSystemsAuthoringController
    from asteria.editor.rpg.game_systems_widget import GameSystemsEditorWidget

    controller = GameSystemsAuthoringController(document)
    widget = GameSystemsEditorWidget(controller)
    assert widget.show_record(kind, key)
    before = controller.get(kind, key).to_data()
    assert controller.decode(kind, widget.form.data()).to_data() == before


def test_captions_on_two_lines_do_not_squeeze_the_row_below(app):
    """A box that gives a form its plain minimum height (a table's) leaves room for captions
    that wrap at the form's width."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QGroupBox, QLineEdit, QVBoxLayout, QWidget

    from asteria.editor.ui.responsive_form import ResponsiveForm

    class Box(QGroupBox):
        def hasHeightForWidth(self):  # noqa: N802 - Qt API
            return False

    form = ResponsiveForm(column_width=200)
    for _ in range(9):
        form.add_row("A caption with more words in it than one column has room for", QLineEdit())
    card = QWidget()
    card.setMinimumHeight(60)
    form.add_row("Rows", card, span=True)
    box, page = Box(), QWidget()
    QVBoxLayout(box).addWidget(form)
    layout = QVBoxLayout(page)
    layout.addWidget(box)
    layout.addStretch(1)
    page.resize(700, 100)
    page.show()
    QTest.qWait(60)
    assert form.columns == 3
    assert form.height() >= form.grid.minimumHeightForWidth(form.width())
    page.close()


def test_every_setting_of_the_records_has_a_field():
    from asteria.editor.rpg.game_systems_authoring import FORMS

    keys = {kind: {f.key for f in fields} for kind, fields in FORMS.items()}
    assert set(PetRules.LATER) <= keys["pet_rules"]
    rows = {f.key: {x.key for x in f.fields} for f in FORMS["pet_species"] if f.kind == "table"}
    assert {"to_species_id", *PetEvolution.USUAL} <= rows["evolutions"]
    species = set(PetSpeciesDefinition.__dataclass_fields__)
    assert species - keys["pet_species"] == set()


def test_a_picker_offers_the_clocks_parts_the_maps_and_the_looks(app, document):
    from asteria.editor.rpg.game_systems_authoring import GameSystemsAuthoringController

    controller = GameSystemsAuthoringController(document)
    assert controller.references("day_parts") == ("day", "night")
    assert len(controller.references("scenes")) == len(list(document.project.scenes()))
    assert "keen_eye" in controller.references("passives")


def _form(document, category, key):
    from asteria.editor.records.hub import AdapterFamilyWidget
    from asteria.editor.rpg.integrated_authoring import IntegratedAuthoringControllers

    controllers = IntegratedAuthoringControllers(document)
    # what a state does in battle is a page of the battle rules (Game Data has its effects)
    families = [controllers.rpg_categories(), controllers.battle_categories()]
    for adapters in reversed(families) if category == "states" else families:
        if category in {a.category_id for a in adapters}:
            family = AdapterFamilyWidget("Records", adapters, document=document)
            family.category.setCurrentIndex(family.category.findData(category))
            family.select_ids([key])
            return family
    raise AssertionError(category)


def _worded(family, shown):
    """The picker whose choice in front reads ``shown``."""
    from asteria.editor.records.form_controls import Picker

    found = [p for p in family.editor.findChildren(Picker) if p.currentText() == shown]
    assert found, shown
    return found[0]


CASES = (
    ("items", "berry", ("Keen Eye",)),
    ("encounters", "meadow", ("Male", "Keen Eye", "Berry", "Moth")),
    ("abilities", None, ("The one using it", "Another skill of its user", "Its form", "Swaps it",
                         "The other side of the field")),
    ("reactions", "cheek", ("When a turn is over", "The one who did it", "The one answering")),
    ("states", None, ("Only the last one",)),
)  # fmt: skip


@pytest.mark.parametrize("category, key, shown", CASES)
def test_record_forms_pick_in_words_and_save_what_they_show(app, document, category, key, shown):
    db, library = document.project.rpg_database, document.project.gameplay_library
    if key is None:
        key = library.abilities.ids()[0] if category == "abilities" else None
    if key is None:
        key = next(k for k, p in db.battle_state_policies.items() if p.move_limit)
    family = _form(document, category, key)
    value = family.adapter.get(key)
    for words in shown:
        _worded(family, words)
    again = family.adapter.decode(family.editor.record())
    assert again.to_data() == value.to_data()


def test_a_new_choice_is_saved(app, document):
    family = _form(document, "reactions", "cheek")
    picker = _worded(family, "The one answering")
    picker.setCurrentIndex(picker.findData("opponents_of_reactor"))
    picker.picked.emit()
    assert family.auto_apply()
    saved = document.project.rpg_database.reactions["cheek"]
    assert saved.target_selector == "opponents_of_reactor"
    document.undo()
    assert document.project.rpg_database.reactions["cheek"].target_selector == "reactor"


def test_the_world_command_form_picks_creatures_and_hours(app, document):
    from asteria.editor.events.world_command_form import WorldCommandForm
    from asteria.runtime.session.world_commands import WORLD_COMMAND_ARGUMENTS

    cases = {
        "CHOOSE_PET": {"variable": "mine", "among": "all", "prompt": "Which?", "eggs": True},
        "CHOOSE_PET_MOVE": {"variable": "m", "pet_variable": "mine", "among_moves": "past"},
        "GIVE_EGG": {"species_id": "grub", "hatch_steps": 50},
        "TRADE_PET": {"pet_variable": "mine", "species_id": "moth", "level": 9, "owner": "Ann"},
        "SET_TIME": {"day_part": "night"},
        "SET_ALARM": {"alarm_id": "berries", "minutes": 60},
    }
    for command, args in cases.items():
        form = WorldCommandForm(document, command=command, args=args)
        assert form.result_args() == args
        assert not form.other.text() and not form.missing()  # each has a field of its own
        assert set(args) <= set(WORLD_COMMAND_ARGUMENTS[command])


def test_the_field_settings_keep_wild_creatures_away():
    from asteria.editor.tools.field_rows import TABLES, with_defaults, without_defaults

    written = {"repel": {"variable": "steps", "wears_off": "over"}}
    shown = with_defaults(written)
    assert shown["repel"] == [{"variable": "steps", "wears_off": "over"}]
    assert without_defaults(shown, written)["repel"] == [{"variable": "steps",
                                                          "wears_off": "over"}]  # fmt: skip
    assert set(TABLES["repel"]) == {"variable", "wears_off"}


def test_the_problems_name_what_is_missing():
    from asteria.rpg.data.references import creature_errors

    project = make_project()
    assert creature_errors(project.rpg_database) == []
    del project.rpg_database.passives["keen_eye"]
    found = creature_errors(project.rpg_database)
    assert any("grub" in e for e in found) and any("berry" in e for e in found)
    assert any("meadow" in e for e in found) and any("pet rules" in e for e in found)


def _words_of(fields):
    from asteria.editor.records.vocabulary import words
    from asteria.editor.rpg.game_systems_widget import _choice_words

    for f in fields:
        yield from (f.label, f.help, f.empty_label)
        if f.kind == "choice":
            yield from (_choice_words(c, words, f.key) for c in f.choices)
        yield from _words_of(f.fields)


def test_every_word_of_the_creature_forms_has_chinese():
    from asteria.editor.events import wait_dialog
    from asteria.editor.events import world_command_form as commands
    from asteria.editor.project.data_translation import REACTIONS_GROUP
    from asteria.editor.records import formula_field as formula
    from asteria.editor.records import vocabulary as v
    from asteria.editor.rpg.game_systems_authoring import FORMS, KINDS
    from asteria.editor.ui import i18n
    from asteria.runtime.session.world_commands import WORLD_COMMAND_ARGUMENTS

    said = {REACTIONS_GROUP, *(k.label for k in KINDS), *v.LABELS.values(), *v.HELP.values()}
    for kind, _key in RECORDS:
        said |= set(_words_of(FORMS[kind]))
    for rows in (*v.WORD_CHOICES.values(), v.STATE_RECEIVER_WORDS):
        said |= {text for _value, text in rows}
    said |= set(v.TRIGGERS.values())
    for rows in commands.CLOSED_WORDS.values():
        said |= {text for _value, text in rows}
    for command, arguments in WORLD_COMMAND_ARGUMENTS.items():
        said.add(commands.command_words(command))
        said |= {commands.argument_label(a) for a in arguments}
    said |= set(wait_dialog.HINTS.values())
    said |= {*formula.NUMBER_WORDS.values(), formula.OTHERS, formula.ALWAYS, formula.NEVER}
    missing = sorted(
        w for w in said if re.search("[a-z]{2}", w) and i18n.translate(w, "zh_TW") == w
    )
    assert missing == []
