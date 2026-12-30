"""A menu screen drawn off screen with sample data, for the editor's layout canvas (U2b).

``MenuPreview(project, root)`` starts the game's own drawing code once without a window (SDL's
dummy video driver; the editor plays the game in a separate process, so this does not clash)
and fills a copy of the starting save so no screen is empty: money, a few of each kind of item,
some equipment in the bag, every recipe known, the quests that can start, a pet of each
species, two message-log lines. ``render(screen_id, locale)`` opens that screen the way the game
opens it, draws one frame and returns ``(surface, boxes)``: ``boxes`` maps each element the
screen drew to its rectangle on the picture, so the editor can outline and drag it.

Nothing here is saved: the preview plays on its own copy of the save.
"""

from __future__ import annotations

import os
from pathlib import Path

from asteria.events.dialogue import ChoiceRequest, DialogueChoice, DialogueLine, DialogueRequest
from asteria.presentation.screens.creature import creature_battle_on, creature_settings
from asteria.presentation.screens.menu_layout import base_screen
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
from asteria.runtime.playable_test_runtime import PlayableTestRuntime


class MenuPreview:
    def __init__(self, project, root, size=(1280, 720)):
        os.environ.setdefault("ASTERIA_MUTE", "1")
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

        self.project = project
        save = project.game_start.instantiate(project) if project.game_start else None
        if save is None:
            raise ValueError("the project needs a game start to preview its menus")
        self.runtime = PlayableTestRuntime(project, save, root, width=size[0], height=size[1])
        self.runtime.open()
        self.runtime._menu_boxes = {}
        self._fill(self.runtime.game)

    def close(self):
        self.runtime.close()

    # --- sample data --------------------------------------------------------------------
    @staticmethod
    def _fill(game):
        db = game.project.rpg_database
        state = game.save.rpg_state
        for currency in {"gold", *state.currencies}:
            state.currencies[currency] = max(state.currencies.get(currency, 0), 5000.0)
        for item_id in list(db.items)[:16]:
            try:
                state.inventory.add(item_id, 3)
            except Exception:  # noqa: BLE001 - a key item or a full bag: the preview goes on
                pass
        worn = {g.equipment.equipment_id for lo in state.loadouts.values() for g in lo.equipped()}
        for equipment_id in [e for e in db.equipment if e not in worn][:4]:
            try:
                game.gain_equipment(equipment_id)
            except Exception:  # noqa: BLE001
                pass
        MenuPreview._dress(game)
        game.equip_offers.clear()
        for recipe_id in db.composition_recipes:
            try:
                game.learn_recipe(recipe_id)
            except Exception:  # noqa: BLE001
                pass
        for quest_id in list(db.quests)[:6]:
            try:
                game.start_quest(quest_id)
            except Exception:  # noqa: BLE001 - waits on another quest
                pass
        for species_id in list(db.pet_species)[:3]:
            try:
                game.add_pet(species_id, level=5)
            except Exception:  # noqa: BLE001
                pass
        game.backlog.add("", game.tr("backlog.title", "Message Log"))
        game.backlog.add("", game.tr("status.empty", "Nothing here yet."))

    @staticmethod
    def _dress(game):
        """Every empty place of the first member's slots gets a sample piece, so the
        equipment screen's preview shows how each place draws a worn icon (D88)."""
        db = game.project.rpg_database
        state = game.save.rpg_state
        party = tuple(state.party_active_actor_ids)
        loadout = state.loadouts.get(party[0]) if party else None
        if loadout is None:
            return
        for slot_id in loadout.slot_ids():
            for equipment_id in [e for e, r in db.equipment.items() if r.slot == slot_id]:
                try:
                    (piece,) = game.gain_equipment(equipment_id)
                    if game.wear_from_bag(party[0], piece.instance_id, slot_id) is not None:
                        break  # the slot was full: it gave a piece back, so stop here
                except Exception:  # noqa: BLE001 - one this member cannot wear: the next
                    continue
                worn = loadout.equipped(slot_id)
                if len(worn) >= loadout._slots[slot_id].capacity:
                    break

    # --- drawing ------------------------------------------------------------------------
    def render(self, screen_id, locale=None):
        """``(surface, boxes)`` of ``screen_id`` drawn once (in ``locale`` when given)."""
        rt = self.runtime
        game = rt.game
        if locale and locale in game.localizer.locales():
            game.set_locale(locale)
        self._reset()
        rt._menu_boxes.clear()
        rt._menu_style_cache = None
        rt._menu_preview = True  # the battle screen says where its groups are (no layout too)
        open_menu_screen(rt, screen_id)
        for _ in range(2):
            rt._frame([], 0.0)
        request, rt._preview_request = rt._preview_request, None
        if request is not None:  # a message window: drawn over the field with a sample
            from asteria.runtime.menus.dialogue import draw_message_window

            draw_message_window(rt, request, getattr(request, "line", None))

        # a station without its own layout yet draws through the shared one
        found = rt._menu_boxes.get(screen_id) or rt._menu_boxes.get(base_screen(screen_id), {})
        boxes = dict(found)
        # screen pixels a layout unit takes (the battle's own coordinates are smaller)
        self.unit = float((rt._menu_units or {}).get(base_screen(screen_id), 1.0))
        surface = rt.capture()
        self._reset()
        return surface, boxes

    def render_creature(self, screen_id, settings, sides=1, show="command"):
        """A creature game's screen (``battle.creature_screen``, ``field.creature_menu``...)
        drawn once at its own 240 x 160 with ``settings`` (a ``CreatureScreenSettings``; None:
        the manifest's), for the editor's Creature screens page. The project keeps its own
        record: this one is only lent for the drawing. None when the screen cannot be shown
        (no encounter, no creature to send out...). ``sides``: how many creatures of each side
        the battle is drawn with (2 and more: a battle made up for the drawing); ``show``: the
        moment of it - ``command``, ``fight`` (the moves), ``yesno``, ``party``, ``bag``, or a ball
        just leaving ``ball_from_mine`` / ``ball_from_foe`` / ``throw_from``. Of the start menu
        ``show`` is the page (``summary1`` to ``summary3``, ``bag``, ``card``, ``options``,
        ``dex``, ``navigator``, ``save``), of the shop ``buy``, ``buy_count`` or
        ``buy_confirm``."""
        rt = self.runtime
        library = self.project.battle_presentation_library
        records = library._records.setdefault("creature_screen", {})
        own = records.get(screen_id)
        if settings is None:
            records.pop(screen_id, None)
        else:
            records[screen_id] = settings
        try:
            screen = self._creature_screen(screen_id, sides, show)
            if screen is None:
                return None
            if screen_id in ("field.creature_menu", "field.creature_shop"):
                return self._over_field(screen.surface)
            return screen.surface.copy()
        finally:
            if own is None:
                records.pop(screen_id, None)
            else:
                records[screen_id] = own
            rt._creature_battle = None
            self._reset()

    def _over_field(self, surface):
        """``surface`` (the screen's 240 x 160, see-through where the field shows) over the
        field as the game draws it under the start menu or the shop's window."""
        rt = self.runtime
        pg = rt.pg
        view = getattr(rt, "tile_view", None)
        if view is not None:
            view.follow(0.0)  # the camera on the player, as when the screen opened
        rt._draw_field(False)
        width, height = surface.get_size()
        sw, sh = rt.screen.get_size()
        scale = max(1, min(sw // width, sh // height))
        area = pg.Rect(
            (sw - width * scale) // 2, (sh - height * scale) // 2, width * scale, height * scale
        ).clip(rt.screen.get_rect())
        out = pg.transform.scale(rt.screen.subsurface(area), (width, height)).convert_alpha()
        out.blit(surface, (0, 0))
        return out

    def _several_a_side(self, sides):
        """An encounter of ``sides`` creatures against as many, only lent for the drawing."""
        species = list(self.project.rpg_database.pet_species) or [""]
        members = [
            EncounterMember(pet_species_id=species[i % len(species)], level=5)
            for i in range(sides)
        ]
        return EncounterDefinition(
            "preview.several", members=members, hero_slots=sides, foe_slots=sides
        )

    @staticmethod
    def _battle_moment(screen, show):
        """Put the opened battle at the moment ``show`` names (see ``render_creature``)."""
        if show == "fight":
            screen._open_fight()
        elif show == "yesno":
            screen.phase, screen.prompt = "yesno", {"cursor": 0}
        elif show in ("party", "bag"):
            screen.phase, screen.list_cursor, screen.pocket = show, 0, 0
        elif show in ("ball_from_mine", "ball_from_foe"):
            side = "heroes" if show == "ball_from_mine" else "enemies"
            screen.ball = {"start": screen.time, "side": side}
        elif show == "throw_from":
            screen.throw = {"start": screen.time, "shakes": 0, "caught": False, "member": None}

    def _creature_screen(self, screen_id, sides=1, show="command"):
        rt = self.runtime
        game = rt.game
        self._reset()
        if screen_id == "battle.creature_screen":
            encounters = tuple(self.project.rpg_database.encounters)
            if not encounters or not creature_battle_on(rt) or not game.party_pets():
                return None
            known = self.project.rpg_database.encounters
            # the first fight with a creature in it (this screen is made for those)
            own = [k for k, e in known.items() if any(m.pet_species_id for m in e.members)]
            shown = first = (own or encounters)[0]
            if sides > 1 and self.project.rpg_database.pet_species:
                made = self._several_a_side(sides)
                shown = made.encounter_id
                known[shown] = made
            try:
                game.start_encounter(shown)
                rt._frame([], 1 / 60)  # the runtime opens the battle screen
            finally:
                if shown != first:
                    known.pop(shown, None)
            screen = rt._creature_battle
            if screen is None:
                return None
            for _ in range(1200):  # the creatures come out, the commands open: no drawing
                screen.update(1 / 60)
                step = screen.step
                if step is not None and step.kind == "text":  # read, with nobody at the keys
                    screen.step = None
                if screen.phase == "command" and not screen.steps and screen.step is None:
                    break
            for _ in range(60):  # the info boxes come to rest
                screen.update(1 / 60)
            self._battle_moment(screen, show)
            screen.draw()
            return screen
        if screen_id == "field.creature_menu":
            from asteria.runtime.creature.menu import CreatureMenuScreen

            screen = CreatureMenuScreen(rt)
            if show.startswith("summary"):
                if not game.party_pets():
                    return None
                screen.phase, screen.summary_pet = "summary", 0
                screen.page = int(show[-1]) - 1
            elif show not in ("command", "start"):
                screen.open(show)
        elif screen_id == "field.creature_shop":
            from asteria.runtime.creature.shop import CreatureShopScreen

            if not game.open_shop_id and self.project.rpg_database.shops:
                game.open_shop(sorted(self.project.rpg_database.shops)[0])
            screen = CreatureShopScreen(rt)
            if show in ("buy", "buy_count", "buy_confirm"):
                screen.phase = show if screen.goods() else "buy"
        elif screen_id == "field.name_input":
            from asteria.runtime.menus.name_input import NameInputScreen

            title = game.tr("dialogue.sample_name", "YOUR NAME?")
            screen = NameInputScreen(rt, {"target": "variable:name", "title": title})
        elif screen_id == "field.picture_choices":
            from asteria.runtime.menus.picture_choice import PictureChoiceScreen

            layouts = creature_settings(rt, screen_id)
            if not layouts:
                return None
            screen = PictureChoiceScreen(rt, {"layout": next(iter(layouts)), "variable": "x"})
        else:
            raise KeyError(f"unknown creature screen: {screen_id}")
        screen.draw()
        return screen

    def _reset(self):
        rt = self.runtime
        game = rt.game
        if game.mode == "battle":  # the battle preview's fight: left without its outcome
            game.battle = None
            game.mode = "field"
            game.encounter_id = None
            game._enemy_ids = ()
            game.interaction.reset()
        rt._ui_mode = "field"
        game.close_shop()
        rt._shop_screen = None
        game.open_crafting_station = None
        game.open_service = None
        rt._service_screen = None
        game.equip_offers.clear()


def open_menu_screen(rt, screen_id):
    """Open ``screen_id`` the way the game opens it (the preview, and the editor's "Open in
    game", which starts the play-test on that screen)."""
    game = rt.game
    project = game.project
    db = project.rpg_database
    if screen_id in ("title", "pause", "settings", "game_over", "field_hint"):
        rt._ui_mode = "field" if screen_id == "field_hint" else screen_id
    elif screen_id == "controls":
        from asteria.runtime.input_rebinding import ControlsMenu

        rt.controls_menu = ControlsMenu(project.input_map, rt.settings.input_overrides, tr=game.tr)
        rt._ui_mode = "controls"
    elif screen_id == "save_slots":
        rt.open_slots("save", back="pause")
    elif screen_id == "status":
        rt.open_status_menu()
    elif screen_id == "bag":
        from asteria.runtime.menus.bag import BagScreen

        rt._bag_screen, rt._ui_mode = BagScreen(rt), "bag"
    elif screen_id == "equipment":
        rt.open_equipment_screen()
    elif screen_id == "enhance":
        rt.open_enhance_screen()
    elif screen_id == "skill_tree":
        from asteria.runtime.menus.skill_tree import SkillTreeScreen

        rt._skill_tree, rt._ui_mode = SkillTreeScreen(rt), "skills"
    elif screen_id == "shop":
        from asteria.runtime.menus.game_menus import ShopScreen

        if db.shops:
            game.open_shop(sorted(db.shops)[0])
            rt._shop_screen, rt._ui_mode = ShopScreen(game), "shop"
    elif screen_id == "crafting" or screen_id.startswith("crafting."):
        station = screen_id.partition(".")[2]  # crafting.forge: that workstation's screen
        if not station:  # the shared layout: a station that draws through it
            used = {r.station for r in db.composition_recipes.values() if r.station}
            stations = sorted(db.workstations) or sorted(used)
            shared = [
                k
                for k in stations
                if rt.menu_layout(f"crafting.{k}") is None
                and not getattr(db.workstations.get(k), "layout", "")
            ]
            station = (shared or [""])[0]
        rt._open_crafting(station, back="field")
    elif screen_id.partition(".")[0] in ("quest_board", "recruit", "gacha"):
        from asteria.runtime.menus.services import open_service

        kind, _, record_id = screen_id.partition(".")  # gacha.star: that banner's own
        store = {"quest_board": db.quest_boards, "recruit": db.recruit_offices}.get(
            kind, db.gacha_banners
        )
        if not record_id:  # the shared layout: a record that draws through it
            shared = [
                k
                for k, v in sorted(store.items())
                if rt.menu_layout(f"{kind}.{k}") is None and not v.layout
            ]
            record_id = (shared or sorted(store) or [""])[0]
        if record_id in store:
            open_service(rt, kind, record_id)
    elif screen_id == "quests":
        rt._quest_return, rt._ui_mode = "field", "quests"
    elif screen_id == "pets":
        from asteria.runtime.menus.pets import PetsScreen

        rt._pets_screen, rt._ui_mode = PetsScreen(rt), "pets"
    elif screen_id in ("achievements", "bestiary"):
        rt._list_scroll, rt._ui_mode = 0, screen_id
    elif screen_id in ("backlog", "music", "credits", "ability_slots"):
        from asteria.runtime.menus import extras as extras_screens

        kind = {
            "backlog": extras_screens.BacklogScreen,
            "music": extras_screens.MusicRoomScreen,
            "credits": extras_screens.CreditsScreen,
            "ability_slots": extras_screens.AbilitySlotsScreen,
        }[screen_id]
        rt._extra_screen, rt._ui_mode = kind(rt), "extra"
    elif screen_id == "hud_action":
        rt._ui_mode = "field"
        if not game.action_scene:
            raise KeyError("the game starts on a map without action play: no action RPG HUD")
        hud = rt.action_hud.bottom
        hud.hint_left = hud.HINT_SECONDS  # the controls line shows
    elif screen_id == "battle":
        encounters = tuple(game.project.rpg_database.encounters)
        if not encounters:
            raise KeyError("the project has no encounter to show the battle screen with")
        rt._ui_mode = "field"
        game.start_encounter(encounters[0])
        rt._battle_presentation.begin()
        rt._advance_to_hero_turn()
        for _ in range(240):  # the camera and the figures settle, the menu opens
            rt._frame([], 1 / 60)
    elif screen_id in ("dialogue", "dialogue_choice"):
        rt._ui_mode = "field"
        rt._preview_request = sample_dialogue(game, screen_id, rt.resource_root)
    elif screen_id == "equip_offer":
        from asteria.runtime.session.support import EquipOffer

        state = game.save.rpg_state
        party = state.party_active_actor_ids
        if party and state.equipment_bag:
            item = state.equipment_bag[0]
            offer = EquipOffer(item.instance_id, party[0], item.equipment.slot)
            game.equip_offers.append(offer)
    else:
        raise KeyError(f"unknown menu screen: {screen_id}")


def sample_dialogue(game, screen_id, root=None):
    """A line (with the first picture of the game's ``portraits`` folder as its face) or a
    choice to show a message window with."""

    tr = game.tr
    if screen_id == "dialogue_choice":
        words = [
            tr("dialogue.sample_yes", "Yes, gladly"),
            tr("dialogue.sample_no", "Not now"),
            tr("dialogue.sample_ask", "Tell me more"),
        ]
        choices = tuple(DialogueChoice(w, n) for n, w in enumerate(words))
        return ChoiceRequest(tr("dialogue.choose", "Choose"), choices)

    portrait = ""
    for folder in ("faces", "playable_assets/faces", "portraits", "playable_assets/portraits"):
        found = sorted(Path(root or ".").joinpath(folder).glob("*.png"))
        if found:
            portrait = f"{folder}/{found[0].name}"
            break
    speaker = game.name_of(next(iter(game.project.rpg_database.actors.values()), None), "Roger")
    text = tr("status.empty", "Nothing here yet.") + "\n" + tr("backlog.title", "Message Log")
    return DialogueRequest(DialogueLine(text, speaker, portrait or ""))
