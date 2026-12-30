"""D22 A10: the ARPG demo project and the generic features it needs - tile-map scenes in the
playable runtime (drawing, animation, walls), binding alternatives per class, the SET_CLASSES
event command, the skill tree screen, item costs, reshaped hitboxes, self-buff cues, fixed
rarities, brief loot names and projectile sprites."""

from pathlib import Path

import pytest

from asteria.core import Transform

ROOT = Path(__file__).resolve().parents[1] / "reference_projects" / "arpg_demo"


def _project():
    from asteria.project import Project
    from asteria.runtime.component_registry import default_component_registry

    return Project.load_json(ROOT / "project.asteria.json", default_component_registry())


@pytest.fixture
def demo(monkeypatch):
    """A headless PlayableTestRuntime on the ARPG demo, in the town, in play."""
    pytest.importorskip("pygame")
    import real_window

    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    if not real_window.enabled():
        monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
        monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    project = _project()
    rt = PlayableTestRuntime(
        project, project.game_start.instantiate(project), ROOT, width=960, height=540
    )
    rt.open()
    rt._ui_mode = "field"
    if real_window.enabled():
        real_window.set_stage(rt)
    yield rt
    rt.close()


def _frames(rt, count, events=()):
    for i in range(count):
        rt._frame(list(events) if i == 0 else [], 1 / 60)


def _key(rt, key, wait=3):
    pg = rt.pg
    for kind in (pg.KEYDOWN, pg.KEYUP):
        pg.event.post(pg.event.Event(kind, key=key, mod=0, unicode="", scancode=0))
        _frames(rt, 1, pg.event.get())
    _frames(rt, wait)


def _scene(project, prefix):
    return next(s for s in project.scenes() if s.name.startswith(prefix))


def _entity(scene, prefix):
    return next(e for e in scene.entities() if e.name.startswith(prefix))


# -- the project ----------------------------------------------------------------------------------
def test_the_demo_is_plain_project_data_with_three_tile_scenes():
    from asteria.runtime.action.play import combat_scene
    from asteria.runtime.field.tilemap_field import AssetResources, tilemap_binding

    project = _project()
    project.validate()
    assert [s.name for s in project.scenes()] == [
        "Hollowbrook",
        "Greenvale Fields",
        "Rustdeep Mine",
    ]
    views = [combat_scene(s).view for s in project.scenes()]
    assert views == ["topdown", "topdown", "side"]
    resources = AssetResources(project, ROOT)
    for scene in project.scenes():
        tilemap = resources.get(tilemap_binding(scene).tilemap_asset_id, "tilemap")
        assert any(layer.collision_enabled for layer in tilemap.layers)
    db = project.rpg_database
    assert {"warrior", "ranger", "mage"} <= set(db.classes)
    assert {"warrior_tree", "ranger_tree", "mage_tree", "attributes"} == set(db.progression_graphs)
    assert "wanderer" in db.equipment_sets and db.loot_rarities()["unique"].weight == 0
    assert (ROOT / "playable_assets" / "CREDITS.md").read_text(encoding="utf-8").count("CC0")


def test_the_tile_view_draws_the_map_animates_characters_and_follows_the_player(demo):
    view = demo.tile_view
    assert view is not None and view.scene_id == demo.game.scene.id
    _frames(demo, 3)
    centre = demo.screen.get_at((demo.width // 2, demo.height // 3))[:3]
    assert centre != (12, 14, 20)  # the map is drawn, not the empty background
    player = demo.game.player
    sx, sy = demo._field_screen_xy(*_xy(player))
    assert abs(sx - demo.width / 2) < 40 and abs(sy - demo.height / 2) < 40
    state = view._animated[player.id]
    assert state.clip == "idle_down"
    demo.game.player.get(Transform).x += 5  # moving -> the walk clip of its facing
    _frames(demo, 1)
    assert state.clip.startswith("walk_")


def _xy(entity):
    t = entity.get(Transform)
    return t.x, t.y


def test_tile_walls_block_the_player_and_projectiles(demo):
    from asteria.runtime.field.character_control import CharacterController2DComponent

    game = demo.game
    field = _scene(game.project, "Greenvale")
    game.transfer_player(field.id, 3.5 * 16, 23.5 * 16, facing="left")
    _frames(demo, 2)
    assert demo.tile_view.scene_id == field.id
    blocking = game._tile_blocking[field.id]
    assert blocking.collides_world_point(-1, 100)  # outside the map
    controller = game.player.get(CharacterController2DComponent)
    assert game._field_systems()["controllers"].extra_blocking is blocking
    assert game._field_systems()["projectiles"].tiles is blocking
    # walk up into the tree border: the player stops at the wall
    pg = demo.pg
    pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_w, mod=0, unicode="", scancode=0))
    _frames(demo, 1, pg.event.get())
    _frames(demo, 120)
    y = game.player.get(Transform).y
    assert y > 2 * 16 and not blocking.collides_world_point(game.player.get(Transform).x, y)
    assert controller.hit_wall or controller.hit_ceiling or y > 3 * 16


def test_a_trainer_changes_the_class_and_the_bindings_follow(demo):
    from asteria.runtime.field.character_control import CharacterController2DComponent

    game = demo.game
    hud_slots = lambda: [  # noqa: E731
        game.action_combat.bound_ability(game.player, value)
        for value in __import__("asteria.runtime.action.abilities", fromlist=["parse_bindings"])
        .parse_bindings(game.player.get(_action_type()).bindings)
        .values()
    ]
    assert hud_slots()[0] == "punch"  # an adventurer only knows how to punch
    trainer = _entity(game.scene, "Ranger Trainer")
    tx, ty = _xy(trainer)
    game.set_player_position(tx, ty - 18)
    game.player.get(CharacterController2DComponent).facing = "down"
    _key(demo, demo.pg.K_e)
    assert game.event_busy
    while game.event_busy:
        _key(demo, demo.pg.K_RETURN)
    assert game.save.rpg_state.actor_progression["hero"].active_class_ids == ("ranger",)
    assert hud_slots()[:4] == ["r_shot", "roll", "potion", ""]  # skill_1 not learned yet
    assert game.action_combat.use(game.player, "w_slash") == "not_known"


