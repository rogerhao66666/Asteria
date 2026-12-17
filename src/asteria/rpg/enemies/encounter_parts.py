"""The optional parts of an encounter: the items its foes may use (``EncounterItem``) and the
turning points of the fight (``EncounterPhase``)."""

from __future__ import annotations

from dataclasses import dataclass

from asteria.core.values import clean_text, finite, required_id, word_list

ENDINGS = ("", "won", "ended", "lost")


def _share(value, label):
    value = finite(value, label)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{label} must be between 0 and 1")
    return value


@dataclass(frozen=True, slots=True)
class EncounterItem:
    """An item the foes of an encounter carry: ``count`` of them, used by a creature on itself
    in place of its move when its health is at most ``below`` of its top (0: health is not
    looked at) or, with ``ailing``, when it has a state the item cures. ``chance``: how often
    it is used once it could be. An item that would change nothing is kept."""

    item_id: str
    count: int = 1
    below: float = 0.3
    ailing: bool = False
    chance: float = 1.0

    OPTIONAL_DATA = {"ailing": False, "chance": 1.0}

    def __init__(self, item_id, *, count=1, below=0.3, ailing=False, chance=1.0):
        s = object.__setattr__
        s(self, "item_id", required_id(item_id, "item_id"))
        count = int(count)
        if count < 1:
            raise ValueError("count must be >= 1")
        s(self, "count", count)
        s(self, "below", _share(below, "below"))
        s(self, "ailing", bool(ailing))
        s(self, "chance", _share(chance, "chance"))

    def to_data(self):
        return {
            "item_id": self.item_id,
            "count": self.count,
            "below": self.below,
            **({"ailing": True} if self.ailing else {}),
            **({"chance": self.chance} if self.chance != 1.0 else {}),
        }

    @classmethod
    def from_data(cls, data):
        return cls(**data)


