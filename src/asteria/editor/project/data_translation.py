"""What the Translations page lists of the project's own data (D60), without Qt.

``data_groups(project)`` gives ``[(title, [(key, english)])]``: one group per kind of record
(actors, classes, skills, items...), each record's name and - for the kinds that have one - its
description, keyed ``data.<kind>.<id>.<field>`` (``rpg/text/data_text.py``); then the maps, the
currencies, who speaks in the events, and every dialogue line, choice and choice prompt that has
a ``text_key``. Records with no text of their own are left out (nothing to translate).

``dialogue_without_keys(project)`` counts the lines that have no key yet; ``keyed_programs``
gives each event program with keys added to those lines (``dlg.<program>.<index>``, choices
``...<index>.<n>``, the prompt ``...<index>.prompt``), for the page's button to put in place as
one undoable step.
"""

from __future__ import annotations

import re

from asteria.events.program import EventInstruction, EventProgram
from asteria.presentation.screens.creature import screen_words
from asteria.rpg.battle.reactions import reaction_word_key
from asteria.rpg.enemies.encounter_parts import encounter_words
from asteria.rpg.text.data_text import credits_key, key, kind_of, words

# (title, the RpgDatabase tables or gameplay libraries it lists, nested records)
DATA_GROUPS = (
    ("Data: actors", ("actors",)),
    ("Data: classes", ("classes",)),
    ("Data: skills", ("gameplay:abilities",)),
    ("Data: passives", ("passives",)),
    ("Data: states", ("gameplay:states",)),
    ("Data: items", ("items",)),
    ("Data: equipment", ("equipment",)),
    ("Data: socketed items", ("attachments",)),
    ("Data: equipment sets", ("equipment_sets",)),
    ("Data: equipment growth", ("equipment_growth",)),
    ("Data: rarities and affixes", ("rarities", "affixes")),
    ("Data: enemies", ("enemies",)),
    ("Data: pet species", ("pet_species",)),
    ("Data: quests", ("quests",)),
    ("Data: shops", ("shops",)),
    ("Data: crafting recipes", ("composition_recipes",)),
    ("Data: workstations", ("workstations",)),
    (
        "Data: quest boards, recruiting, gacha",
        ("quest_boards", "recruit_offices", "gacha_banners"),
    ),  # fmt: skip
    ("Data: skill trees", ("progression_graphs",)),
    ("Data: properties", ("tag_definitions",)),  # a property's name and what it does (D91)
    ("Data: progression tracks", ("progression_tracks",)),
    ("Data: stats", ("derived_stats",)),
    ("Data: factions and achievements", ("factions", "achievements")),
    ("Data: world interactions", ("world_interactions",)),
    ("Data: party setups and drop tables", ("party_setups", "drop_tables")),
    ("Data: menu pages (item tabs and filters)", ("menu_rules", "menu_pages")),
    ("Data: music room", ("music_tracks",)),
)
MAPS_GROUP = "Data: map names"
CURRENCY_GROUP = "Data: currencies"
SLOTS_GROUP = "Data: equipment slots"
STATS_GROUP = "Data: stats used by the data"
CREDITS_GROUP = "Data: credits"
TAGS_GROUP = "Data: properties shown in menus"
QUALITY_GROUP = "Data: crafting qualities"
SPEAKERS_GROUP = "Dialogue: who speaks"
LINES_GROUP = "Dialogue: lines and choices"
RECRUIT_GROUP = "Data: recruiting notes"
SCREENS_GROUP = "Data: creature screens"
ENCOUNTERS_GROUP = "Data: encounters"
REACTIONS_GROUP = "Data: reactions"
CATEGORY_GROUP = "Data: quest card categories"
# quest objectives, skill-tree / growth nodes, workstation tabs, gacha rarities, the Items
# page's tabs and filters
NESTED = (
    "blocks",  # a menu page's blocks (D96), whose tabs and filters have names
    "objectives",
    "nodes",
    "categories",
    "rarities",
    "item_categories",
    "item_filters",
    "stat_groups",
)
# a text that is only \\T[key] codes already comes from the locale tables: it needs no key
_ONLY_TABLE_CODES = re.compile(r"^(\s*\\T\[[^\]]+\]\s*)+$")