def _action_type():
    from asteria.runtime.action.abilities import ActionCombatComponent

    return ActionCombatComponent


def test_the_skill_tree_screen_learns_nodes_and_grants_skills(demo):
    from asteria.runtime.menus.skill_tree import actor_graphs

    game = demo.game
    game.set_classes("", ["mage"])
    db = game.project.rpg_database
    allocation = game.save.rpg_state.progression_allocations["hero"]
    progression = game.ensure_actor_progression("hero")
    assert actor_graphs(db, progression, allocation) == ["mage_tree", "attributes"]
    _key(demo, demo.pg.K_c)
    assert demo._ui_mode == "skills"
    _key(demo, demo.pg.K_RETURN)  # the first node: Flame Wave, which takes a free skill slot
    assert "m_flame_wave" in game.resolve_actor_build("hero").abilities
    assert game.ability_slots("hero")[0] == ("m_flame_wave",)
    demo._skill_tree.node_id = "m_inferno"  # deep in the build: its prerequisites are missing
    _key(demo, demo.pg.K_RETURN)
    assert "m_inferno" not in game.resolve_actor_build("hero", apply_slots=False).abilities
    assert "Cannot learn Inferno" in demo._skill_tree.message
    _key(demo, demo.pg.K_o)  # the shared Attributes tree
    assert demo._skill_tree.graph().graph_id == "attributes"
    _key(demo, demo.pg.K_c)
    assert demo._ui_mode == "field"


def test_set_classes_command_unlocks_and_activates(demo):
    from asteria.events import EventInstruction, EventProgram

    game = demo.game
    program = EventProgram(
        (
            EventInstruction(
                "WORLD", {"command": "SET_CLASSES", "args": {"class_ids": "warrior, ranger"}}
            ),
            EventInstruction("END"),
        )
    )
    game.project.event_programs.register("test.classes", program)
    from asteria.runtime.field.interaction import InteractionTrigger

    game.events.start_trigger(InteractionTrigger(game.player.id, "test.classes", "t"))
    game.update_events(0.0)
    state = game.save.rpg_state.actor_progression["hero"]
    assert state.active_class_ids == ("warrior", "ranger")
    assert {"warrior", "ranger"} <= set(state.unlocked_class_ids)
    with pytest.raises(Exception, match="unknown classes"):
        game.set_classes("", ["nope"])


def test_potions_are_items_an_ability_spends(demo):
    game = demo.game
    _frames(demo, 2)
    bag = game.save.rpg_state.inventory
    assert bag.count("potion") == 3
    state = game.combat.state(game.player)
    state.resources.set_current("hp", 20)
    assert game.action_combat.use(game.player, "potion") == "used"
    assert bag.count("potion") == 2
    _frames(demo, 200)
    assert state.resources.current("hp") > 20  # the healing state ticked
    bag.remove("potion", 2)
    game.action_combat.cooldowns.clear()
    assert game.action_combat.use(game.player, "potion") == "cost:item:potion"


def test_whirlwind_reshapes_the_hitbox_only_while_it_lasts(demo):
    from asteria.runtime.field.character_control import Hitbox2DComponent

    game = demo.game
    game.set_classes("", ["warrior"])
    for node in ("w_rend", "w_whirl"):
        game.allocate_progression("hero", "warrior_tree", node)
    hitbox = game.player.get(Hitbox2DComponent)
    before = (hitbox.width, hitbox.height, hitbox.offset_x)
    game.combat.state(game.player).resources.set_current("mp", 50)
    assert game.action_combat.use(game.player, "w_whirl") == "used"
    _frames(demo, 6)
    assert (hitbox.width, hitbox.height, hitbox.offset_x) == (56, 56, 0)
    _frames(demo, 60)
    assert (hitbox.width, hitbox.height, hitbox.offset_x) == before


def test_war_cry_puts_a_state_on_the_user(demo):
    game = demo.game
    game.set_classes("", ["warrior"])
    game.save.rpg_state.progression_allocations["hero"].grant("ap", 10)
    for node in ("w_cleave", "w_command", "w_command", "w_shout"):
        game.allocate_progression("hero", "warrior_tree", node)
    state = game.combat.state(game.player)
    power = game.combat.effective_stats(state).get("power")
    state.resources.set_current("mp", 50)
    assert game.action_combat.use(game.player, "w_shout") == "used"
    _frames(demo, 12)
    assert state.states.get("war_cry") is not None
    assert game.combat.effective_stats(state).get("power") > power


def test_uniques_and_set_pieces_keep_their_rarity_and_labels_stay_short():
    import random

    from asteria.rpg.items.loot import fixed_rarity, item_display_name, roll_equipment

    db = _project().rpg_database
    rng = random.Random(4)
    for item_id, rarity in (("cyclops_eye", "unique"), ("wanderer_coat", "set")):
        assert fixed_rarity(db.equipment[item_id]) == rarity
        rolled = roll_equipment(
            db.equipment[item_id],
            rng,
            item_level=9,
            rarities=db.loot_rarities(),
            affixes=db.affixes,
            luck=5.0,
            instance_id="x",
        )
        assert rolled.rarity == rarity
    legendary = roll_equipment(
        db.equipment["copper_ring"],
        rng,
        item_level=12,
        rarity_id="legendary",
        rarities=db.loot_rarities(),
        affixes=db.affixes,
        instance_id="y",
    )
    assert 5 <= len(legendary.rolled_affixes) <= 6
    brief = item_display_name(legendary, db.affixes, brief=True)
    assert len(brief.split(" of ")) <= 2 and "Copper Ring" in brief