@dataclass(frozen=True, slots=True)
class EncounterPhase:
    """A turning point of a fight, run once when everything it names holds.

    When: ``below`` (the foe's health is at most this share of its top), ``from_round``,
    ``fallen`` (this many foes have fallen) and ``when_switch`` (an event switch is on); a
    condition left at 0 or empty is not looked at. ``foe``: which foe it is about, by its place
    in the encounter (1 = the first creature; 0 = whichever foe stands on the stage).
    ``hold``: until the phase has run that foe's health never drops under ``below``, so one
    strong blow cannot skip it.

    What: ``lines`` are said (``{name}``: the foe), ``music`` plays (a track or a key of the
    creature screen's ``music``), the foe turns into ``pet_species_id``, takes ``moves``,
    ``gain_states`` and ``lose_states``, gets ``heal`` of its top health back and its battle
    counters and other resources move by ``resource_changes``; ``sets_switch`` names an event
    switch to turn on (the story can ask for it later) and ``commands`` are world commands (the
    weather, an item...). ``ending`` ends the fight there: ``won`` (rewards as usual),
    ``ended`` (it just stops: nothing won, nothing lost) or ``lost``.
    """

    phase_id: str
    foe: int = 0
    below: float = 0.0
    hold: bool = False
    from_round: int = 0
    fallen: int = 0
    when_switch: str = ""
    lines: tuple = ()
    music: str = ""
    pet_species_id: str = ""
    moves: tuple = ()
    gain_states: tuple = ()
    lose_states: tuple = ()
    heal: float = 0.0
    resource_changes: dict = None
    sets_switch: str = ""
    commands: tuple = ()
    ending: str = ""

    OPTIONAL_DATA = {
        "foe": 0,
        "hold": False,
        "from_round": 0,
        "fallen": 0,
        "when_switch": "",
        "music": "",
        "pet_species_id": "",
        "moves": [],
        "gain_states": [],
        "lose_states": [],
        "heal": 0.0,
        "resource_changes": {},
        "sets_switch": "",
        "commands": [],
        "ending": "",
    }

    def __init__(
        self,
        phase_id,
        *,
        foe=0,
        below=0.0,
        hold=False,
        from_round=0,
        fallen=0,
        when_switch="",
        lines=(),
        music="",
        pet_species_id="",
        moves=(),
        gain_states=(),
        lose_states=(),
        heal=0.0,
        resource_changes=None,
        sets_switch="",
        commands=(),
        ending="",
    ):
        s = object.__setattr__
        s(self, "phase_id", required_id(phase_id, "phase_id"))
        for name, value in (("foe", foe), ("from_round", from_round), ("fallen", fallen)):
            value = int(value)
            if value < 0:
                raise ValueError(f"{name} must be >= 0")
            s(self, name, value)
        s(self, "below", _share(below, "below"))
        s(self, "hold", bool(hold))
        s(self, "when_switch", clean_text(when_switch))
        lines = (lines,) if isinstance(lines, str) else lines
        s(self, "lines", tuple(str(x) for x in lines or () if str(x).strip()))
        s(self, "sets_switch", clean_text(sets_switch))
        s(self, "music", clean_text(music))
        s(self, "pet_species_id", clean_text(pet_species_id))
        s(self, "moves", word_list(moves))
        s(self, "gain_states", word_list(gain_states))
        s(self, "lose_states", word_list(lose_states))
        s(self, "heal", _share(heal, "heal"))
        changes = {str(k): finite(v, "change") for k, v in dict(resource_changes or {}).items()}
        s(self, "resource_changes", {k: v for k, v in changes.items() if k and v})
        run = []
        for command in commands or ():
            name = clean_text(dict(command).get("command"))
            if not name:
                raise ValueError("commands need a command name")
            run.append({"command": name.upper(), "args": dict(command.get("args") or {})})
        s(self, "commands", tuple(run))
        ending = clean_text(ending)
        if ending not in ENDINGS:
            raise ValueError("ending must be won, ended or lost (or empty)")
        s(self, "ending", ending)

    def conditioned(self):
        """Whether the phase names any condition (one with none never runs)."""
        return bool(self.below or self.from_round or self.fallen or self.when_switch)

    def to_data(self):
        data = {"phase_id": self.phase_id, "below": self.below, "lines": list(self.lines)}
        for name, default in self.OPTIONAL_DATA.items():
            value = getattr(self, name)
            if isinstance(value, tuple):
                value = [dict(x) if isinstance(x, dict) else x for x in value]
            elif isinstance(value, dict):
                value = dict(sorted(value.items()))
            if value != default:
                data[name] = value
        return data

    @classmethod
    def from_data(cls, data):
        return cls(**data)


def encounter_word_key(encounter_id, *where):
    """The locale-table key of one of an encounter's words (``encounter_words``)."""
    return ".".join(("data.encounter", str(encounter_id), *(str(part) for part in where)))


def encounter_words(encounter):
    """``{key in the locale tables: words}`` of what an encounter says itself: who brings the
    guests (``guest_name``), the creatures' own names (``member1`` / ``guest1`` ``.nickname``,
    counted from 1) and the lines of its turning points (``phase.<phase id>.line1``)."""
    found = {}

    def add(text, *where):
        if any(c.isalpha() for c in str(text or "")):
            found[encounter_word_key(encounter.encounter_id, *where)] = str(text)

    add(encounter.guest_name, "guest_name")
    for word, members in (("member", encounter.members), ("guest", encounter.guests)):
        for number, member in enumerate(members, 1):
            add(member.nickname, f"{word}{number}", "nickname")
    for phase in encounter.battle_phases:
        for number, line in enumerate(phase.lines, 1):
            add(line, "phase", phase.phase_id, f"line{number}")
    return found


__all__ = [
    "ENDINGS",
    "EncounterItem",
    "EncounterPhase",
    "encounter_word_key",
    "encounter_words",
]