def _translatable(text):
    text = str(text or "")
    return bool(text.strip()) and not _ONLY_TABLE_CODES.match(text)


def _records(project, table):
    if table.startswith("gameplay:"):
        library = getattr(getattr(project, "gameplay_library", None), table[9:], None)
        if library is None:
            return []
        values = library.values() if isinstance(library, dict) else ()
        if not values and hasattr(library, "ids"):
            values = [library.get(i) for i in library.ids()]
        return [v for v in values if v is not None]
    values = getattr(getattr(project, "rpg_database", None), table, None) or {}
    return list(values.values()) if isinstance(values, dict) else list(values)


def _rows_of(record):
    known = kind_of(record)
    if known is None:  # a part with no name of its own (a menu block): its children's
        return [row for a in NESTED for child in getattr(record, a, ()) or () for row in
                _rows_of(child)]  # fmt: skip
    rows = []
    name = str(getattr(record, "display_name", "") or "")
    if name:
        rows.append((key(*known, "name"), name))
    description = str(getattr(record, "description", "") or "")
    if description:
        rows.append((key(*known, "description"), description))
    for attribute in NESTED:
        for child in getattr(record, attribute, ()) or ():
            rows += _rows_of(child)
    return rows


def _instructions(project):
    """``(program_id, index, instruction)`` of every instruction, the lines inside a
    SEQUENCE's tracks too (they carry the index of their SEQUENCE)."""
    programs = getattr(project, "event_programs", None)
    if programs is None:
        return
    for program_id in programs.ids():
        program = programs.require(program_id)
        for index, instruction in enumerate(program.instructions):
            yield program_id, index, instruction
            for _track, _number, inner in _track_lines(instruction):
                yield program_id, index, inner


def _track_lines(instruction):
    """``(track, number, DIALOGUE)`` of each line in a SEQUENCE's tracks (a cutscene)."""
    if instruction.opcode != "SEQUENCE":
        return
    for track in instruction.args.get("tracks") or ():
        raw = track.get("instructions") if isinstance(track, dict) else None
        for number, item in enumerate(raw or ()):
            if isinstance(item, dict) and str(item.get("opcode", "")).upper() == "DIALOGUE":
                yield track, number, EventInstruction("DIALOGUE", item.get("args") or {})


def recruit_note_key(office_id, actor_id):
    """The locale key of a recruiting office's note about one candidate."""
    return key("recruit", f"{office_id}.{actor_id}", "description")


def currency_ids(project):
    db = getattr(project, "rpg_database", None)
    ids = set()
    for settings in (getattr(db, "message_settings", None) or {}).values():
        if getattr(settings, "currency_id", ""):
            ids.add(settings.currency_id)
    for enemy in (getattr(db, "enemies", None) or {}).values():
        ids.update(getattr(getattr(enemy, "reward", None), "currencies", None) or {})
    for shop in (getattr(db, "shops", None) or {}).values():
        for entry in getattr(shop, "entries", ()):
            ids.update(getattr(entry, "prices", None) or {})
    for quest in (getattr(db, "quests", None) or {}).values():  # bounties pay in any (U5)
        ids.update(getattr(getattr(quest, "reward", None), "currencies", None) or {})
    for office in (getattr(db, "recruit_offices", None) or {}).values():
        ids.update(c.currency for c in office.candidates)
    for banner in (getattr(db, "gacha_banners", None) or {}).values():
        ids.add(banner.currency)
    return sorted(ids)