def test_projectiles_with_a_sprite_are_drawn_turned_to_their_flight(demo):
    game = demo.game
    definition = game.project.gameplay_library.projectiles["arrow"]
    view = demo.tile_view
    right = view.projectile_image(definition, 100.0, 0.0)
    down = view.projectile_image(definition, 0.0, 100.0)
    assert right is not None and down is not None
    assert right.get_size() == (down.get_height(), down.get_width())


def test_the_side_view_mine_lets_the_player_stand_jump_and_climb(demo):
    from asteria.runtime.field.character_control import CharacterController2DComponent

    game = demo.game
    mine = _scene(game.project, "Rustdeep")
    game.transfer_player(mine.id, 4.5 * 18, 10 * 18, facing="right")
    _frames(demo, 90)
    controller = game.player.get(CharacterController2DComponent)
    assert controller.mode == "side" and controller.grounded
    ground_y = game.player.get(Transform).y
    _key(demo, demo.pg.K_SPACE, wait=8)
    assert game.player.get(Transform).y < ground_y - 4  # in the air
    _frames(demo, 60)
    assert controller.grounded
    ladder = _entity(mine, "Ladder")
    lx, ly = _xy(ladder)
    assert ly < ground_y  # the ladder leads up to the high walkway


def _assert_feet_on_the_ground(demo):
    """The player is grounded and the lowest row of its drawn figure is the bottom of its box
    (the top of what holds it up), within one world pixel."""
    from asteria.runtime.field.character_control import CharacterController2DComponent
    from asteria.runtime.scene.components import SpriteRenderer2D

    game = demo.game
    controller = game.player.get(CharacterController2DComponent)
    assert controller.grounded
    x, y = _xy(game.player)
    sx, floor = demo._field_screen_xy(x, y + controller.half_height)
    sx, floor = round(sx), round(floor)
    for entity, sprite in game.scene.query(SpriteRenderer2D):
        if entity is not game.player and entity.has(CharacterController2DComponent):
            sprite.visible = False  # enemies passing by are not the player's pixels
    shots = []
    for visible in (True, False):
        game.player.get(SpriteRenderer2D).visible = visible
        demo._frame([], 0.0)  # no time passes: the camera and the figure hold still
        shots.append(demo.screen.copy())
    zoom = demo.tile_view.camera.zoom
    rows = [
        row
        for row in range(max(0, floor - 60), min(demo.height, floor + 30))
        if any(
            shots[0].get_at((col, row)) != shots[1].get_at((col, row))
            for col in range(sx - 12, sx + 13)
        )
    ]
    assert rows, "the player is drawn"
    assert abs(rows[-1] + 1 - floor) < zoom  # the feet on the top, within one world pixel


@pytest.mark.parametrize(
    "tile_x, facing",
    [
        (7.5, "right"),  # the cave floor
        (7.5, "left"),
        (10.0, "left"),  # a one-way ledge
        (13.7, "right"),  # beside a step up
        (36.5, "right"),  # the wooden bridge
        (71.0, "left"),  # the high walkway
        (1.4, "right"),  # against the cave wall
    ],
)
def test_side_view_characters_are_drawn_standing_on_the_floor(demo, tile_x, facing):
    """The player stands on the bottom of its collision box (its place is the box's middle),
    on whatever holds it up: the lowest row of its drawn figure is the top of the floor, ledge
    or bridge, neither half a box above it nor sunk in (each facing has its own feet)."""
    game = demo.game
    mine = _scene(game.project, "Rustdeep")
    game.transfer_player(mine.id, tile_x * 18, 2 * 18, facing=facing)  # dropped onto it
    _frames(demo, 120)
    _assert_feet_on_the_ground(demo)


def _hold(demo, keys, frames):
    pg = demo.pg
    for key in keys:
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, mod=0, unicode="", scancode=0))
    _frames(demo, frames, pg.event.get())
    for key in keys:
        pg.event.post(pg.event.Event(pg.KEYUP, key=key, mod=0, unicode="", scancode=0))
    _frames(demo, 1, pg.event.get())


@pytest.mark.parametrize("move", ["jump", "walk off a ledge", "jump up a step"])
def test_side_view_feet_land_back_on_the_ground_after_moving(demo, move):
    """After a jump on the spot, a walk off a one-way ledge's end down to the floor, or a jump
    up a step, the player stands on what caught it with its feet on its top."""
    from asteria.runtime.field.character_control import CharacterController2DComponent

    game, pg = demo.game, demo.pg
    mine = _scene(game.project, "Rustdeep")
    # the floor; the first one-way ledge (tiles 8 - 12); below the first step up (tile 14)
    tile_x = {"jump": 7.5, "walk off a ledge": 11.0, "jump up a step": 14.6}[move]
    game.transfer_player(mine.id, tile_x * 18, 2 * 18, facing="right")
    _frames(demo, 90)
    controller = game.player.get(CharacterController2DComponent)
    y0 = game.player.get(Transform).y
    if move == "jump":
        _hold(demo, (pg.K_SPACE,), 2)
    elif move == "walk off a ledge":
        _hold(demo, (pg.K_d,), 40)
    else:
        _hold(demo, (pg.K_a, pg.K_SPACE), 30)
    _frames(demo, 90)
    y1 = game.player.get(Transform).y
    if move == "walk off a ledge":
        assert y1 > y0 + 18  # it came down
    elif move == "jump up a step":
        assert y1 < y0 - 9  # it went up onto the step
    assert controller.grounded
    _assert_feet_on_the_ground(demo)


