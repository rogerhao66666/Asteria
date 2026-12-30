"""Tile-map scenes in the playable runtime (D22 A10): canonical TileMap scenes drawn with
pygame.

``TileSceneView`` loads the scene's ``TileMap2D`` binding through the project's asset records
(tile map -> tileset -> sprite sheet -> texture). The layers below characters (order < 100) and
above them (order >= 100) are drawn chunk by chunk: a chunk is rendered the first time it is seen
and kept in a bounded cache, so a map of any size costs only what the camera can see. Each frame
shows the camera's part of them scaled to the screen (nearest-neighbour: pixel art stays
crisp). Every entity with a
``SpriteRenderer2D`` is drawn on its feet, sorted by depth; entities with an ``Animator2D`` whose
clip set has ``idle_*`` / ``walk_*`` clips for the four facings animate from their own movement
and facing (a controller's facing when they have one), and play ``attack_<facing>`` while an
action timeline runs on them. A side-view character (a ``CharacterController2D`` in ``side`` mode)
stands on the bottom of its collision box, where the floor holds it, not on its middle.

The view also hands the session the map's collision (``collision_enabled`` layers, the map edge
blocks) so controllers, AI and projectiles respect walls. Nothing here is tied to one game or art
style.
"""

from __future__ import annotations

from math import atan2, degrees, exp, floor

from asteria.core import Transform
from asteria.graphics.scaling import resized
from asteria.graphics.tilemap import TileChunk, TileLayer, TileMap
from asteria.runtime.action.play import walls_cover_characters
from asteria.runtime.field.actor_link import ClassAppearanceComponent
from asteria.runtime.field.character_control import CharacterController2DComponent, feet_y
from asteria.runtime.field.entity_actions import action_clip
from asteria.runtime.field.grid_actors import GridMover2DComponent
from asteria.runtime.field.map_rules import tile_area_keys
from asteria.runtime.field.tile_query import TileMapQuery
from asteria.runtime.field.tile_rows import row_fits
from asteria.runtime.field.tilemap_field import AssetResources, tilemap_binding
from asteria.runtime.scene.camera import Camera2D
from asteria.runtime.scene.components import (
    Animator2DComponent,
    Camera2DComponent,
    ParallaxBackground2DComponent,
    SpriteRenderer2D,
)
from asteria.runtime.scene.skeleton_component import (
    SkeletonAnimation2DComponent,
    SkeletonSceneRuntime,
)

DIRECTIONS = ("down", "left", "right", "up")
DIRECTIONS_8 = ("down", "down_left", "left", "up_left", "up", "up_right", "right", "down_right")
_OCTANT_FACINGS = (
    "right",
    "down_right",
    "down",
    "down_left",
    "left",
    "up_left",
    "up",
    "up_right",
)
_CARDINAL_OF = {
    "down": "down",
    "up": "up",
    "left": "left",
    "right": "right",
    "down_left": "left",
    "down_right": "right",
    "up_left": "left",
    "up_right": "right",
}
CHUNK_CACHE = 192  # chunks kept rendered (about 50 MB of 16 x 16 tile chunks of 16 px tiles)