def _walk_stats(value, found, depth=0):
    """Stat ids in ``value``: every modifier's ``stat`` and the keys of ``*stat*`` mappings
    (a skill-tree reward's ``stat_bonuses``, a pet species' base stats...)."""
    if depth > 8 or value is None or isinstance(value, (str, int, float, bool)):
        return
    stat = getattr(value, "stat", None)
    if isinstance(stat, str) and hasattr(value, "operation"):
        found.add(stat)
        return
    if isinstance(value, dict):
        for item in value.values():
            _walk_stats(item, found, depth + 1)
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _walk_stats(item, found, depth + 1)
        return
    names = getattr(type(value), "__dataclass_fields__", None)
    for name in names or ():
        field = getattr(value, name, None)
        if "stat" in name and isinstance(field, dict):
            found.update(str(k) for k in field)
        elif "stat" in name and isinstance(field, tuple) and field and isinstance(field[0], tuple):
            found.update(str(pair[0]) for pair in field if pair)
        else:
            _walk_stats(field, found, depth + 1)


def _stat_labels(project):
    """The Stats' names (their English, D91; D98: the character screen's labels moved there)."""
    db = getattr(project, "rpg_database", None)
    return {k: d.display_name for k, d in getattr(db, "stat_definitions", {}).items()}


def stat_ids(project):
    """Every stat id the project's data uses (modifiers, rewards, base stats), sorted."""
    db = getattr(project, "rpg_database", None)
    found = set()
    for table in (
        "actors",
        "classes",
        "passives",
        "equipment",
        "attachments",
        "equipment_sets",
        "equipment_growth",
        "affixes",
        "pet_species",
        "progression_graphs",
        "items",
    ):
        _walk_stats(getattr(db, table, None), found)
    states = getattr(getattr(project, "gameplay_library", None), "states", None)
    if states is not None and hasattr(states, "ids"):
        _walk_stats([states.get(i) for i in states.ids()], found)
    return sorted(s for s in found if s)


def menu_tags(project):
    """Every tag a menu shows by name: what equipment sockets accept, what set bonuses give."""
    db = getattr(project, "rpg_database", None)
    equipment = getattr(db, "equipment", None) or {}
    sets = getattr(db, "equipment_sets", None) or {}
    found = {t for e in equipment.values() for s in e.sockets for t in s.accepted_tags}
    found |= {t for d in sets.values() for b in d.bonuses for t in b.tags}
    return sorted(found)


def project_words(project, language):
    """``{english: text}`` of the project's data in the editor ``language`` (``zh_TW``), from the
    locale table of that language (``zh-TW``); empty when it has none."""
    tables = getattr(getattr(project, "rpg_database", None), "locale_tables", None) or {}
    wanted = str(language).replace("_", "-").lower()
    table = next((t for name, t in tables.items() if str(name).lower() == wanted), None)
    if table is None:
        return {}
    found = {}
    for title, rows in data_groups(project):
        if title.startswith("Data:"):
            for row_key, english in rows:
                text = table.get(row_key)
                if text and english:
                    found.setdefault(str(english), str(text))
                    if row_key.startswith("data.currency."):  # its id: shown in words
                        found.setdefault(words(str(english)), str(text))
                        found.setdefault(str(english).replace("_", " ").title(), str(text))
    slots = getattr(getattr(project, "rpg_database", None), "equipment_slots", None) or {}
    for slot_id, record in slots.items():  # a slot's name ("Body"), its row keyed by its id
        text, name = table.get(key("slot", slot_id)), getattr(record, "display_name", "")
        if text and name:
            found.setdefault(str(name), str(text))
    return found