def _pixels_in_walls(demo, entity):
    """How many of ``entity``'s drawn pixels show over solid map tiles (no time passes)."""
    from asteria.runtime.scene.components import SpriteRenderer2D

    sprite = entity.get(SpriteRenderer2D)
    shots = []
    for visible in (True, False):
        sprite.visible = visible
        demo._frame([], 0.0)
        shots.append(demo.screen.copy())
    sprite.visible = True
    view = demo.tile_view
    cam = view.camera
    sx, sy = demo._field_screen_xy(*_xy(entity))
    count = 0
    for row in range(max(0, int(sy) - 90), min(demo.height, int(sy) + 60), 2):
        for col in range(max(0, int(sx) - 90), min(demo.width, int(sx) + 90), 2):
            if shots[0].get_at((col, row)) != shots[1].get_at((col, row)):
                wx, wy = cam.x + (col + 0.5) / cam.zoom, cam.y + (row + 0.5) / cam.zoom
                count += view.blocking.collides_world_point(wx, wy)
    return count


@pytest.mark.parametrize("mode, covered", [("auto", True), ("always", True), ("never", False)])
def test_a_sword_swung_at_a_wall_stops_at_its_face(demo, mode, covered):
    """Side view: walls are drawn over the parts of a character reaching into them - the swing
    against the cave wall shows no pixel inside the wall (``never`` draws them, as before)."""
    from asteria.runtime.action.play import combat_scene

    game, pg = demo.game, demo.pg
    mine = _scene(game.project, "Rustdeep")
    game.transfer_player(mine.id, 2.0 * 18, 2 * 18, facing="left")
    _frames(demo, 90)
    combat_scene(game.scene).walls_cover_characters = mode
    pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_a, mod=0, unicode="", scancode=0))
    _frames(demo, 20, pg.event.get())  # pressed against the wall
    pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_j, mod=0, unicode="", scancode=0))
    _frames(demo, 1, pg.event.get())
    worst = 0
    for _ in range(10):
        _frames(demo, 2)
        worst = max(worst, _pixels_in_walls(demo, game.player))
    assert (worst == 0) is covered


def test_walls_cover_characters_in_side_view_unless_set_otherwise():
    from asteria.runtime.action.play import CombatSceneComponent, walls_cover_characters

    settings = CombatSceneComponent()
    assert settings.walls_cover_characters == "auto"
    assert not walls_cover_characters(settings)  # top-down: characters stand in front of walls
    settings.view = "side"
    assert walls_cover_characters(settings)
    settings.walls_cover_characters = "never"
    assert not walls_cover_characters(settings)
    settings.view, settings.walls_cover_characters = "topdown", "always"
    assert walls_cover_characters(settings)
    assert not walls_cover_characters(None)


def test_no_character_starts_or_ends_up_inside_a_wall(demo):
    """Every character's box is clear of the map's walls where it is placed and after the
    scene has run a while (one placed into the floor could not move at all)."""
    from asteria.runtime.field.character_control import CharacterController2DComponent

    game = demo.game
    start = {  # an open spot in each scene for the player
        "Hollowbrook": _xy(game.player),
        "Greenvale Fields": (14 * 16, 23.5 * 16),
        "Rustdeep Mine": (4.5 * 18, 10 * 18),
    }
    for scene in game.project.scenes():
        game.transfer_player(scene.id, *start[scene.name], facing="down")
        stuck = []
        for when in ("placed", "after a while"):
            _frames(demo, 1 if when == "placed" else 240)
            blocking = demo.tile_view.blocking
            for entity, box in game.scene.query(CharacterController2DComponent):
                if entity is game.player and when == "placed":
                    continue  # put down by the transfer, not by the author
                x, y = _xy(entity)
                hw, hh = box.half_width - 0.5, box.half_height - 0.5
                corners = [(x + dx * hw, y + dy * hh) for dx in (-1, 1) for dy in (-1, 1)]
                if any(blocking.collides_world_point(cx, cy) for cx, cy in corners):
                    stuck.append((scene.name, entity.name, when))
        assert not stuck


def test_side_view_monsters_stand_on_the_ground_unless_they_fly(demo):
    """In the mine every monster with gravity is on the ground once it has settled; only the
    ones made to fly (no gravity) are in the air, and those show no shadow under them."""
    from asteria.runtime.field.character_control import CharacterController2DComponent
    from asteria.runtime.scene.components import SpriteRenderer2D

    game = demo.game
    mine = _scene(game.project, "Rustdeep")
    game.transfer_player(mine.id, 4.5 * 18, 10 * 18, facing="right")  # far from them all
    _frames(demo, 60)
    fliers, floating = [], []
    for entity, controller in game.scene.query(CharacterController2DComponent):
        if entity is game.player:
            continue
        if controller.gravity <= 0:
            fliers.append(entity.name)
        elif not controller.grounded:
            floating.append(entity.name)
    assert not floating
    assert fliers and all(name.startswith("Cave Bat") for name in fliers)
    bat = _entity(game.scene, "Cave Bat").get(SpriteRenderer2D)
    sheet = demo.tile_view.resources.get(bat.sprite_sheet_asset_id, "sprite_sheet")
    picture = demo.tile_view._texture(sheet.texture.asset_id)
    see_through_dark = 0
    for y in range(0, picture.get_height(), 2):
        for x in range(0, picture.get_width(), 2):
            r, g, b, a = picture.get_at((x, y))
            see_through_dark += 0 < a < 255 and r + g + b < 60
    assert see_through_dark == 0  # no drawn ground shadow on a flier


