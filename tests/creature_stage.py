"""A creature game for the battle tests: the Full Verification demo with the trial creatures,
small numbers, a few moves of each kind, and a way to press keys on the battle screen."""

from __future__ import annotations

import sys
from pathlib import Path

from asteria.gameplay.abilities import AbilityDefinition
from asteria.rpg.battle.scheduler import BattleSchedulerDefinition
from asteria.rpg.battle.targeting import BattleTargetingDefinition

DEMO = Path(__file__).resolve().parents[1] / "reference_projects" / "full_verification_demo"
HP = "vitality"


def load(monkeypatch, **rules):
    """``(project, game)`` with the creature party and the moves below."""
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    monkeypatch.syspath_prepend(str(DEMO))
    sys.modules.pop("trial_creatures", None)
    import run_trial_smoke as smoke
    import trial_creatures

    project, game = smoke.load()
    trial_creatures.install(project, **{"max_moves": 4, "party_size": 6, **rules})
    schedulers = project.rpg_database.battle_schedulers
    default = next(iter(schedulers))  # a round goes by speed
    schedulers[default] = BattleSchedulerDefinition(default, mode="speed_ordered")
    library = project.gameplay_library.abilities
    for ability_id in ("pet_shot", "pet_volley"):  # the demo's numbers are for 700-HP heroes
        library._definitions[ability_id] = AbilityDefinition.from_data(
            _weaker(library.require(ability_id).to_data())
        )
    add_move(project, "sweep", aims="all_foes", maximum_targets=4)
    add_move(project, "quake", aims="around", maximum_targets=6, spread_power=0.5)
    add_move(project, "scatter", aims="random_foe", maximum_targets=1)
    add_move(project, "quick", priority=1)
    return project, game


def _weaker(data, by=0.04):
    for entry in data["effects"]:
        for operation in entry["effect"]["operations"]:
            for term in (operation.get("value") or {}).get("terms") or ():
                term["coefficient"] = round(term["coefficient"] * by, 4)
    return data


def add_move(project, ability_id, *, aims="foe", maximum_targets=1, spread_power=1.0, **fields):
    """A copy of the demo's Sling Shot with its own targeting."""
    library = project.gameplay_library.abilities
    data = library.require("pet_shot").to_data()
    data.pop("max_uses", None)
    data.update(ability_id=ability_id, display_name=ability_id.title(), **fields)
    data["targeting"]["maximum_targets"] = maximum_targets
    library._definitions.pop(ability_id, None)
    library.register(AbilityDefinition.from_data(data))
    relation, mode = {
        "foe": ("opponent", "manual"),
        "all_foes": ("opponent", "all"),
        "around": ("any", "all"),
        "random_foe": ("opponent", "random_n"),
        "ally": ("ally", "manual"),
    }[aims]
    targeting = project.rpg_database.battle_targeting["pet_shot"].to_data()
    targeting.update(
        ability_id=ability_id,
        relation=relation,
        selection_mode=mode,
        selection_count=1 if mode == "random_n" else None,
        maximum_targets=maximum_targets,
        exclude_actor=aims == "around",
        spread_power=spread_power,
    )
    project.rpg_database.battle_targeting[ability_id] = BattleTargetingDefinition.from_data(
        targeting
    )


def no_dice(monkeypatch, game):
    """Every hit lands and none is critical."""
    monkeypatch.setattr(game, "_roll_hit_checks", lambda *args, **kwargs: [])


def pool(game, member_id):
    return game.battle.member(member_id).subject.resources


def health(game, member_id):
    return pool(game, member_id).current(HP)


def set_health(game, member_id, value):
    pool(game, member_id).set_current(HP, float(value))


def tougher(game, value=500.0):
    """Everyone can take a lot: no fall by accident."""
    for member_id in game.battle.members:
        pool(game, member_id).get(HP).set_maximum(value)
        set_health(game, member_id, value)


class Screen:
    """The battle screen of a running game, played by keys without waiting."""

    def __init__(self, project, game, settings=None):
        from asteria.runtime.playable_test_runtime import PlayableTestRuntime

        self.rt = PlayableTestRuntime(project, game.save, DEMO, width=960, height=640)
        battle = self.rt.manifest.setdefault("battle", {})
        battle["style"] = "creature"
        battle["creature_screen"] = dict(settings or {})
        self.rt.open()
        self.rt._ui_mode = "field"
        self.game = self.rt.game
        self.lines = []  # every line the story said since the last ``read``

    def close(self):
        self.rt.close()

    def start(self, encounter_id):
        self.game.start_encounter(encounter_id)
        self.rt._frame([], 1 / 60)
        screen = self.screen
        begin = screen._begin

        def noted(step):
            if step.kind == "text":
                self.lines.append(step.text.replace("\n", " "))
            begin(step)

        if screen.step is not None and screen.step.kind == "text":
            self.lines.append(screen.step.text.replace("\n", " "))
        screen._begin = noted
        return screen

    @property
    def screen(self):
        return self.rt._creature_battle

    def frame(self, *keys, dt=0.1):
        """One update with ``keys`` (input actions) just pressed."""
        screen = self.screen
        held = self.rt.input.just_pressed
        self.rt.input.just_pressed = lambda name: name in keys
        try:
            screen.update(dt)
            screen.draw()
        finally:
            self.rt.input.just_pressed = held

    def read(self, until=("command", "target", "party", "yesno"), limit=4000):
        """Read the story on to the next menu (or the end); returns the lines said."""
        for _ in range(limit):
            screen = self.screen
            if screen.done or (screen.phase in until and not screen.steps):
                said, self.lines = self.lines, []
                return said
            self.frame("confirm")
        raise AssertionError(f"the story never reached a menu: {self.lines[-5:]}")

    def press(self, *actions):
        for action in actions:
            self.frame(action, dt=0.01)