def data_groups(project):
    """``[(title, [(key, english)])]`` of the project's own data, groups without rows left
    out."""
    if project is None:
        return []
    groups = []
    for title, tables in DATA_GROUPS:
        rows = {}
        for table in tables:
            for record in _records(project, table):
                for row_key, english in _rows_of(record):
                    rows.setdefault(row_key, english)
        if rows:
            groups.append((title, list(rows.items())))
    listed = getattr(project, "scenes", None)
    listed = listed() if callable(listed) else (listed or ())
    scenes = [(key("map", s.id), s.name) for s in listed if s.name]
    if scenes:
        groups.append((MAPS_GROUP, scenes))
    equipment = (getattr(getattr(project, "rpg_database", None), "equipment", None) or {}).values()
    slots = sorted({str(getattr(e, "slot", "") or "") for e in equipment} - {""})
    if slots:
        groups.append((SLOTS_GROUP, [(key("slot", s), s) for s in slots]))
    have = {k for _t, rows in groups for k, _e in rows}
    labels = _stat_labels(project)
    stats = [(key("stat", s), labels.get(s) or words(s)) for s in stat_ids(project)]
    stats = [(k, e) for k, e in stats if k not in have]
    if stats:
        groups.append((STATS_GROUP, stats))
    credits = []
    pages = (getattr(getattr(project, "rpg_database", None), "credits_pages", None) or {}).values()
    for page in sorted(pages, key=lambda p: (p.order, p.page_id)):
        if page.title:
            credits.append((credits_key(page.page_id, "title"), page.title))
        for row, line in enumerate(page.lines):
            if _translatable(line):
                credits.append((credits_key(page.page_id, f"line{row + 1}"), line))
    if credits:
        groups.append((CREDITS_GROUP, credits))
    currencies = [(key("currency", c), c) for c in currency_ids(project)]
    if currencies:
        groups.append((CURRENCY_GROUP, currencies))
    have = {k for _t, rows in groups for k, _e in rows}  # a defined property: listed above
    tags = [(key("tag", t), words(t)) for t in menu_tags(project) if key("tag", t) not in have]
    if tags:  # what a socket takes, what a set bonus gives (U3)
        groups.append((TAGS_GROUP, tags))
    recipes = (getattr(getattr(project, "rpg_database", None), "composition_recipes", None)
               or {}).values()  # fmt: skip
    qualities = sorted({t.quality for r in recipes for t in r.quality_tiers})
    if qualities:  # the crafting screen's quality tiers (U4)
        groups.append((QUALITY_GROUP, [(key("quality", q), q) for q in qualities]))
    db = getattr(project, "rpg_database", None)
    notes = [
        (recruit_note_key(o.office_id, c.actor_id), c.note)
        for o in (getattr(db, "recruit_offices", None) or {}).values()
        for c in o.candidates
        if c.note
    ]
    if notes:  # the recruiting office's line about each candidate (U5)
        groups.append((RECRUIT_GROUP, notes))
    quests = (getattr(db, "quests", None) or {}).values()
    categories = sorted({q.category for q in quests if getattr(q, "category", "")})
    if categories:  # the corner of a quest card (U5)
        groups.append((CATEGORY_GROUP, [(key("quest_category", c), c) for c in categories]))
    library = getattr(project, "battle_presentation_library", None)
    screens = getattr(library, "_records", {}).get("creature_screen", {})
    said = {}
    for screen_id, record in screens.items():
        said.update(screen_words(screen_id, record.data))
    if said:  # the creature screens' own words: menu rows, trainers, what a state says
        groups.append((SCREENS_GROUP, list(said.items())))
    fights = {}  # who brings the guests, the creatures' own names, what a turning point says
    for encounter in (getattr(db, "encounters", None) or {}).values():
        fights.update(encounter_words(encounter))
    if fights:
        groups.append((ENCOUNTERS_GROUP, list(fights.items())))
    answers = {  # what a trait or a held item says before it acts
        reaction_word_key(r.reaction_id): r.message
        for r in (getattr(db, "reactions", None) or {}).values()
        if any(c.isalpha() for c in r.message)
    }
    if answers:
        groups.append((REACTIONS_GROUP, sorted(answers.items())))
    speakers, lines = {}, {}
    for _program_id, _index, instruction in _instructions(project):
        args = instruction.args
        said = _said(instruction)
        if said is not None and said[1]:  # a popup's words (D109)
            lines.setdefault(str(said[1]), str(said[0] or ""))
        for text, line_key in _lift_words(_lift(instruction) or {}):  # a lift's floors
            if line_key:
                lines.setdefault(str(line_key), str(text or ""))
        if instruction.opcode == "DIALOGUE":
            speaker = str(args.get("speaker", "") or "")
            if speaker:
                speakers.setdefault(key("speaker", speaker), speaker)
            if args.get("text_key"):
                lines.setdefault(str(args["text_key"]), str(args.get("text", "")))
        elif instruction.opcode == "CHOICE":
            if args.get("prompt_key"):
                lines.setdefault(str(args["prompt_key"]), str(args.get("prompt", "")))
            for choice in args.get("choices") or ():
                if isinstance(choice, dict) and choice.get("text_key"):
                    lines.setdefault(str(choice["text_key"]), str(choice.get("text", "")))
    if speakers:
        groups.append((SPEAKERS_GROUP, sorted(speakers.items(), key=lambda kv: kv[1])))
    if lines:
        groups.append((LINES_GROUP, list(lines.items())))
    return groups