def test_particle_effects_and_text_use_the_tile_scenes_camera_and_are_cached(demo):
    from asteria.presentation.visuals.particles import ParticleSystem, preset

    game = demo.game
    field = _scene(game.project, "Greenvale")
    game.transfer_player(field.id, 36 * 16, 28 * 16, facing="right")
    _frames(demo, 3)
    px, py = _xy(game.player)
    definition = preset("fire", "t")
    demo.field_effects._play_particles(definition, {"x": px, "y": py}, game.scene, game.player)
    drawn = []
    original = demo.particle_drawer.draw

    def spy(surface, systems, to_screen, pixels_per_unit, **kw):
        drawn.append((to_screen(px, py), pixels_per_unit))
        return original(surface, systems, to_screen, pixels_per_unit, **kw)

    demo.particle_drawer.draw = spy
    _frames(demo, 2)
    (sx, sy), ppu = drawn[-1]
    assert abs(sx - demo.width / 2) < 40 and abs(sy - demo.height / 2) < 40  # on the player
    assert ppu == demo.tile_view.camera.zoom  # the tile camera's scale, not 3 x that
    before = len(demo._text_cache)
    _frames(demo, 5)
    assert len(demo._text_cache) == before  # the HUD text of a still frame is not re-rendered
    assert demo.tile_view is demo.tile_view
    assert ParticleSystem is not None


