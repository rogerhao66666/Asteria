"""A small grid game made from rows of letters, for tests of the field: its tiles, maps, people
and settings are written into a folder and played by the real play-test runtime.

``build(folder, maps, field=..., people=..., programs=...)`` returns the runtime. ``maps`` is
``{scene name: [rows]}``, each letter a tile of ``TILES`` (``'.'`` ground, ``'#'`` wall...).
``walk(runtime, key, seconds)`` holds a key for that long, ``run(runtime, seconds)`` waits.
"""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5

import pygame

from asteria.assets.types import AssetRecord, AssetRef
from asteria.core import Entity, Scene, Transform
from asteria.events import EventProgram, EventTriggerKind
from asteria.events.binding import EventBinding, SceneEventBindings
from asteria.events.program import EventInstruction
from asteria.graphics import TileChunk, TileLayer, TileMap
from asteria.graphics.serialization import tilemap_to_data
from asteria.project import Project
from asteria.runtime.field.grid_actors import GridMover2DComponent
from asteria.runtime.game_start import GameStartDefinition
from asteria.runtime.scene.components import (
    Animator2DComponent,
    Camera2DComponent,
    Interaction2DComponent,
    SpriteRenderer2D,
    TileMap2DComponent,
)

SIZE = 16
WAYS = ("down", "up", "left", "right")
# letter: (colour, blocks, Properties)
TILES = {
    ".": ((92, 128, 84), False, ()),
    "#": ((70, 62, 74), True, ()),
    "i": ((176, 212, 226), False, ("ice",)),
    ">": ((64, 128, 160), False, ("river", "river_right")),
    "<": ((64, 124, 160), False, ("river", "river_left")),
    "v": ((64, 120, 160), False, ("river", "river_down")),
    "^": ((64, 116, 160), False, ("river", "river_up")),
    "~": ((48, 96, 150), True, ("water",)),  # deep water: only a ride crosses it
    "j": ((150, 120, 80), True, ("ledge_right",)),
    "b": ((150, 110, 70), False, ("height_4",)),
    "u": ((60, 86, 92), False, ("height_3",)),
    "s": ((170, 150, 120), False, ("height_0",)),
    "f": ((120, 140, 90), False, ("block_right",)),
    "d": ((40, 30, 30), False, ("door",)),
}


def _id(*parts):
    return str(uuid5(NAMESPACE_URL, "asteria-small-field:" + ":".join(map(str, parts))))


def world(command, **args):
    return EventInstruction("WORLD", {"command": command, "args": args})


class _Art:
    def __init__(self, project, root):
        self.project, self.root = project, root
        (root / "art").mkdir(parents=True, exist_ok=True)

    def add(self, key, kind, name):
        record = AssetRecord(_id(key, kind), kind, f"art/{name}", key, "small_field", 1, {}, {})
        self.project.assets.add(record)
        return record.id

    def data(self, key, kind, data):
        (self.root / "art" / f"{key}.json").write_text(json.dumps(data))
        return self.add(key, kind, f"{key}.json")

    def sheet(self, key, surface, count, w, h, pivot):
        pygame.image.save(surface, str(self.root / "art" / f"{key}.png"))
        texture = self.add(key, "texture", f"{key}.png")
        columns = surface.get_width() // w
        frames = [
            {"x": i % columns * w, "y": i // columns * h, "width": w, "height": h,
             "pivot_x": pivot[0], "pivot_y": pivot[1]}
            for i in range(count)
        ]  # fmt: skip
        return self.data(f"{key}_sheet", "sprite_sheet",
                         {"texture_asset_id": texture, "frames": frames})  # fmt: skip


def _tiles(art, letters):
    surface = pygame.Surface((len(letters) * SIZE, SIZE), pygame.SRCALPHA)
    tiles = {}
    for n, letter in enumerate(letters):
        colour, solid, tags = TILES[letter]
        box = pygame.Rect(n * SIZE, 0, SIZE, SIZE)
        surface.fill(colour, box)
        light = tuple(min(255, c + 22) for c in colour)
        pygame.draw.rect(surface, light, box, 1)
        arrow = next((t.split("_")[1] for t in tags if t.startswith(("river_", "ledge_"))), "")
        if arrow:
            cx, cy = box.center
            ox, oy = {"down": (0, 4), "up": (0, -4), "left": (-4, 0), "right": (4, 0)}[arrow]
            tip, side = (cx + ox, cy + oy), (oy, ox)
            pygame.draw.polygon(surface, (214, 236, 240), [
                tip, (cx - ox + side[0], cy - oy + side[1]), (cx - ox - side[0], cy - oy - side[1])
            ])  # fmt: skip
        tiles[str(n)] = {"frame_index": n, "collision": "solid" if solid else "none",
                         "terrain": None, "tags": list(tags)}  # fmt: skip
    sheet = art.sheet("tiles", surface, len(letters), SIZE, SIZE, (0.0, 0.0))
    return art.data("tileset", "tileset", {"sprite_sheet_asset_id": sheet, "tile_width": SIZE,
                                           "tile_height": SIZE, "tiles": tiles})  # fmt: skip