# world commands that say one thing of their own: command -> (its words, their key)
WORDED = {
    "SHOW_POPUP": ("text", "text_key"),
    "CHOOSE_PET": ("prompt", "prompt_key"),
    "CHOOSE_PET_MOVE": ("prompt", "prompt_key"),
}


def _said(instruction):
    """``(words, key, the key's argument)`` of a world command that says one thing (a popup's
    text, what a creature is chosen for), else None (D109)."""
    args = instruction.args
    names = WORDED.get(args.get("command")) if instruction.opcode == "WORLD" else None
    inner = args.get("args")
    if names is None or not isinstance(inner, dict):
        return None
    return inner.get(names[0]), inner.get(names[1]), names[1]


def _lift(instruction):
    """A LIFT world command's own arguments (its prompt and floors), else None."""
    args = instruction.args
    if instruction.opcode == "WORLD" and args.get("command") == "LIFT":
        inner = args.get("args")
        return inner if isinstance(inner, dict) else None
    return None


def _lift_words(lift):
    """``[(words, key)]`` of a lift: its prompt, then its floors' labels."""
    rows = [(lift.get("prompt"), lift.get("prompt_key"))]
    floors = [f for f in lift.get("floors") or () if isinstance(f, dict)]
    return rows + [(f.get("label"), f.get("label_key")) for f in floors]


def _keyed_lift(lift, base, fresh):
    """A lift's arguments with a key on each of its words that has none."""

    def keyed(table, words, key, name):
        if isinstance(table, dict) and _translatable(table.get(words)) and not table.get(key):
            return {**table, key: fresh(name)}
        return table

    floors = [
        keyed(floor, "label", "label_key", f"{base}.{number}")
        if isinstance(floor, dict)
        else floor
        for number, floor in enumerate(lift.get("floors") or (), 1)
    ]
    return keyed({**lift, "floors": floors}, "prompt", "prompt_key", f"{base}.prompt")


def _needs_keys(instruction):
    args = instruction.args
    lift = _lift(instruction)
    if lift is not None:
        return any(_translatable(text) and not key for text, key in _lift_words(lift))
    said = _said(instruction)
    if said is not None:
        return _translatable(said[0]) and not said[1]
    if instruction.opcode == "SEQUENCE":
        return any(_needs_keys(line) for _t, _n, line in _track_lines(instruction))
    if instruction.opcode == "DIALOGUE":
        return _translatable(args.get("text")) and not args.get("text_key")
    if instruction.opcode == "CHOICE":
        missing = [
            c
            for c in args.get("choices") or ()
            if isinstance(c, dict) and _translatable(c.get("text"))
        ]
        prompt = _translatable(args.get("prompt")) and not args.get("prompt_key")
        return prompt or any(not c.get("text_key") for c in missing)
    return False