def test_a_huge_map_costs_only_what_the_camera_sees(monkeypatch, tmp_path):
    """A 640 x 640 tile world (a 10240 px square: a pre-rendered picture would be ~400 MB) loads
    at once, draws from a bounded number of chunk surfaces, and its walls still work."""
    import json
    import shutil
    import time

    pytest.importorskip("pygame")
    import real_window

    from asteria.runtime.field.tile_scene_view import CHUNK_CACHE
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    root = tmp_path / "game"
    shutil.copytree(ROOT, root)
    path = root / "playable_assets" / "tilesets" / "field_map.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    ground = data["layers"][0]
    template = ground["chunks"][0]
    tiles = list(template["tiles"])
    side = 40  # chunks per side
    ground["chunks"] = [
        {"chunk_x": x, "chunk_y": y, "width": 16, "height": 16, "tiles": tiles}
        for x in range(side)
        for y in range(side)
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    if not real_window.enabled():
        monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
        monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    project = _project()
    rt = PlayableTestRuntime(
        project, project.game_start.instantiate(project), root, width=960, height=540
    )
    rt.open()
    rt._ui_mode = "field"
    field = _scene(project, "Greenvale")
    started = time.perf_counter()
    rt.game.transfer_player(field.id, 300 * 16, 300 * 16, facing="down")
    _frames(rt, 3)
    assert time.perf_counter() - started < 5.0
    view = rt.tile_view
    assert view.bounds[2] == side * 16 * 16 and view.bounds[3] == side * 16 * 16
    for i in range(40):  # walk far across the map: chunks come and go, the cache stays bounded
        rt.game.set_player_position(300 * 16 + i * 150, 300 * 16 + i * 90)
        _frames(rt, 1)
    assert len(view._chunk_cache) <= CHUNK_CACHE
    assert view.blocking.collides_world_point(-5, 100)  # the map's edge still blocks
    assert not view.blocking.collides_world_point(5000, 5000)
    rt.close()


def test_the_bag_grid_compares_stats_equips_unequips_and_shows_the_set(demo):
    import random

    from asteria.rpg.items.loot import roll_equipment
    from asteria.runtime.menus.bag import BagScreen, compare

    game = demo.game
    db = game.project.rpg_database
    rng = random.Random(2)
    for item_id, rarity in (
        ("short_sword", "magic"),
        ("war_axe", "rare"),
        ("wanderer_hood", None),
        ("wanderer_coat", None),
    ):
        game.save.rpg_state.equipment_bag.append(
            roll_equipment(
                db.equipment[item_id],
                rng,
                item_level=6,
                rarity_id=rarity,
                rarities=db.loot_rarities(),
                affixes=db.affixes,
                instance_id=f"t:{item_id}",
            )
        )
    _key(demo, demo.pg.K_b)
    assert demo._ui_mode == "bag" and isinstance(demo._bag_screen, BagScreen)
    screen = demo._bag_screen
    assert screen.selected()[0].equipment.equipment_id == "short_sword"
    _key(demo, demo.pg.K_RETURN)  # wear the sword
    assert [i.equipment.equipment_id for i in game.save.rpg_state.loadouts["hero"].equipped()] == [
        "short_sword"
    ]
    # the axe (now first in the bag) is compared with the sword in the same slot
    axe = screen.selected()[0]
    assert axe.equipment.equipment_id == "war_axe"
    lines = compare(axe, screen.worn_in("weapon"))
    deltas = {stat: delta for stat, _value, delta, _op in lines}
    assert deltas["power"] is not None
    _frames(demo, 2)  # the tooltip draws
    # set pieces: the tooltip knows the set and how many are worn
    assert screen.set_info(axe)[0] is None  # the axe belongs to no set
    _key(demo, demo.pg.K_RIGHT)  # the hood
    definition, have, bonuses = screen.set_info(screen.selected()[0])
    assert definition.set_id == "wanderer" and have == 0 and [p for p, _ in bonuses] == [2, 3]
    _key(demo, demo.pg.K_RETURN)  # wear the hood
    assert screen.set_info(screen.selected()[0])[1] == 1
    # up into the worn strip, Enter takes the sword off again
    _key(demo, demo.pg.K_UP)
    assert screen.in_worn
    screen.worn_index = [slot for slot, _ in screen.worn_slots()].index("weapon")
    worn_before = len(game.save.rpg_state.loadouts["hero"].equipped())
    _key(demo, demo.pg.K_RETURN)
    assert len(game.save.rpg_state.loadouts["hero"].equipped()) == worn_before - 1
    _key(demo, demo.pg.K_b)
    assert demo._ui_mode == "field"


def test_class_looks_swap_with_the_class_and_the_camera_looks_ahead(demo):
    from asteria.runtime.field.actor_link import ClassAppearanceComponent
    from asteria.runtime.field.character_control import CharacterController2DComponent
    from asteria.runtime.scene.components import Animator2DComponent, SpriteRenderer2D

    game = demo.game
    player = game.player
    looks = player.get(ClassAppearanceComponent).parsed()
    assert set(looks) == {"warrior", "ranger", "mage"}
    sprite, animator = player.get(SpriteRenderer2D), player.get(Animator2DComponent)
    for class_id in ("warrior", "mage", "ranger"):
        game.set_classes("", [class_id])
        _frames(demo, 3)
        assert (sprite.sprite_sheet_asset_id, animator.clip_set_id) == looks[class_id]
        assert demo.tile_view._animated[player.id].clip_set_id == looks[class_id][1]
    # look-ahead: facing right pushes the camera to the right of the player, left to the left
    controller = player.get(CharacterController2DComponent)
    view = demo.tile_view
    centre = lambda: view.camera.x + view.width / view.camera.zoom / 2 - _xy(player)[0]  # noqa: E731
    controller.facing = "right"
    _frames(demo, 120)
    ahead_right = centre()
    controller.facing = "left"
    _frames(demo, 120)
    ahead_left = centre()
    assert ahead_right > 20 > -20 > ahead_left


def test_parallax_layers_scroll_slower_than_the_camera(demo):
    from asteria.runtime.scene.components import ParallaxBackground2DComponent

    game = demo.game
    mine = _scene(game.project, "Rustdeep")
    game.transfer_player(mine.id, 6 * 18, 10 * 18, facing="right")
    _frames(demo, 5)
    view = demo.tile_view
    layers = [c for _, c in game.scene.query(ParallaxBackground2DComponent)]
    assert sorted(c.factor_x for c in layers) == [0.12, 0.3]
    pg = demo.pg
    zoom = view.camera.zoom

    def render(camera_x):
        view.camera.x = camera_x
        surface = pg.Surface((view.width, view.height))
        surface.fill((0, 0, 0))
        view._parallax(surface)
        return surface

    def mismatches(a, b, shift):
        """Sample points where ``b`` does not show what ``a`` showed ``shift`` px to the right."""
        return sum(
            a.get_at((x, y)) != b.get_at((x - shift, y))
            for y in range(0, view.height, 3)
            for x in range(shift + 4, view.width - 4, 5)
        )

    for layer in layers:
        for other in layers:
            other.visible = other is layer  # one layer at a time
        a, b = render(100.0), render(200.0)
        expected = round(100.0 * layer.factor_x * zoom)
        best = min(range(0, 130), key=lambda shift: (mismatches(a, b, shift), shift))
        assert best == expected, (layer.factor_x, best, expected)


def test_the_demo_map_can_be_edited_undone_saved_and_the_walls_change_in_play(
    tmp_path, monkeypatch
):
    """The editor's tile commands work on the demo's maps: paint a wall into the collision layer,
    undo and redo, save, reopen - and the playable runtime then collides with the new wall."""
    import shutil

    from asteria.editor import EditorDocument
    from asteria.editor.assets.resource_resolver import resolve_project_resources
    from asteria.editor.project.storage import load_document, save_document
    from asteria.editor.scene.tile_edit import build_paint_command, tile_at
    from asteria.runtime.component_registry import default_component_registry
    from asteria.runtime.field.tilemap_field import tilemap_binding

    root = tmp_path / "game"
    shutil.copytree(ROOT, root)
    project_path = root / "project.asteria.json"
    document = EditorDocument()
    load_document(document, project_path)
    resolve_project_resources(document)
    town = next(s for s in document.project.scenes() if s.name == "Hollowbrook")
    tilemap_id = tilemap_binding(town).tilemap_asset_id
    tilemap = document.asset_views.tilemap(tilemap_id)
    collision = next(layer for layer in tilemap.layers if layer.collision_enabled)
    blocker = max(
        t for layer in tilemap.layers for chunk in layer.chunks.values() for t in chunk.tiles
    )
    x, y = 19, 12  # the plaza, next to where the player starts
    assert tile_at(tilemap, collision, x, y) == -1
    command = build_paint_command(tilemap, collision, ((x, y),), blocker)
    document.execute(command)
    assert tile_at(tilemap, collision, x, y) == blocker
    document.undo()
    assert tile_at(tilemap, collision, x, y) == -1
    document.redo()
    assert tile_at(tilemap, collision, x, y) == blocker
    save_document(document)

    pytest.importorskip("pygame")
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    from asteria.project import Project
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    project = Project.load_json(project_path, default_component_registry())
    rt = PlayableTestRuntime(
        project, project.game_start.instantiate(project), root, width=960, height=540
    )
    rt.open()
    rt._ui_mode = "field"
    _frames(rt, 3)
    wall = rt.tile_view.blocking
    assert wall.collides_world_point((x + 0.5) * 16, (y + 0.5) * 16)  # the painted wall blocks
    assert not wall.collides_world_point((x + 2.5) * 16, (y + 0.5) * 16)  # its neighbour does not
    rt.close()


def test_the_hud_shows_keycaps_orbs_statuses_and_item_counts(demo):
    from asteria.runtime.action.hud import active_statuses, key_label, state_kind

    game = demo.game
    # keys come from the project's input map, not from the HUD
    assert key_label(demo, "attack") == "J"
    assert key_label(demo, "dodge") in ("K", "SHIFT")
    assert key_label(demo, "skill_2") == "2"
    game.set_classes("", ["warrior"])
    state = game.combat.state(game.player)
    for state_id in ("healing", "war_cry", "burning", "chilled"):
        assert game.combat.apply_state(game.player, state_id)
    kinds = {s["id"]: s["kind"] for s in active_statuses(game, state)}
    assert kinds == {
        "healing": "buff",
        "war_cry": "buff",
        "burning": "debuff",
        "chilled": "debuff",
    }
    library = game.project.gameplay_library.states
    assert state_kind(library.get("burning")) == "debuff"
    entry = next(s for s in active_statuses(game, state) if s["id"] == "war_cry")
    assert entry["abbr"] == "WC" and 0 < entry["remaining"] <= entry["total"]
    state.resources.set_current("hp", 70)
    badges = []
    hud = demo.action_hud.bottom
    original = hud._badge
    hud._badge = lambda rt, x, y, text, *a, **k: (
        badges.append(text),
        original(rt, x, y, text, *a, **k),
    )
    _frames(demo, 3)
    assert "3" in badges  # the potion's item count sits in a corner badge
    assert hud.hint_left < hud.HINT_SECONDS  # the control hint is counting down


def test_states_and_abilities_carry_a_name_and_an_icon(demo):
    from asteria.gameplay.abilities import AbilityDefinition
    from asteria.gameplay.states import StateDefinition
    from asteria.runtime.action.hud import active_statuses

    library = demo.game.project.gameplay_library
    burning = library.states.get("burning")
    assert burning.display_name == "Burning" and burning.icon_id
    slash = library.abilities.get("w_slash")
    assert slash.display_name == "Slash" and slash.icon_id
    for definition in (burning, slash):  # data round trip keeps both
        again = type(definition).from_data(definition.to_data())
        assert (again.display_name, again.icon_id) == (definition.display_name, definition.icon_id)
    # data written before the fields existed still loads, and does not write them back
    plain = StateDefinition("plain", 2.0)
    assert "icon_id" not in plain.to_data() and "display_name" not in plain.to_data()
    assert StateDefinition.from_data(plain.to_data()).icon_id == ""
    assert "icon_id" not in AbilityDefinition("plain").to_data()
    game = demo.game
    game.set_classes("", ["warrior"])
    assert game.combat.apply_state(game.player, "burning")
    entry = active_statuses(game, game.combat.state(game.player))[0]
    assert entry["name"] == "Burning" and entry["icon"] == burning.icon_id


def test_enemies_show_their_statuses_as_pips_over_the_bar(demo):
    from asteria.runtime.action import hud as hud_bottom
    from asteria.runtime.action import play as action_play
    from asteria.runtime.action.combat import CombatantComponent

    game = demo.game
    game.set_classes("", ["warrior"])
    field = _scene(game.project, "Greenvale")
    game.transfer_player(field.id, 36 * 16, 28 * 16, facing="right")
    _frames(demo, 3)
    enemy = next(
        e
        for e, c in game.scene.query(CombatantComponent)
        if e is not game.player and c.team != "player" and c.state is not None
    )
    assert game.combat.apply_state(enemy, "burning")
    rows = []
    real = hud_bottom.draw_status_pips

    def spy(rt, x, y, entries, **kw):
        rows.append([e["id"] for e in entries])
        return real(rt, x, y, entries, **kw)

    action_play.draw_status_pips = spy  # where the HUD looks it up
    try:
        _frames(demo, 3)
    finally:
        action_play.draw_status_pips = real
    assert ["burning"] in rows


def test_the_editor_edits_a_status_name_and_icon_and_undoes_it():
    from asteria.editor import EditorDocument
    from asteria.editor.rpg.integrated_authoring import IntegratedAuthoringControllers

    project = _project()
    document = EditorDocument()
    document.set_project(project)
    categories = {
        a.category_id: a for a in IntegratedAuthoringControllers(document).rpg_categories()
    }
    for category, key in (("states", "burning"), ("abilities", "w_slash")):
        adapter = categories[category]
        data = adapter.encode(adapter.get(key))
        before = (data.get("display_name"), data.get("icon_id"))
        data["display_name"], data["icon_id"] = "Renamed", "icons/potion.png"
        adapter.edit(key, adapter.decode(data))
        changed = adapter.get(key)
        assert (changed.display_name, changed.icon_id) == ("Renamed", "icons/potion.png")
        document.undo()
        restored = adapter.get(key)
        assert (restored.display_name, restored.icon_id) == before


def test_a_cooldown_goes_dark_and_a_wedge_turns_clockwise_to_bright_with_a_ready_flash(demo):
    from asteria.runtime.action.hud import BottomHud

    pg, screen = demo.pg, demo.screen
    hud = BottomHud()
    rect = pg.Rect(100, 100, 60, 60)

    def brightness(x, y):
        return sum(screen.get_at((x, y))[:3])

    def painted(done):
        screen.fill((200, 200, 200))
        hud._sweep(demo, rect, done)
        return {
            "top_right": brightness(rect.centerx + 18, rect.centery - 18),
            "bottom_right": brightness(rect.centerx + 18, rect.centery + 18),
            "bottom_left": brightness(rect.centerx - 18, rect.centery + 18),
            "top_left": brightness(rect.centerx - 18, rect.centery - 18),
        }

    start = painted(0.0)
    assert max(start.values()) < 300  # everything dark
    quarter = painted(0.3)  # past the first quarter: the top right quadrant is bright
    assert quarter["top_right"] > 500 and quarter["bottom_right"] < 300
    half = painted(0.6)
    assert half["bottom_right"] > 500 and half["bottom_left"] < 300
    assert painted(0.99)["top_left"] > 500  # the last wedge reaches the top left
    # the ready flash: cooling > 0 then 0 starts it, and tick() fades it out
    hud._flash["x"] = hud.FLASH_SECONDS
    hud.tick(hud.FLASH_SECONDS + 0.01)
    assert "x" not in hud._flash


def test_the_locked_target_frame_shows_status_names_and_time(demo):
    from asteria.runtime.action import hud as hud_bottom
    from asteria.runtime.action.abilities import ActionCombatComponent
    from asteria.runtime.action.combat import CombatantComponent

    game = demo.game
    game.set_classes("", ["warrior"])
    field = _scene(game.project, "Greenvale")
    game.transfer_player(field.id, 36 * 16, 28 * 16, facing="right")
    _frames(demo, 3)
    from asteria.core import world_position

    px, py = world_position(game.player)
    enemy = min(
        (
            e
            for e, c in game.scene.query(CombatantComponent)
            if e is not game.player and c.team != "player"
        ),
        key=lambda e: (world_position(e)[0] - px) ** 2 + (world_position(e)[1] - py) ** 2,
    )
    assert game.combat.apply_state(enemy, "burning")
    assert game.combat.apply_state(enemy, "chilled")
    game.player.get(ActionCombatComponent).lock_target_id = enemy.id
    texts = []
    original = demo.text

    def spy(text, *a, **k):
        texts.append(str(text))
        return original(text, *a, **k)

    demo.text = spy
    _frames(demo, 2)
    del demo.text
    assert enemy.name in texts and "Burning" in texts and "Chilled" in texts
    assert hud_bottom.draw_target_frame is not None


@pytest.mark.parametrize("facing", ("right", "up", "left", "down"))
def test_the_blow_lands_on_the_frame_the_slash_appears(demo, facing):
    from asteria.runtime.action.combat import CombatantComponent

    game, pg = demo.game, demo.pg
    game.set_classes("", ["warrior"])
    field = _scene(game.project, "Greenvale")
    game.transfer_player(field.id, 36 * 16, 28 * 16, facing=facing)
    _frames(demo, 3)
    enemy = next(
        e
        for e, c in game.scene.query(CombatantComponent)
        if e is not game.player and c.team != "player" and c.state is not None
    )
    hero, foe = game.player.get(Transform), enemy.get(Transform)
    near = {"right": (20, 0), "left": (-20, 0), "up": (0, -20), "down": (0, 20)}[facing]
    foe.x, foe.y = hero.x + near[0], hero.y + near[1]
    _frames(demo, 1)
    before = game.combat.state(enemy).resources.current("hp")
    pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_j, mod=0, unicode="", scancode=0))
    events = pg.event.get()
    state = demo.tile_view._animated[game.player.id]
    slash = hurt = None
    for frame in range(16):
        foe.x, foe.y = hero.x + near[0], hero.y + near[1]
        demo._frame(events if frame == 0 else [], 1 / 60)
        keys = state.clips.clips[f"attack_{facing}"].keyframes
        lowest = min(key.frame_index for key in keys)
        if slash is None and state.clip == f"attack_{facing}":
            if state.frame() == lowest + 2:
                slash = frame
        if hurt is None and game.combat.state(enemy).resources.current("hp") < before:
            hurt = frame
    assert slash is not None and slash == hurt