def _facing_8dir(dx, dy):
    """Map a non-zero movement delta (dx, dy) (+y down) to an 8-way compass facing."""
    angle = degrees(atan2(dy, dx))
    if angle < 0:
        angle += 360.0
    return _OCTANT_FACINGS[int((angle + 22.5) // 45.0) % 8]


class MapBlocking:
    """Tile collision plus the map's edge, as a ``collides_world_point`` query. The collision
    layers are picked once; a point test is a few dictionary lookups."""

    def __init__(self, query, bounds):
        self.query, self.bounds = query, bounds
        self._layers = [
            layer for layer in query.tilemap.ordered_layers() if layer.collision_enabled
        ]
        tilemap = query.tilemap
        self._tile = (tilemap.tile_width, tilemap.tile_height)
        self._chunk = (tilemap.chunk_width, tilemap.chunk_height)

    def collides_world_point(self, x, y):
        x0, y0, x1, y1 = self.bounds
        if not (x0 <= x < x1 and y0 <= y < y1):
            return True
        tx, ty = floor(x / self._tile[0]), floor(y / self._tile[1])
        cx, cy = tx // self._chunk[0], ty // self._chunk[1]
        index = (ty - cy * self._chunk[1]) * self._chunk[0] + (tx - cx * self._chunk[0])
        for layer in self._layers:  # inline, not solid_tile(): every controller calls this
            chunk = layer.chunks.get((cx, cy))
            if chunk is not None and chunk.tiles[index] != -1:
                return True
        return False

    def solid_tile(self, tx, ty):
        """Whether the tile at column ``tx``, row ``ty`` is on a collision layer (the map's edge
        is not a tile: outside it, ``False``)."""
        cx, cy = tx // self._chunk[0], ty // self._chunk[1]
        index = (ty - cy * self._chunk[1]) * self._chunk[0] + (tx - cx * self._chunk[0])
        for layer in self._layers:
            chunk = layer.chunks.get((cx, cy))
            if chunk is not None and chunk.tiles[index] != -1:
                return True
        return False


class _Animated:
    """Directional idle / walk / attack clips of one entity, driven by its movement and facing.
    Automatically upgrades to 8-direction clips when ``idle_*`` / ``walk_*`` exist for all 8
    compass facings (``down``, ``down_left``, ``left``, ``up_left``, ``up``, ``up_right``,
    ``right``, ``down_right``)."""

    def __init__(self, clips, clip_set_id=""):
        self.clips = clips
        self.clip_set_id = clip_set_id
        self.eight_dir = all(
            f"{kind}_{d}" in clips.clips for kind in ("idle", "walk") for d in DIRECTIONS_8
        )
        self.clip = None
        self.time = 0.0
        self.last = None
        self.facing = "down"
        self._last_input_facing = None
        self.action_time = None
        self.action_clip = ""  # the clip of the last action, played out when the action ends

    def _plays_out(self, moved, dt):
        """An action shorter than its picture (a shout, a quick cast) still shows all of it,
        unless the figure walks off."""
        clip = self.clips.clips.get(self.clip)
        if moved or clip is None or self.clip != self.action_clip:
            return False
        return self.time + dt < sum(k.duration for k in clip.keyframes)

    def update(self, dt, position, facing, attacking, stride=0.0, speed=1.0, action_time=None,
               still=False):  # fmt: skip
        """``attacking``: the strip a running action asks for (``attack2``, or ``True`` for the
        plain ``attack``). ``action_time``: how far that action is; when it goes back a new one
        began, and the same strip starts over. ``stride`` (world units of one whole walk clip,
        ``Animator2D.stride``): the walk plays by the distance moved, so the feet keep pace with
        the ground; 0 plays it by its frame times. ``speed`` scales the clip clock. ``still``: it
        moves without walking (a floor carries it)."""
        dx = dy = distance = 0.0
        if self.last is not None:
            dx = position[0] - self.last[0]
            dy = position[1] - self.last[1]
            distance = (dx * dx + dy * dy) ** 0.5
        moved = distance > 1e-3 and not still
        self.last = position
        if self.eight_dir:
            if moved:
                self.facing = _facing_8dir(dx, dy)
            elif facing and facing != self._last_input_facing:
                self.facing = facing
            if facing:
                self._last_input_facing = facing
        elif facing:
            self.facing = facing
        name = f"walk_{self.facing}" if moved else f"idle_{self.facing}"
        role = attacking if isinstance(attacking, str) else "attack" if attacking else ""
        cardinal = _CARDINAL_OF.get(self.facing, "down")
        candidates = (
            (
                f"{role}_{self.facing}",
                f"{role}_{cardinal}",
                f"attack_{self.facing}",
                f"attack_{cardinal}",
            )
            if self.facing != cardinal
            else (f"{role}_{self.facing}", f"attack_{self.facing}")
        )
        wanted = next(
            (clip for clip in candidates if role and clip in self.clips.clips),
            "",
        )
        began = (
            bool(wanted)
            and action_time is not None
            and self.action_time is not None
            and action_time < self.action_time
        )
        self.action_time = action_time if wanted else None
        if wanted:
            name = self.action_clip = wanted
        elif self._plays_out(moved, dt):
            name = self.clip
        if name != self.clip or began:
            # a step taken from standing starts on the clip's first frame; the stride's part
            # of this move is not lost
            self.clip, self.time = name, 0.0
        if name.startswith("walk_") and stride > 0:
            clip = self.clips.clips.get(name)
            total = sum(k.duration for k in clip.keyframes) if clip is not None else 0.0
            self.time += distance / stride * total
        elif name == self.clip:
            self.time += dt * max(0.01, float(speed or 1.0))

    def frame(self):
        clip = self.clips.clips.get(self.clip)
        if clip is None or not clip.keyframes:
            return None
        total = sum(k.duration for k in clip.keyframes) or 1.0
        t = self.time % total if clip.loop else min(self.time, total - 1e-6)
        for key in clip.keyframes:
            if t < key.duration:
                return key.frame_index
            t -= key.duration
        return clip.keyframes[-1].frame_index


# ``field.tile_animations``: rows of ``tag`` (the animated tiles meant, empty: all), ``play``
# (how their pictures run) and ``pace`` (how many times as fast), with the conditions of
# ``tile_rows`` but for where a tile lies. The first row that fits a tile counts.
PLAYS = {"forward": 1.0, "backward": -1.0, "still": 0.0}


class TileSceneView:
    # defaults until something sets them (code may read them first)
    animation_rows = ()  # field.tile_animations (the host sets it)
    _tile_clocks = {}  # replaced, never filled, until the rows run tiles on clocks of their own
    _below_shown = None
    _covers = None
    _layer_cache = None
    player_at = None
    shake = _shaken = (0.0, 0.0)  # world units the camera trembles by, and did last frame

    def __init__(self, session, root, width, height, pygame):
        self.session = session
        self.pg = pygame
        self.resources = AssetResources(session.project, root)
        self.width, self.height = int(width), int(height)
        self.scene_id = None
        self._textures = {}
        self._frames = {}
        self._animated = {}
        self._skeleton_runtime = SkeletonSceneRuntime()
        self.jump_shadow = None  # a picture drawn under a hopping player (set by the game)
        self.jump_shadow_offset = 4.0  # world units below the player's position
        # screen pixels at the bottom a panel covers (the play-test's hint panel): the camera
        # centres the player in what is left and can show the map's last rows above it
        self.inset_bottom = 0
        self.load()

    # -- loading ---------------------------------------------------------------------------------
    @staticmethod
    def available(scene):
        return tilemap_binding(scene) is not None

    def _texture(self, asset_id):
        surface = self._textures.get(asset_id)
        if surface is None:
            path = self.resources.path(asset_id, "texture")
            surface = self._textures[asset_id] = self.pg.image.load(str(path)).convert_alpha()
        return surface

    def load(self):
        scene = self.session.scene
        binding = tilemap_binding(scene)
        self.scene_id = scene.id
        source = self.resources.get(binding.tilemap_asset_id, "tilemap")
        # the map as loaded, and this view's own copy that SET_TILE changes (chunk by chunk:
        # the loaded map is shared and stays as authored)
        self._source_tilemap = source
        self.tilemap = TileMap(
            source.tileset,
            source.tile_width,
            source.tile_height,
            source.chunk_width,
            source.chunk_height,
            [
                TileLayer(
                    layer.name,
                    layer.order,
                    layer.visible,
                    layer.opacity,
                    layer.collision_enabled,
                    dict(layer.chunks),
                )
                for layer in source.layers
            ],
        )
        self._tiles_version = None
        self._tiles_applied = {}  # (layer, x, y) -> tile now in the copy
        self._owned_chunks = set()  # (layer name, cx, cy) copied from the loaded map
        self.tileset = self.resources.get(self.tilemap.tileset.asset_id, "tileset")
        self.tile_sheet = self.resources.get(self.tileset.sprite_sheet.asset_id, "sprite_sheet")
        tw, th = self.tilemap.tile_width, self.tilemap.tile_height
        cw, ch = self.tilemap.chunk_width, self.tilemap.chunk_height
        # the map's extent: the last tile that holds anything, by chunk (no per-cell scan of a
        # whole big map)
        columns = rows = 0
        for layer in self.tilemap.layers:
            for chunk in layer.chunks.values():
                if all(t == -1 for t in chunk.tiles):
                    continue
                for y in range(chunk.height - 1, -1, -1):
                    row = chunk.tiles[y * chunk.width : (y + 1) * chunk.width]
                    if any(t != -1 for t in row):
                        rows = max(rows, chunk.chunk_y * ch + y + 1)
                        columns = max(
                            columns,
                            chunk.chunk_x * cw + max(x for x, t in enumerate(row) if t != -1) + 1,
                        )
                        break
                for x in range(chunk.width - 1, -1, -1):
                    if any(chunk.tiles[y * chunk.width + x] != -1 for y in range(chunk.height)):
                        columns = max(columns, chunk.chunk_x * cw + x + 1)
                        break
        self.bounds = (0.0, 0.0, float(columns * tw), float(rows * th))
        self.blocking = MapBlocking(TileMapQuery(self.tilemap), self.bounds)
        self.session.set_tile_blocking(self.blocking)
        # the project's map areas (floor damage, regions, stealth...) read this map's tiles

        sets = self.session.project.rpg_database.map_rule_sets
        layer = sets[sorted(sets)[0]].region_layer if sets else "regions"
        cell = (self.tilemap.tile_width, self.tilemap.tile_height)
        self.session.bind_map_rules(tile_area_keys(self.tilemap, self.tileset, layer), cell)
        self._texture_surface = self._texture(self.tile_sheet.texture.asset_id)
        self._frame_rects = {}
        # animated tiles: tile id -> (frame indices, ms per frame); the chunks that hold one are
        # drawn again when any animation moves to its next frame
        self._tile_animations = {
            tile_id: (definition.animation, definition.frame_ms)
            for tile_id, definition in self.tileset.tiles.items()
            if definition.animation and definition.frame_ms > 0 and "cover" not in definition.tags
        }
        self._tile_clock = 0.0
        self._tile_clocks = {}  # tile id -> its own clock, once ``animation_rows`` say how it runs
        self._tile_phase = self._animation_phase()  # the frames the chunks are drawn with
        self._animated_chunks = set()
        self._cover_ids = set()
        self._covers = self._cover_cells(skip=layer)
        self._cover_entered = {}  # entity id -> (cell, clock when it stepped in)
        self._chunk_cache = {}  # (group, chunk_x, chunk_y) -> Surface | None, least recent first
        self._canvas = {}
        self._scaled_canvas = {}  # the zoomed layer picture, reused frame to frame
        self._layer_cache = {}  # group -> (cache_key, drawn, scaled_surface)
        self._groups = {
            "below": [
                layer
                for layer in self.tilemap.ordered_layers()
                if layer.visible and layer.order < 100
            ],
            "above": [
                layer
                for layer in self.tilemap.ordered_layers()
                if layer.visible and layer.order >= 100
            ],
        }
        zoom = 3.0
        for entity in scene.entities():
            spec = entity.try_get(Camera2DComponent)
            if spec is not None and spec.active:
                zoom = spec.zoom
        self.camera = Camera2D(width=self.width, height=self.height, zoom=zoom)
        self._sync_tiles()
        self.player_at = None  # (x, y) in the view's world units: the camera puts the player
        self._animated = {}
        self._ahead = (0.0, 0.0)  # the camera's look-ahead offset (CombatScene.camera_look_ahead)
        self.follow(0.0)

    # -- camera ----------------------------------------------------------------------------------
    def follow(self, dt):
        """The camera after the player, trembling by ``shake`` (CAMERA_SHAKE)."""
        self.camera.x -= self._shaken[0]
        self.camera.y -= self._shaken[1]
        self._follow(dt)
        self._shaken = self.shake
        self.camera.x += self._shaken[0]
        self.camera.y += self._shaken[1]

    def _follow(self, dt):
        t = self.session.player.get(Transform)
        inset = max(0.0, min(float(self.inset_bottom), self.height / 2))
        view_w, view_h = self.width / self.camera.zoom, (self.height - inset) / self.camera.zoom
        at = self.player_at
        if at is not None:  # a screen that wants the player at a spot of the view (a shop)
            self.camera.x, self.camera.y = t.x - at[0], t.y - at[1]
            return
        x0, y0, x1, y1 = self.bounds
        want_x = t.x + self._ahead[0] - view_w / 2
        want_y = t.y + self._ahead[1] - view_h / 2
        if x1 - x0 > view_w:
            want_x = min(max(want_x, x0), x1 - view_w)
        else:
            want_x = x0 - (view_w - (x1 - x0)) / 2
        if y1 - y0 > view_h:
            want_y = min(max(want_y, y0), y1 - view_h)
        else:
            want_y = y0 - (view_h - (y1 - y0)) / 2
        if dt <= 0:
            self.camera.x, self.camera.y = want_x, want_y
        else:
            k = 1.0 - exp(-12.0 * dt)
            dx = want_x - self.camera.x
            dy = want_y - self.camera.y
            self.camera.x = want_x if abs(dx) < 1e-4 else self.camera.x + dx * k
            self.camera.y = want_y if abs(dy) < 1e-4 else self.camera.y + dy * k

    def world_to_screen(self, x, y):
        return self.camera.world_to_screen(x, y)

    # -- frame -----------------------------------------------------------------------------------
    def update(self, dt):
        if self.session.scene.id != self.scene_id and self.available(self.session.scene):
            self.load()
        actions = getattr(self.session, "entity_actions", None)
        running = actions.running if actions is not None else {}
        standing = getattr(self.session, "drawn_standing", None)
        standing = standing() if standing is not None else ()

        self._sync_tiles()
        self._apply_class_looks()
        self._advance_tiles(dt)
        self._look_ahead(dt)
        self._skeleton_runtime.update(self.session.scene, dt)
        for entity in self.session.scene._members(Animator2DComponent):  # disabled ones too
            if entity.destroy_requested:
                continue
            animator = entity.get(Animator2DComponent)
            if not animator.clip_set_id or not entity.has(Transform):
                continue
            state = self._animated.get(entity.id)
            if state and state.clip_set_id != animator.clip_set_id:
                state = None  # its animation set changed (a new class): load the new one
            if state is None:
                try:
                    clips = self.resources.get(animator.clip_set_id, "animation")
                except Exception:  # noqa: BLE001 - an entity whose clips do not resolve stays static
                    self._animated[entity.id] = False
                    continue
                needed = [f"{kind}_{d}" for kind in ("idle", "walk") for d in DIRECTIONS]
                ok = all(n in clips.clips for n in needed)
                state = self._animated[entity.id] = (
                    _Animated(clips, animator.clip_set_id) if ok else False
                )
            if not state:
                continue
            controller = entity.try_get(CharacterController2DComponent)
            facing = controller.facing if controller is not None else None
            mover = entity.try_get(GridMover2DComponent)
            if mover is not None:
                facing = mover.facing
            if entity is self.session.player and controller is None:
                facing = self.session.facing
            t = entity.get(Transform)
            run = running.get(entity.id)
            state.update(
                dt,
                (t.x, t.y),
                facing,
                self.session.route_clips.get(entity.id) or action_clip(run),
                float(getattr(animator, "stride", 0.0) or 0.0),
                float(getattr(animator, "speed", 1.0) or 1.0),
                action_time=None if run is None else run.time,
                still=entity.id in standing,
            )
        self.follow(dt)

    def _look_ahead(self, dt):
        """Ease the camera toward the way the player faces by ``camera_look_ahead`` world units
        (a CombatScene setting; 0 = centred on the player)."""

        settings = getattr(self.session, "combat_scene", None)
        amount = float(getattr(settings, "camera_look_ahead", 0.0) or 0.0)
        controller = self.session.player.try_get(CharacterController2DComponent)
        direction = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}.get(
            controller.facing if controller is not None else "", (0, 0)
        )
        if controller is not None and controller.mode == "side":
            direction = (direction[0], 0)  # a platformer looks ahead sideways only
        goal = (direction[0] * amount, direction[1] * amount)
        k = min(1.0, dt * 3.0)
        self._ahead = (
            self._ahead[0] + (goal[0] - self._ahead[0]) * k,
            self._ahead[1] + (goal[1] - self._ahead[1]) * k,
        )

    def _apply_class_looks(self):
        """Entities with ``ClassAppearance`` show the look of their actor's active class."""

        session = self.session
        for entity, spec in session.scene.query(ClassAppearanceComponent):
            actor_id = session._actor_of(entity)
            sprite = entity.try_get(SpriteRenderer2D)
            if actor_id is None or sprite is None:
                continue
            looks = spec.parsed()
            classes = session.ensure_actor_progression(actor_id).active_class_ids
            chosen = next((looks[c] for c in reversed(classes) if c in looks), None)
            if chosen is None:
                continue
            sprite.sprite_sheet_asset_id = chosen[0]
            animator = entity.try_get(Animator2DComponent)
            if animator is not None and chosen[1]:
                animator.clip_set_id = chosen[1]

    def _sprite(self, sheet_id, frame_index, scale, scale_y=None):
        sx = float(scale)
        sy = sx if scale_y is None else float(scale_y)
        key = (sheet_id, frame_index, sx, sy)
        image = self._frames.get(key)
        if image is None:
            sheet = self.resources.get(sheet_id, "sprite_sheet")
            frame = sheet.frames[frame_index]
            source = self._texture(sheet.texture.asset_id).subsurface(
                (frame.x, frame.y, frame.width, frame.height)
            )
            rscale = float(getattr(sheet, "render_scale", 1.0) or 1.0)
            size = (
                max(1, round(frame.width * sx * rscale)),
                max(1, round(frame.height * sy * rscale)),
            )
            # a painted or rendered sheet asks for blended pixels, pixel art for a sharp grid
            image = resized(self.pg, source, size, smooth=sheet.smooth)
            self._frames[key] = (image, frame.pivot_x, frame.pivot_y)
            image = self._frames[key]
        return image

    def _parallax(self, screen):
        """Scrolling backdrops (``ParallaxBackground2D``), far to near, below the tile layers.
        Returns whether any was drawn."""
        drawn = False
        cam = self.camera
        rows = [
            spec
            for _, spec in self.session.scene.query(ParallaxBackground2DComponent)
            if spec.visible and spec.texture_asset_id
        ]
        for spec in sorted(rows, key=lambda r: r.factor_x):
            key = (spec.texture_asset_id, spec.scale, cam.zoom)
            image = self._frames.get(key)
            if image is None:
                try:
                    source = self._texture(spec.texture_asset_id)
                except Exception:  # noqa: BLE001 - a missing backdrop is skipped
                    self._frames[key] = False
                    continue
                size = (
                    max(1, round(source.get_width() * spec.scale * cam.zoom)),
                    max(1, round(source.get_height() * spec.scale * cam.zoom)),
                )
                image = self._frames[key] = self.pg.transform.scale(source, size)
            if image is False:
                continue
            w, h = image.get_size()
            if spec.anchor == "top":
                y = 0
            elif spec.anchor == "center":
                y = (self.height - h) // 2
            else:
                y = self.height - h
            y = round(y + spec.offset_y * cam.zoom - cam.y * spec.factor_y * cam.zoom)
            shift = -cam.x * spec.factor_x * cam.zoom
            if spec.opacity < 1.0:
                image = image.copy()
                image.set_alpha(int(spec.opacity * 255))
            drawn = True
            if spec.repeat_x:
                x = shift % w - w
                while x < self.width:
                    screen.blit(image, (round(x), y))
                    x += w
            else:
                screen.blit(image, (round(shift), y))
        return drawn

    def effect_frame_count(self, sheet_id):
        """How many frames an effect sheet has (0 when it cannot be loaded)."""
        try:
            return len(self.resources.get(sheet_id, "sprite_sheet").frames)
        except Exception:  # noqa: BLE001 - an unknown effect plays nothing
            return 0

    def effect_image(self, sheet_id, frame, scale=1.0, angle=0):
        """One frame of an effect sheet at this zoom (times ``scale``), turned by ``angle``
        degrees (steps of 15), or None."""
        try:
            image, _, _ = self._sprite(sheet_id, int(frame), self.camera.zoom * float(scale))
        except Exception:  # noqa: BLE001
            return None
        angle = round(angle / 15) * 15
        if not angle:
            return image
        key = ("effect-turned", sheet_id, int(frame), float(scale), angle, self.camera.zoom)
        turned = self._frames.get(key)
        if turned is None:
            turned = self._frames[key] = self.pg.transform.rotate(image, angle)
        return turned

    def projectile_image(self, definition, vx, vy):
        """A projectile's sprite (its ``sprite`` names a sprite sheet: frame 0) at this zoom,
        turned to its velocity when ``align_to_velocity``; None when it cannot be loaded."""

        try:
            image, _, _ = self._sprite(definition.sprite, 0, self.camera.zoom)
        except Exception:  # noqa: BLE001 - an unknown sprite falls back to the plain marker
            return None
        if not definition.align_to_velocity or not (vx or vy):
            return image
        # sprites are drawn pointing right; screen y grows downwards
        angle = round(-degrees(atan2(vy, vx)) / 15) * 15
        key = ("turned", definition.sprite, angle, self.camera.zoom)
        turned = self._frames.get(key)
        if turned is None:
            turned = self._frames[key] = self.pg.transform.rotate(image, angle)
        return turned

    def _scaled_shadow(self):
        key = ("jump_shadow", self.camera.zoom)
        image = self._frames.get(key)
        if image is None:
            w, h = self.jump_shadow.get_size()
            size = (round(w * self.camera.zoom), round(h * self.camera.zoom))
            image = self._frames[key] = self.pg.transform.scale(self.jump_shadow, size)
        return image

    def _tile_rect(self, tile_id):
        animation = self._tile_animations.get(tile_id)
        if animation is not None:  # the frame the tile's animation is on now
            frames, frame_ms = animation
            clock = self._tile_clocks.get(tile_id, self._tile_clock)
            index = frames[floor(clock * 1000.0 / frame_ms) % len(frames)]
            frame = self.tile_sheet.frames[index]
            return self.pg.Rect(frame.x, frame.y, frame.width, frame.height)
        rect = self._frame_rects.get(tile_id)
        if rect is None:
            definition = self.tileset.tiles.get(tile_id)
            if definition is None:
                rect = False
            else:
                frame = self.tile_sheet.frames[definition.frame_index]
                rect = self.pg.Rect(frame.x, frame.y, frame.width, frame.height)
            self._frame_rects[tile_id] = rect
        return rect

    def _cover_cells(self, skip=""):
        """``{(column, row): tile id}`` of the tiles tagged ``cover`` (in any layer, shown or
        not, but the region layer ``skip`` whose numbers are region ids): such a tile is drawn
        over whoever stands on its cell, right after them (tall grass over the feet), and is not
        part of the layer pictures."""
        tagged = {
            tile_id
            for tile_id, definition in self.tileset.tiles.items()
            if "cover" in definition.tags
        }
        self._cover_ids = tagged
        cells = {}
        if not tagged:
            return cells
        cw, ch = self.tilemap.chunk_width, self.tilemap.chunk_height
        for layer in self.tilemap.layers:
            if layer.name == skip:
                continue
            for chunk in layer.chunks.values():
                for i, tile_id in enumerate(chunk.tiles):
                    if tile_id in tagged:
                        x, y = i % chunk.width, i // chunk.width
                        cells[(chunk.chunk_x * cw + x, chunk.chunk_y * ch + y)] = tile_id
        return cells

    def _draw_cover(self, screen, entity, transform):
        """The cover tile of the cell a character stands on, over the character; its animation
        plays once from the moment the character stepped in, then holds its last frame."""
        tw, th = self.tilemap.tile_width, self.tilemap.tile_height
        cell = (floor(transform.x / tw), floor(transform.y / th))
        tile_id = self._covers.get(cell)
        if tile_id is None:
            self._cover_entered.pop(entity.id, None)
            return
        entered = self._cover_entered.get(entity.id)
        if entered is None or entered[0] != cell:
            entered = self._cover_entered[entity.id] = (cell, self._tile_clock)
        definition = self.tileset.tiles[tile_id]
        index = definition.frame_index
        if definition.animation and definition.frame_ms > 0:
            step = int((self._tile_clock - entered[1]) * 1000.0 / definition.frame_ms)
            index = definition.animation[min(step, len(definition.animation) - 1)]
        frame = self.tile_sheet.frames[index]
        key = ("cover", index, self.camera.zoom)
        image = self._frames.get(key)
        if image is None:
            piece = self._texture_surface.subsurface((frame.x, frame.y, frame.width, frame.height))
            size = (round(frame.width * self.camera.zoom), round(frame.height * self.camera.zoom))
            image = self._frames[key] = self.pg.transform.scale(piece, size)
        sx, sy = self.camera.world_to_screen(cell[0] * tw, cell[1] * th)
        screen.blit(image, (round(sx), round(sy)))

    def _sync_tiles(self):
        """The session's tile changes (SET_TILE) put in this view's copy of the map; a change
        that is gone gets the loaded tile back. Only the touched chunks are drawn again."""
        version = getattr(self.session, "tile_changes_version", None)
        if version is None or version == self._tiles_version:
            return
        self._tiles_version = version
        wanted = self.session.tile_changes(self.scene_id)
        layers = {layer.name: layer for layer in self.tilemap.layers}
        sources = {layer.name: layer for layer in self._source_tilemap.layers}
        query = TileMapQuery(self._source_tilemap)
        for cell in [c for c in self._tiles_applied if c not in wanted]:
            name, x, y = cell
            self._put_tile(layers[name], x, y, query.tile_at(sources[name], x, y))
            del self._tiles_applied[cell]
        for cell, tile in wanted.items():
            name, x, y = cell
            if name in layers and self._tiles_applied.get(cell) != tile:
                self._put_tile(layers[name], x, y, tile)
                self._tiles_applied[cell] = tile

    def _put_tile(self, layer, x, y, tile):
        cw, ch = self.tilemap.chunk_width, self.tilemap.chunk_height
        cx, cy = x // cw, y // ch
        key = (layer.name, cx, cy)
        chunk = layer.chunks.get((cx, cy))
        if key not in self._owned_chunks:
            chunk = (
                TileChunk.empty(cx, cy, cw, ch)
                if chunk is None
                else TileChunk(cx, cy, chunk.width, chunk.height, list(chunk.tiles))
            )
            layer.chunks[(cx, cy)] = chunk
            self._owned_chunks.add(key)
        chunk.set(x - cx * cw, y - cy * ch, int(tile))
        for group in ("below", "above"):
            self._chunk_cache.pop((group, cx, cy), None)
        if self._layer_cache:
            self._layer_cache.clear()

    def _animation_phase(self):
        """The frame every tile animation is on now (one entry per distinct animation; one per
        tile when each runs by its own clock)."""
        if self._tile_clocks:
            return tuple(
                floor(self._tile_clocks[k] * 1000.0 / m) % len(f)
                for k, (f, m) in self._tile_animations.items()
            )
        ms = self._tile_clock * 1000.0
        return tuple(
            sorted({(len(f), m, int(ms / m) % len(f)) for f, m in self._tile_animations.values()})
        )

    def _advance_tiles(self, dt):
        """Move the tile animations on; drop the cached chunks that show an animated tile when
        any animation reaches its next frame."""
        self._tile_clock += max(0.0, float(dt))
        if not self._tile_animations:
            return
        if self.animation_rows:
            self._run_tile_clocks(max(0.0, float(dt)))
        phase = self._animation_phase()
        if phase != self._tile_phase:
            self._tile_phase = phase
            for key in self._animated_chunks:
                self._chunk_cache.pop(key, None)
            self._animated_chunks.clear()
            if self._layer_cache:
                self._layer_cache.clear()

    def _run_tile_clocks(self, dt):
        """Each animated tile's own clock, at the pace the first row that speaks of it gives
        (``field.tile_animations``); a tile no row speaks of runs as ever."""
        scene, context = self.session.scene.name, self.session.save.event_context
        rows = [r for r in self.animation_rows if row_fits(r, (), scene, context, tag=False)]
        for tile_id in self._tile_animations:
            tags = self.tileset.tiles[tile_id].tags
            row = next((r for r in rows if not r.get("tag") or r["tag"] in tags), {})
            pace = PLAYS.get(row.get("play"), 1.0) * float(row.get("pace") or 1.0)
            self._tile_clocks[tile_id] = self._tile_clocks.get(tile_id, 0.0) + dt * pace

    def _chunk_surface(self, group, cx, cy):
        """The pixels of one chunk of a layer group (None when it holds nothing); kept in a
        bounded least-recently-used cache."""
        key = (group, cx, cy)
        cache = self._chunk_cache
        if key in cache:
            surface = cache.pop(key)
            cache[key] = surface  # most recent last
            return surface
        tw, th = self.tilemap.tile_width, self.tilemap.tile_height
        cw, ch = self.tilemap.chunk_width, self.tilemap.chunk_height
        surface = None
        for layer in self._groups[group]:
            chunk = layer.chunks.get((cx, cy))
            if chunk is None:
                continue
            animations = self._tile_animations
            for y in range(chunk.height):
                for x in range(chunk.width):
                    tile_id = chunk.tiles[y * chunk.width + x]
                    if tile_id in self._cover_ids:
                        continue  # drawn over whoever stands there, not with the layer
                    if tile_id in animations:
                        self._animated_chunks.add(key)
                    rect = self._tile_rect(tile_id)
                    if rect:
                        if surface is None:
                            surface = self.pg.Surface((cw * tw, ch * th), self.pg.SRCALPHA)
                        surface.blit(self._texture_surface, (x * tw, y * th), rect)
        cache[key] = surface
        while len(cache) > CHUNK_CACHE:
            cache.pop(next(iter(cache)))
        return surface

    def _layer(self, screen, group, backdrop=None):
        """One layer group, drawn at 1x then scaled by the camera zoom. ``backdrop``: the screen
        holds only this colour so far, so the layer is drawn onto it in an opaque canvas -
        scaling and blitting a whole-screen picture without alpha took a fraction of the time."""
        cam = self.camera
        tw, th = self.tilemap.tile_width, self.tilemap.tile_height
        cwp, chp = self.tilemap.chunk_width * tw, self.tilemap.chunk_height * th
        view_w, view_h = self.width / cam.zoom, self.height / cam.zoom
        x0, y0 = floor(cam.x), floor(cam.y)
        w, h = int(view_w) + 2, int(view_h) + 2
        opaque = backdrop is not None
        size = (round(w * cam.zoom), round(h * cam.zoom))
        sx, sy = cam.world_to_screen(x0, y0)
        layer_cache = self._layer_cache
        cache_key = (
            x0,
            y0,
            w,
            h,
            size,
            opaque,
            backdrop,
            getattr(self, "_tile_phase", None),
            getattr(self, "_tiles_version", None),
        )
        cached = layer_cache.get(group) if layer_cache is not None else None
        if cached is not None and cached[0] == cache_key:
            drawn, scaled = cached[1], cached[2]
            if not drawn:
                return
        else:
            canvas = self._canvas.get((w, h, opaque))
            if canvas is None:
                canvas = self.pg.Surface((w, h), 0 if opaque else self.pg.SRCALPHA)
                if opaque and self.pg.display.get_surface() is not None:
                    canvas = canvas.convert()  # the screen's own pixel format
                self._canvas[(w, h, opaque)] = canvas
            canvas.fill(backdrop if opaque else (0, 0, 0, 0))
            drawn = False
            for cy in range(floor(y0 / chp), floor((y0 + h) / chp) + 1):
                for cx in range(floor(x0 / cwp), floor((x0 + w) / cwp) + 1):
                    chunk = self._chunk_surface(group, cx, cy)
                    if chunk is not None:
                        canvas.blit(chunk, (cx * cwp - x0, cy * chp - y0))
                        drawn = True
            if not drawn:
                if layer_cache is not None:
                    layer_cache[group] = (cache_key, False, None)
                return
            if opaque and canvas.get_masks()[3]:
                # A screen format with an alpha byte (a macOS window) gets 0 there from these
                # blits: the window still looks right, but a saved screenshot showed the map
                # see-through.
                canvas.fill((0, 0, 0, 255), special_flags=self.pg.BLEND_RGBA_MAX)
            scaled = self._scaled_canvas.get((group, size, opaque))
            if scaled is None:  # scaled into the same surface every frame (no new one each time)
                scaled = self._scaled_canvas[(group, size, opaque)] = self.pg.transform.scale(
                    canvas, size
                )
            else:
                self.pg.transform.scale(canvas, size, scaled)
            if layer_cache is not None:
                layer_cache[group] = (cache_key, True, scaled)
        screen.blit(scaled, (round(sx), round(sy)))
        if group == "below":  # what walls are drawn again from, over the characters
            self._below_shown = (scaled, (round(sx), round(sy)), x0, y0, size[0] / w, size[1] / h)

    def draw(self, screen, flash=()):
        """Layers below characters, the sprites (depth-sorted, on their feet), layers above."""
        cam = self.camera
        zoom = cam.zoom
        orig_x, orig_y = cam.x, cam.y
        if zoom > 0:
            # Snap rendered camera to exact screen pixels so tile layers, sprites, and props share
            # one identical pixel grid (eliminates ±1px tile-vs-sprite shimmer during scrolling).
            cam.x = round(orig_x * zoom) / zoom
            cam.y = round(orig_y * zoom) / zoom
        try:
            self._draw_scene(screen, flash=flash)
        finally:
            cam.x, cam.y = orig_x, orig_y

    def _draw_scene(self, screen, flash=()):
        settings = getattr(self.session, "combat_scene", None)
        color = getattr(settings, "background_color", "") or "#0c0e14"
        backdrop = tuple(int(color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        screen.fill(backdrop)
        self._below_shown = None
        behind = self._parallax(screen)
        self._layer(screen, "below", None if behind else backdrop)
        sprites = []
        scene = self.session.scene
        # only entities with a sprite or a skeleton draw (index lookups, not a scan of the
        # scene), in scene order as before: the depth sort keeps that order on ties
        drawn = {*scene._members(SpriteRenderer2D), *scene._members(SkeletonAnimation2DComponent)}
        for entity in sorted(drawn, key=lambda e: e._order):
            if not entity.enabled or entity.destroy_requested:
                continue
            sprite = entity.try_get(SpriteRenderer2D)
            skeleton = entity.try_get(SkeletonAnimation2DComponent)
            t = entity.try_get(Transform)
            if t is None:
                continue
            if sprite is not None and sprite.sprite_sheet_asset_id and sprite.visible:
                state = self._animated.get(entity.id)
                frame = state.frame() if state else None
                if frame is None:
                    frame = sprite.frame_index
                sprites.append((t.y, 0, entity, sprite, frame, ()))
            if skeleton is not None and skeleton.visible:
                rig_draws = self._skeleton_runtime.draw_entity(
                    entity,
                    self.camera,
                    lambda asset_id: self.resources.get(asset_id, "sprite_sheet"),
                )
                if rig_draws:
                    sprites.append((t.y, 1, entity, None, None, rig_draws))
        sprites.sort(key=lambda row: (row[0], row[1]))
        player = getattr(self.session, "player", None)
        covers = self._covers
        clip = screen.get_clip()
        drawn_rects = []
        over_ids = getattr(self.session, "sprites_over_above", None)
        over_ids = over_ids() if over_ids is not None else ()
        over_rows = [row for row in sprites if row[2].id in over_ids] if over_ids else []
        if over_rows:
            sprites = [row for row in sprites if row[2].id not in over_ids]
        for _, _, entity, sprite, frame, rig_draws in sprites:
            if sprite is None:
                for draw in rig_draws:
                    try:
                        self._draw_skeleton_texture(screen, draw)
                    except (KeyError, OSError, RuntimeError, TypeError, ValueError, self.pg.error):
                        continue
                continue
            t = entity.get(Transform)
            try:
                image, px, py = self._sprite(
                    sprite.sprite_sheet_asset_id,
                    frame,
                    self.camera.zoom * t.scale_x,
                    self.camera.zoom * t.scale_y,
                )
            except Exception:  # noqa: BLE001 - a missing frame is skipped, the scene keeps drawing
                continue
            sx, sy = self.camera.world_to_screen(t.x, feet_y(entity, t.y))
            lift = getattr(self.session, "player_lift", 0.0) if entity is player else 0.0
            if lift > 0:  # a hop: the shadow stays on the ground, the character rises
                if self.jump_shadow is not None:
                    shadow = self._scaled_shadow()
                    gx, gy = self.camera.world_to_screen(t.x, t.y + self.jump_shadow_offset)
                    screen.blit(
                        shadow,
                        (round(gx - shadow.get_width() / 2), round(gy - shadow.get_height() / 2)),
                    )
                sy -= lift * self.camera.zoom
            width, height = image.get_size()
            at = (round(sx - width * px), round(sy - height * py))
            # wholly off the screen's clip: the blit would draw nothing, so the flip / flash
            # copies are not made (its cover below still draws, as it may show)
            if clip.colliderect((at[0], at[1], width, height)):
                if sprite.flip_x:
                    image = self.pg.transform.flip(image, True, False)
                if entity.id in flash:
                    image = image.copy()
                    image.fill((120, 120, 120, 0), special_flags=self.pg.BLEND_RGB_ADD)
                screen.blit(image, at)
                if entity.has(CharacterController2DComponent):
                    drawn_rects.append(self.pg.Rect(at[0], at[1], width, height))
            if covers:
                self._draw_cover(screen, entity, t)
        if drawn_rects and walls_cover_characters(settings):
            self._cover_with_walls(screen, drawn_rects)
        self._layer(screen, "above")
        for _, _, entity, sprite, frame, _rig in over_rows:  # on a bridge: over its rails
            if sprite is None:
                continue
            t = entity.get(Transform)
            try:
                image, px, py = self._sprite(
                    sprite.sprite_sheet_asset_id,
                    frame,
                    self.camera.zoom * t.scale_x,
                    self.camera.zoom * t.scale_y,
                )
            except Exception:  # noqa: BLE001 - a missing frame is skipped, as below
                continue
            sx, sy = self.camera.world_to_screen(t.x, feet_y(entity, t.y))
            if entity is player:
                sy -= getattr(self.session, "player_lift", 0.0) * self.camera.zoom
            if sprite.flip_x:
                image = self.pg.transform.flip(image, True, False)
            width, height = image.get_size()
            screen.blit(image, (round(sx - width * px), round(sy - height * py)))
        self._draw_darkness(screen)

    def _cover_with_walls(self, screen, rects):
        """Solid map tiles drawn again over the parts of these characters' pictures that reach
        into them: a sword swung at a wall stops at its face, feet stay on the floor's top."""
        shown = self._below_shown
        blocking = getattr(self, "blocking", None)
        if shown is None or blocking is None:
            return
        picture, (ox, oy), x0, y0, kx, ky = shown
        tw, th = self.tilemap.tile_width, self.tilemap.tile_height
        done = set()
        for rect in rects:
            # the tiles under the picture: its screen box back in the layer's world units
            left, top = (rect.left - ox) / kx + x0, (rect.top - oy) / ky + y0
            right, bottom = (rect.right - ox) / kx + x0, (rect.bottom - oy) / ky + y0
            for ty in range(floor(top / th), floor(bottom / th) + 1):
                for tx in range(floor(left / tw), floor(right / tw) + 1):
                    if (tx, ty) in done or not blocking.solid_tile(tx, ty):
                        continue
                    done.add((tx, ty))
                    cx, cy = tx * tw - x0, ty * th - y0  # the tile in the layer picture
                    x, y = floor(cx * kx), floor(cy * ky)
                    area = self.pg.Rect(x, y, floor((cx + tw) * kx) - x, floor((cy + th) * ky) - y)
                    screen.blit(picture, (ox + x, oy + y), area)

    def _draw_darkness(self, screen):
        """SET_LIGHT: black but for the lit circle round the player."""
        radius = self.session.light_radius() if hasattr(self.session, "light_radius") else None
        if radius is None:
            return
        t = self.session.player.get(Transform)
        cx, cy = self.world_to_screen(t.x, t.y - 8)  # the player's middle
        r = radius * self.camera.zoom
        w, h = screen.get_size()
        if r * r >= max(cx, w - cx) ** 2 + max(cy, h - cy) ** 2:
            return  # the circle covers the whole screen
        dark = self.pg.Surface((w, h), self.pg.SRCALPHA)
        dark.fill((0, 0, 0, 255))
        if r > 0:
            self.pg.draw.circle(dark, (0, 0, 0, 0), (round(cx), round(cy)), round(r))
        screen.blit(dark, (0, 0))

    def _draw_skeleton_texture(self, screen, draw):
        """Draw a skeletal slot with the same pivot and rotation as TextureDraw."""
        image = self._texture(draw.texture_asset_id).subsurface(self.pg.Rect(draw.source))
        image = resized(self.pg, image, (round(draw.width), round(draw.height)))
        if draw.flip_x:
            image = self.pg.transform.flip(image, True, False)
        center = (
            round(draw.screen_x + draw.width / 2),
            round(draw.screen_y + draw.height / 2),
        )
        if draw.rotation_deg:
            image = self.pg.transform.rotate(image, -draw.rotation_deg)
        if draw.opacity < 1:
            image = image.copy()
            image.set_alpha(round(255 * draw.opacity))
        screen.blit(image, image.get_rect(center=center))


__all__ = ["MapBlocking", "TileSceneView"]