def dialogue_without_keys(project):
    """How many DIALOGUE / CHOICE instructions (or cutscenes, SEQUENCE) still have text
    without a key."""
    programs = getattr(project, "event_programs", None)
    if programs is None:
        return 0
    return sum(
        1
        for program_id in programs.ids()
        for instruction in programs.require(program_id).instructions
        if _needs_keys(instruction)
    )


def _short(program_id):
    text = "".join(c if c.isalnum() or c in "_-" else "_" for c in str(program_id))
    return text[:8] if len(text) > 8 else text


def keyed_programs(project):
    """``[(program_id, new_program, old_program)]``: every event program with a key put on
    each dialogue line, choice and prompt that has none (keys already there are kept)."""
    programs = getattr(project, "event_programs", None)
    if programs is None:
        return []
    used = set()
    for _program_id, _index, instruction in _instructions(project):
        args = instruction.args
        used.update(str(args[k]) for k in ("text_key", "prompt_key") if args.get(k))
        said = _said(instruction)
        if said is not None and said[1]:
            used.add(str(said[1]))
        used.update(str(key) for _text, key in _lift_words(_lift(instruction) or {}) if key)
        for choice in args.get("choices") or ():
            if isinstance(choice, dict) and choice.get("text_key"):
                used.add(str(choice["text_key"]))

    def fresh(base):
        name, number = base, 2
        while name in used:
            name, number = f"{base}_{number}", number + 1
        used.add(name)
        return name

    changed = []
    for program_id in programs.ids():
        old = programs.require(program_id)
        if not any(_needs_keys(i) for i in old.instructions):
            continue
        short = _short(program_id)
        instructions = []
        for index, instruction in enumerate(old.instructions):
            if not _needs_keys(instruction):
                instructions.append(instruction)
                continue
            args = dict(instruction.args)
            base = f"dlg.{short}.{index}"
            said = _said(instruction)
            if said is not None:
                args["args"] = {**args["args"], said[2]: fresh(base)}
            elif _lift(instruction) is not None:
                args["args"] = _keyed_lift(args["args"], base, fresh)
            elif instruction.opcode == "SEQUENCE":
                args["tracks"] = _keyed_tracks(args.get("tracks") or (), base, fresh)
            elif instruction.opcode == "DIALOGUE":
                args["text_key"] = fresh(base)
            else:
                if _translatable(args.get("prompt")) and not args.get("prompt_key"):
                    args["prompt_key"] = fresh(f"{base}.prompt")
                choices = []
                for number, choice in enumerate(args.get("choices") or (), 1):
                    if (
                        isinstance(choice, dict)
                        and _translatable(choice.get("text"))
                        and not choice.get("text_key")
                    ):
                        choice = {**choice, "text_key": fresh(f"{base}.{number}")}
                    choices.append(choice)
                args["choices"] = choices
            instructions.append(EventInstruction(instruction.opcode, args))
        changed.append((program_id, EventProgram(instructions, name=old.name), old))
    return changed


def _keyed_tracks(tracks, base, fresh):
    """A SEQUENCE's tracks with a key on each line that has none: ``<base>.<track>.<n>``."""
    keyed = []
    for track_number, track in enumerate(tracks, 1):
        if not isinstance(track, dict):
            keyed.append(track)
            continue
        items = []
        for number, item in enumerate(track.get("instructions") or (), 1):
            line = isinstance(item, dict) and str(item.get("opcode", "")).upper() == "DIALOGUE"
            args = dict(item.get("args") or {}) if line else {}
            if line and _translatable(args.get("text")) and not args.get("text_key"):
                args["text_key"] = fresh(f"{base}.{track_number}.{number}")
                item = {**item, "args": args}
            items.append(item)
        keyed.append({**track, "instructions": items})
    return keyed