def _map(art, key, rows, letters, tileset):
    w, h = max(map(len, rows)), len(rows)
    cells = [letters.index(rows[y][x]) if x < len(rows[y]) else -1
             for y in range(h) for x in range(w)]  # fmt: skip
    walls = [c if c >= 0 and TILES[letters[c]][1] else -1 for c in cells]  # what blocks
    layers = [
        TileLayer("Ground", 0, True, 1.0, False, {(0, 0): TileChunk(0, 0, w, h, cells)}),
        TileLayer("Walls", 1, False, 1.0, True, {(0, 0): TileChunk(0, 0, w, h, walls)}),
    ]
    data = tilemap_to_data(TileMap(AssetRef(tileset, "tileset"), SIZE, SIZE, w, h, layers))
    return art.data(f"map_{key}", "tilemap", data)


def _person(art, key, coat):
    """A figure of 12 frames: three of each way (a stand and two steps), and a fifth row of
    arms held out (``fish_<way>``)."""
    surface = pygame.Surface((3 * SIZE, 5 * 20), pygame.SRCALPHA)
    for row in range(5):
        for step in range(3):
            x, y = step * SIZE, row * 20
            way = WAYS[row] if row < 4 else "right"
            pygame.draw.ellipse(surface, (0, 0, 0, 70), (x + 3, y + 16, 10, 4))
            lift = (0, 1, -1)[step]
            pygame.draw.rect(surface, (54, 48, 60), (x + 4, y + 14 - max(0, lift), 3, 4))
            pygame.draw.rect(surface, (54, 48, 60), (x + 9, y + 14 + min(0, lift), 3, 4))
            pygame.draw.rect(surface, coat, (x + 3, y + 7, 10, 8), border_radius=2)
            pygame.draw.circle(surface, (232, 196, 160), (x + 8, y + 5), 4)
            if way == "up":
                pygame.draw.circle(surface, (90, 60, 44), (x + 8, y + 5), 4)
            else:
                pygame.draw.rect(surface, (90, 60, 44), (x + 4, y + 1, 8, 3))
                for eye in {"down": (6, 10), "left": (5,), "right": (10,)}[way]:
                    surface.set_at((x + eye, y + 6), (30, 30, 40))
            if row == 4:
                pygame.draw.rect(surface, coat, (x + 11, y + 8, 5, 3))
    sheet = art.sheet(key, surface, 15, SIZE, 20, (0.5, 0.9))
    clips = {}
    for n, way in enumerate(WAYS):
        clips[f"idle_{way}"] = [(n * 3, 0.5)]
        clips[f"walk_{way}"] = [(n * 3 + 1, 0.13), (n * 3 + 2, 0.13)]
        clips[f"fish_{way}"] = [(12, 0.5)]
    data = {"clips": {k: {"keyframes": [{"frame_index": f, "duration": d} for f, d in v],
                          "loop": True} for k, v in clips.items()}}  # fmt: skip
    return sheet, art.data(f"{key}_clips", "animation", data)


def scene_id(name):
    return _id("scene", name)


def centre(cell):
    return (cell[0] * SIZE + SIZE / 2, cell[1] * SIZE + SIZE / 2)