def _animated():
    from types import SimpleNamespace

    from asteria.runtime.field.tile_scene_view import _Animated

    def clip(*frames):
        keys = [SimpleNamespace(duration=0.1, frame_index=f) for f in frames]
        return SimpleNamespace(keyframes=keys, loop=False)

    clips = {
        "idle_right": clip(0),
        "walk_right": clip(1),
        "attack_right": clip(10, 11),
        "attack2_right": clip(20, 21, 22),
    }
    return _Animated(SimpleNamespace(clips=clips))


def test_a_skill_plays_the_strip_it_asks_for():
    state = _animated()
    state.update(0.01, (0, 0), "right", "attack2", action_time=0.01)
    assert state.clip == "attack2_right"
    state.update(0.01, (0, 0), "right", True, action_time=0.02)
    assert state.clip == "attack_right"  # a plain swing
    state.update(0.01, (0, 0), "right", "nothing_like_it", action_time=0.03)
    assert state.clip == "attack_right"  # a look without that strip swings what it has


def test_the_next_blow_of_a_combo_swings_again():
    state = _animated()
    state.update(0.15, (0, 0), "right", "attack", action_time=0.15)
    assert state.frame() == 11
    state.update(0.01, (0, 0), "right", "attack", action_time=0.01)  # the next action began
    assert state.frame() == 10


def test_a_short_action_shows_all_of_its_picture_unless_the_figure_walks_off():
    state = _animated()
    state.update(0.05, (0, 0), "right", "attack2", action_time=0.05)
    state.update(0.1, (0, 0), "right", "")  # a shout ends at once
    assert state.clip == "attack2_right"
    state.update(0.5, (0, 0), "right", "")
    assert state.clip == "idle_right"
    state = _animated()
    state.update(0.05, (0, 0), "right", "attack2", action_time=0.05)
    state.update(0.05, (5, 0), "right", "")
    assert state.clip == "walk_right"


def test_an_action_waits_for_its_animation_cue_before_it_swings():
    from asteria.gameplay.action_timeline import ActionCue, ActionTimeline
    from asteria.runtime.field.entity_actions import _Running, action_clip

    timed = ActionTimeline("t", [ActionCue("a", 0.3, "animation", {"clip": "attack2"})])
    run = _Running(timed)
    assert action_clip(run) == ""
    run.clip = "attack2"
    assert action_clip(run) == "attack2"
    assert action_clip(_Running(ActionTimeline("plain", []))) == "attack"  # no cue: plain swing
    assert action_clip(None) == ""
