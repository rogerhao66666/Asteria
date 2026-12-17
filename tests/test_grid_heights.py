"""Heights on a grid map: walls of height, one-way edges, bridges
(runtime/field/grid_heights.py)."""

from __future__ import annotations

from asteria.runtime.field.grid_heights import GridHeights, compatible


def heights_of(cells, over=()):
    def keys_at(x, y):
        return cells.get((int(x // 16), int(y // 16)), ())

    return GridHeights(keys_at, over=over)


def test_a_person_does_not_step_onto_another_height():
    map_ = heights_of({(0, 0): ("tag:height_3",), (1, 0): ("tag:height_4",)})
    assert map_.stopped((0, 0), (1, 0), 3)
    assert not map_.stopped((0, 0), (1, 0), 4)


def test_height_zero_lets_anybody_on_and_off():
    map_ = heights_of(
        {(0, 0): ("tag:height_3",), (1, 0): ("tag:height_0",), (2, 0): ("tag:height_4",)}
    )
    assert not map_.stopped((0, 0), (1, 0), 3)
    height, drawn = map_.stepped((0, 0), (1, 0), 3, 3)
    assert (height, drawn) == (0, 3)  # stairs: free to go on, still drawn as it was
    assert not map_.stopped((1, 0), (2, 0), height)
    assert map_.stepped((1, 0), (2, 0), height, drawn) == (4, 4)


def test_a_crossing_keeps_the_height_it_was_entered_with():
    map_ = heights_of(
        {(0, 0): ("tag:height_4",), (2, 0): ("tag:height_3",), (3, 0): ("tag:height_4",)}
    )
    assert not map_.stopped((0, 0), (1, 0), 4)  # no height tag on (1, 0)
    assert map_.stepped((0, 0), (1, 0), 4, 4) == (4, 4)
    assert map_.stepped((1, 0), (2, 0), 4, 4) == (4, 4)  # leaving it keeps it too
    assert map_.stopped((1, 0), (2, 0), 4)


def test_a_one_way_edge_stops_both_sides_of_it():
    map_ = heights_of({(0, 0): ("tag:block_right",), (0, 2): ("tag:block_up",)})
    assert map_.stopped((0, 0), (1, 0), 0)  # cannot leave that way
    assert map_.stopped((1, 0), (0, 0), 0)  # nor come in over that same edge
    assert not map_.stopped((0, 1), (0, 0), 0)  # the other edges are open
    assert map_.stopped((0, 2), (0, 1), 0)  # cannot leave upward
    assert map_.stopped((0, 1), (0, 2), 0)  # nor come in over that same edge
    assert not map_.stopped((0, 3), (0, 2), 0)  # the other edge is open


def test_a_map_without_the_tags_changes_nothing():
    map_ = heights_of({})
    assert not map_.stopped((0, 0), (1, 0), 3)
    assert map_.placed((0, 0)) == (0, 0)
    assert map_.stepped((0, 0), (1, 0), 0, 0) == (0, 0)


def test_people_at_different_heights_pass_each_other():
    assert not compatible(3, 4)
    assert compatible(3, 3) and compatible(0, 4) and compatible(3, 0)


def test_a_transfer_can_be_counted_from_where_the_player_stands():
    from asteria.core import Entity, Scene, Transform
    from asteria.events import WorldCommand
    from asteria.runtime.session.world_commands import WORLD_COMMAND_ARGUMENTS

    assert "relative" in WORLD_COMMAND_ARGUMENTS["TRANSFER"]
    moved = []

    class Session:
        scene = Scene("Above")
        player = Entity("Player")

        def transfer_player(self, scene_id, x=None, y=None, *, facing=None):
            moved.append((scene_id, x, y, facing))

    Session.player.add_component(Transform(40.0, 72.0))
    from asteria.events.world_commands import WorldCommandRouter
    from asteria.runtime.session.world_commands import _register_world_and_items

    router = WorldCommandRouter()
    _register_world_and_items(router, Session())
    router.dispatch(WorldCommand("TRANSFER", {"scene_id": "below", "relative": True}))
    router.dispatch(
        WorldCommand("TRANSFER", {"scene_id": "below", "x": 16, "y": -32, "relative": True})
    )
    router.dispatch(WorldCommand("TRANSFER", {"scene_id": "below", "x": 16, "y": -32}))
    assert moved == [
        ("below", 40.0, 72.0, None),  # the same place on the other map
        ("below", 56.0, 40.0, None),
        ("below", 16, -32, None),
    ]


def test_a_tile_action_reads_the_cell_stood_on_another_key_a_switch_and_the_scene():
    from types import SimpleNamespace

    from asteria.core import Entity, Transform
    from asteria.runtime.playtest.field_input import FieldInputMixin

    tags = {(0, 0): {"tag:deep"}, (0, 1): {"tag:water"}, (5, 5): {"tag:no_surfacing"}}
    started, switches = [], {"badge": False}
    player = Entity("Player")
    player.add_component(Transform(8.0, 8.0))
    context = SimpleNamespace(
        get_switch=lambda name: switches.get(name, False), get_variable=lambda name, d=0: d
    )
    game = SimpleNamespace(
        event_busy=False,
        mode="field",
        facing="down",
        player=player,
        scene=SimpleNamespace(name="Sea"),
        save=SimpleNamespace(event_context=context),
        events=SimpleNamespace(start=started.append),
        update_events=lambda dt: None,
    )
    actions = [
        {"tag": "water", "program": "surf"},
        {"tag": "deep", "at": "here", "switch": "badge", "program": "dive"},
        {"key": "run", "at": "here", "scenes": ["Seabed"], "unless_tag": "no_surfacing",
         "program": "emerge"},
        {"key": "step", "tag": "deep", "scenes": ["Ice"], "program": "crack"},
    ]  # fmt: skip
    field = SimpleNamespace(
        manifest={"field": {"grid_size": 16, "tile_actions": actions}},
        game=game,
        _tile_keys=lambda: lambda x, y: tags.get((int(x // 16), int(y // 16)), set()),
    )
    act = FieldInputMixin._tile_action
    assert FieldInputMixin._tile_action_keys(field) == ["run"]
    assert act(field) and started == ["surf"]  # the tile faced comes first
    game.facing = "up"
    assert not act(field)  # deep water under the player, but no badge yet
    switches["badge"] = True
    assert act(field) and started[-1] == "dive"
    assert not act(field, "run")  # the other key works in its own scenes only
    game.scene.name = "Seabed"
    assert act(field, "run") and started[-1] == "emerge"
    player.get(Transform).x = player.get(Transform).y = 88.0  # under a roof of rock
    assert not act(field, "run")
    player.get(Transform).x = player.get(Transform).y = 8.0
    assert not act(field, "step")  # walked onto: no key, the tile stood on, its own scenes
    game.scene.name = "Ice"
    assert act(field, "step") and started[-1] == "crack"


def test_a_tile_can_be_set_counted_from_the_cell_the_player_stands_in():
    from asteria.core import Entity, Scene, Transform
    from asteria.events import WorldCommand
    from asteria.events.world_commands import WorldCommandRouter
    from asteria.runtime.session.field_play import FieldPlayMixin
    from asteria.runtime.session.world_commands import (
        WORLD_COMMAND_ARGUMENTS,
        _register_entity_commands,
    )

    assert "relative" in WORLD_COMMAND_ARGUMENTS["SET_TILE"]
    put = []

    class Session:
        scene = Scene("Ice")
        player = Entity("Player")
        field_tile_size = (16.0, 16.0)
        player_tile = FieldPlayMixin.player_tile

        def set_tile(self, layer, x, y, tile, *, permanent=False):
            put.append((layer, x, y, tile))

    Session.player.add_component(Transform(40.0, 72.0))  # cell (2, 4)
    router = WorldCommandRouter()
    _register_entity_commands(router, Session())
    router.dispatch(WorldCommand("SET_TILE", {"layer": "Floor", "tile": 7, "relative": True}))
    router.dispatch(
        WorldCommand("SET_TILE", {"layer": "Floor", "x": 1, "y": -1, "tile": 8, "relative": True})
    )
    router.dispatch(WorldCommand("SET_TILE", {"layer": "Floor", "x": 1, "y": 1, "tile": 9}))
    assert put == [("Floor", 2, 4, 7), ("Floor", 3, 3, 8), ("Floor", 1, 1, 9)]


def test_an_event_can_ask_what_tile_the_player_stands_on():
    from types import SimpleNamespace

    from asteria.core import Entity, Transform
    from asteria.runtime.session.field_play import FieldPlayMixin

    player = Entity("Player")
    player.add_component(Transform(24.0, 8.0))
    game = SimpleNamespace(
        player=player,
        tile_keys_at=lambda x, y: {"tag:deep"} if int(x // 16) == 1 else set(),
    )
    assert FieldPlayMixin.player_on_tile(game, "deep")
    assert not FieldPlayMixin.player_on_tile(game, "water")
    game.tile_keys_at = None
    assert not FieldPlayMixin.player_on_tile(game, "deep")


def test_the_action_key_reaches_over_a_counter():
    from types import SimpleNamespace

    from asteria.core import Entity, Scene, Transform
    from asteria.runtime.field.interaction import InteractionQuery
    from asteria.runtime.playtest.field_input import FieldInputMixin
    from asteria.runtime.scene.components import Interaction2DComponent

    scene = Scene("Shop")
    player = Entity("Player")
    player.add_component(Transform(8.0, 40.0))  # cell (0, 2); the counter is cell (0, 1)
    scene.add_entity(player)
    for name, x, y in (("Clerk", 8.0, 8.0), ("Shopper", 40.0, 24.0)):
        person = Entity(name)
        person.add_component(Transform(x, y))
        talk = Interaction2DComponent()
        talk.event_program_id, talk.range, talk.require_facing = name, 18.0, True
        person.add_component(talk)
        scene.add_entity(person)
    query = InteractionQuery()
    assert query.nearest(scene, player, "up") is None  # two cells off: too far
    field = SimpleNamespace(
        manifest={"field": {"grid_size": 16, "reach_over": "counter"}},
        game=SimpleNamespace(player=player, facing="up"),
        _tile_keys=lambda: lambda x, y: {"tag:counter"} if (x // 16, y // 16) == (0, 1) else set(),
    )
    origin = FieldInputMixin._reach_over(field)
    assert origin == (8.0, 24.0)
    assert query.nearest(scene, player, "up", origin).entity.name == "Clerk"
    field.game.facing = "left"  # no counter that way
    assert FieldInputMixin._reach_over(field) is None
    field.manifest["field"].pop("reach_over")
    field.game.facing = "up"
    assert FieldInputMixin._reach_over(field) is None  # a project that names no such tile