def build(folder, maps, *, start=(1, 1), facing="down", field=None, people=(), programs=None,
          doors=(), change=None, size=(480, 320), zoom=2.0, manifest=None):  # fmt: skip
    """``people``: ``(name, scene, cell, {mover fields}, program or "")``; ``programs``:
    ``{id: [instructions]}`` (an ``END`` is put last); ``doors``: ``(scene, cell, to scene,
    to cell)``; ``change(project)`` may do more before the game starts. Returns the runtime,
    open and on the field."""
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    pygame.init()
    folder.mkdir(parents=True, exist_ok=True)
    project = Project("Small Field", project_id=_id("project"))
    art = _Art(project, folder)
    letters = list(TILES)
    tileset = _tiles(art, letters)
    looks = {"player": _person(art, "player", (180, 70, 60)),
             "other": _person(art, "other", (70, 96, 170))}  # fmt: skip
    for program_id, instructions in (programs or {}).items():
        project.event_programs.register(
            program_id, EventProgram((*instructions, EventInstruction("END")), name=program_id)
        )
    scenes, bindings = {}, {}
    for name, rows in maps.items():
        scene = scenes[name] = Scene(name, scene_id=scene_id(name))
        bindings[name] = SceneEventBindings()
        project.add_scene(scene)
        holder = Entity("Map", entity_id=_id("map", name))
        holder.add_component(Transform(-40.0, -8.0))
        tiles = TileMap2DComponent()
        tiles.tilemap_asset_id = _map(art, name.lower().replace(" ", "_"), rows, letters, tileset)
        holder.add_component(tiles)
        view = Camera2DComponent()
        view.width, view.height, view.zoom = int(size[0] / zoom), int(size[1] / zoom), zoom
        holder.add_component(view)
        scene.add_entity(holder)

    def figure(name, scene, cell, look):
        entity = Entity(name, entity_id=_id("entity", scene, name))
        entity.add_component(Transform(*centre(cell)))
        sprite, clips = SpriteRenderer2D(), Animator2DComponent()
        sprite.sprite_sheet_asset_id, clips.clip_set_id = looks[look]
        entity.add_component(sprite)
        entity.add_component(clips)
        return scenes[scene].add_entity(entity)

    def event(scene, entity, program, trigger, reach):
        binding = f"{entity.id}.binding"
        bindings[scene].add(
            EventBinding(binding, entity.id, program, trigger=EventTriggerKind.ACTION)
        )
        talk = Interaction2DComponent()
        talk.event_binding_id, talk.event_program_id = binding, program
        talk.trigger, talk.range, talk.require_facing = trigger, reach, trigger == "action"
        entity.add_component(talk)

    first = next(iter(maps))
    player = figure("Player", first, start, "player")
    for name, scene, cell, mover, program in people:
        entity = figure(name, scene, cell, "other")
        spec = GridMover2DComponent()
        for key, value in mover.items():
            setattr(spec, key, value)
        entity.add_component(spec)
        if program:
            event(scene, entity, program, "action", 18.0)
    for n, (scene, cell, to, there) in enumerate(doors):
        x, y = centre(there)
        project.event_programs.register(
            f"door.{n}",
            EventProgram((world("TRANSFER", scene_id=scene_id(to), x=x, y=y),
                          EventInstruction("END")), name=f"door.{n}"),
        )  # fmt: skip
        entity = Entity(f"Door {n}", entity_id=_id("door", n))
        entity.add_component(Transform(*centre(cell)))
        scenes[scene].add_entity(entity)
        event(scene, entity, f"door.{n}", "touch", 8.0)
    for name, made in bindings.items():
        project.scene_event_bindings[scenes[name].id] = made
    from asteria.rpg import Inventory, ProgressionRuntime, RpgRuntimeState

    rpg = RpgRuntimeState(inventory=Inventory(), progression=ProgressionRuntime(()))
    project.game_start = GameStartDefinition(
        scenes[first].id, player.id, facing, centre(start), rpg.to_data(), None
    )
    project.startup_scene_id = scenes[first].id
    if change is not None:
        change(project)
    settings = {
        "schema": "asteria.playable_test_content", "version": 1, "title": "Small Field",
        "field": {"background": "art/tiles.png", "player_sheet": "art/player.png",
                  "player_frame_size": [16, 20], "player_start": [0, 0], "entity_sprites": {},
                  "movement": "grid", "grid_size": SIZE, "test_hints": False, **(field or {})},
        "battle": {},
        **(manifest or {}),
    }  # fmt: skip
    (folder / "playable_test_manifest.json").write_text(json.dumps(settings, indent=1))
    project.save_json(folder / "project.asteria.json")
    runtime = PlayableTestRuntime(
        project, project.game_start.instantiate(project), folder, width=size[0], height=size[1]
    )
    runtime.open()
    runtime._ui_mode = "field"
    run(runtime, 0.1)
    return runtime


KEYS = {"left": pygame.K_LEFT, "right": pygame.K_RIGHT, "up": pygame.K_UP, "down": pygame.K_DOWN,
        "act": pygame.K_e, "ok": pygame.K_RETURN, "back": pygame.K_ESCAPE}  # fmt: skip


def run(runtime, seconds, *, each=None, dt=1 / 60):
    """Play ``seconds`` of frames; ``each(runtime)`` after every one (true ends it early)."""
    for _ in range(max(1, round(seconds / dt))):
        runtime.step(dt)
        if each is not None and each(runtime):
            return True
    return False


def press(runtime, key, up=False):
    kind = pygame.KEYUP if up else pygame.KEYDOWN
    pygame.event.post(pygame.event.Event(kind, key=KEYS[key], mod=0, unicode=""))


def walk(runtime, key, seconds, *, each=None):
    """Hold ``key`` for ``seconds``, then let it go."""
    press(runtime, key)
    done = run(runtime, seconds, each=each)
    press(runtime, key, up=True)
    run(runtime, 1 / 60)
    return done


def tap(runtime, key):
    walk(runtime, key, 2 / 60)


def cell(runtime, name=None):
    """The cell the player (or the person ``name``) stands in."""
    game = runtime.game
    entity = game.player if name is None else next(
        e for e in game.scene.entities() if e.name == name
    )  # fmt: skip
    at = entity.get(Transform)
    return (int(at.x // SIZE), int(at.y // SIZE))
