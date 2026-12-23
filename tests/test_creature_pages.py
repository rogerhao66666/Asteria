"""The creature screens outside battle: the start menu's party and bag (holding, feeding,
evolving items, eggs) and the Pets screen (boxes, letting go, holding)."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pygame
import pytest
from creature_lab import HP, MINE, Lab

from asteria.rpg.characters.pets import PetEvolution, PetSpeciesDefinition
from asteria.rpg.items.definitions import ItemDefinition
from asteria.runtime.creature.menu import CreatureMenuScreen
from asteria.runtime.menus.pets import PetsScreen
from asteria.runtime.session.support import GameSessionError

SHOTS = os.environ.get("ASTERIA_PAGE_SHOTS")


def _open(monkeypatch, **rules):
    """A running field with four creatures (one an egg), items to hold, feed and evolve."""
    evolves = [PetEvolution("dd", item_id="stone")]
    lab = Lab(monkeypatch, species={"aa": {"evolutions": evolves, "gender": "male"},
                                    "cc": {"gender": "female"}},
              **{"storage": True, "party_size": 3, **rules})  # fmt: skip
    items = lab.db.items
    items["berry"] = ItemDefinition("berry", "Berry")
    items["badge"] = ItemDefinition("badge", "Badge Case", tags=["not_held"])
    items["stone"] = ItemDefinition("stone", "Moss Stone")
    items["candy"] = ItemDefinition("candy", "Candy", raises_levels=1)
    lab.start(bench=[("cc", ("hit",)), ("dd", ("hit",))])
    lab.game.leave_battle("ended")
    for item in ("berry", "badge", "stone", "candy"):
        lab.game.save.rpg_state.inventory.add(item, 2)
    lab.rt = lab.screen.rt
    return lab


@pytest.fixture
def field(monkeypatch):
    made = []

    def make(**rules):
        made.append(_open(monkeypatch, **rules))
        return made[-1]

    yield make
    for lab in made:
        lab.screen.close()


class Keys:
    def __init__(self, lab, screen):
        self.lab, self.screen = lab, screen
        self.update = getattr(screen, "update", None) or screen.handle

    def __call__(self, *names):
        for name in names:
            held = self.lab.rt.input.just_pressed
            key = getattr(pygame, f"K_{name}", None) if len(name) == 1 else None
            events = [SimpleNamespace(type=pygame.KEYDOWN, key=key, unicode=name)] if key else []
            self.lab.rt.input.just_pressed = lambda action, name=name: action == name
            try:
                self.update(0.1, events)
                self.screen.draw()
            finally:
                self.lab.rt.input.just_pressed = held

    def shot(self, name):
        if SHOTS:
            self.screen.draw()
            pygame.image.save(self.lab.rt.screen, f"{SHOTS}/{name}.png")


def _menu(lab, screen):
    page = CreatureMenuScreen(lab.rt)
    page.open(screen)
    return page, Keys(lab, page)


def _bag_row(page, item_id):
    return [i for i, _n in page.pocket_items()].index(item_id)


# -- the start menu's party ---------------------------------------------------------------------
def test_the_party_gives_and_takes_what_a_creature_holds(field):
    lab = field()
    page, keys = _menu(lab, "party")
    pet, inventory = lab.game.party_pets()[0], lab.game.save.rpg_state.inventory
    keys("confirm", "move_down", "move_down")
    assert page.actions()[page.action_cursor][0] == "item"
    keys("confirm")
    assert [a for a, _l in page.item_actions()] == ["give", "cancel"]
    keys("confirm")
    assert page.phase == "bag"
    page.list_cursor = _bag_row(page, "berry")
    keys("confirm")
    assert pet.held_item_id == "berry" and inventory.count("berry") == 1
    assert page.phase == "party" and "Berry" in page.party_note and page.list_cursor == 0
    keys.shot("party_held")
    keys("confirm", "move_down", "move_down", "confirm")
    keys.shot("party_item")
    keys("move_down", "confirm")
    assert pet.held_item_id == "" and inventory.count("berry") == 2


def test_backing_out_of_the_bag_gives_nothing_and_returns_to_the_party(field):
    lab = field()
    page, keys = _menu(lab, "party")
    keys("move_down", "confirm", "move_down", "move_down", "confirm", "confirm", "cancel")
    assert page.phase == "party" and page.list_cursor == 1 and page.giving_to is None
    assert all(not p.held_item_id for p in lab.game.pets())


def test_the_bag_gives_but_never_an_item_that_cannot_be_held(field):
    lab = field()
    page, keys = _menu(lab, "bag")
    for item_id, held in (("badge", ""), ("berry", "berry")):
        page.list_cursor = _bag_row(page, item_id)
        keys("confirm", "move_down")
        assert page.bag_actions()[page.action_cursor][0] == "give"
        keys("confirm", "confirm")
        assert page.note and lab.game.party_pets()[0].held_item_id == held
        keys("confirm")
        assert page.phase == "bag" and not page.giving


def test_a_project_may_leave_holding_out(field):
    lab = field()
    page, _keys = _menu(lab, "party")
    page.menu["party"] = {"hold_items": False}
    assert "item" not in [a for a, _l in page.actions()]
    assert "give" not in [a for a, _l in page.bag_actions()]


def test_a_stone_evolves_the_one_it_suits_and_candy_grows_one(field):
    lab = field()
    page, keys = _menu(lab, "bag")
    page.list_cursor = _bag_row(page, "stone")
    keys("confirm", "confirm")
    assert page.phase == "bag_target"
    pets = lab.game.party_pets()
    assert page.slot_label(pets[0]) and not page.slot_label(pets[1])
    keys.shot("bag_stone")
    keys("confirm")
    assert pets[0].species_id == "dd" and "evolved" in page.note
    keys("confirm")
    page.list_cursor = _bag_row(page, "candy")
    keys("confirm", "confirm", "move_down", "confirm")
    assert pets[1].level == 11 and "Lv11" in page.note


def test_an_egg_shows_no_level_no_stats_and_holds_nothing(field):
    lab = field(party_size=4)
    lab.game.give_egg("cc", steps=1000)
    page, keys = _menu(lab, "party")
    page.list_cursor = 3
    keys("confirm")
    assert "item" not in [a for a, _l in page.actions()]
    keys.shot("party_egg")
    keys("confirm", "move_right")
    assert page.phase == "summary" and page.page == 0
    keys.shot("summary_egg")


def test_the_summary_names_the_trait_and_marks_gender_and_the_rare_look(field):
    from asteria.rpg.characters.abilities import PassiveDefinition

    lab = field()
    lab.db.passives["bold"] = PassiveDefinition("bold", display_name="Bold Heart")
    pet = lab.game.party_pets()[0]
    pet.trait_id, pet.variant, pet.held_item_id = "bold", True, "berry"
    page, keys = _menu(lab, "party")
    written = []
    text = page._text
    page._text = lambda value, *a, **k: written.append(str(value)) or text(value, *a, **k)
    keys("confirm", "confirm")
    assert page.phase == "summary" and "Bold Heart" in written and "Berry" in written
    keys.shot("summary")


# -- the Pets screen ----------------------------------------------------------------------------
def test_storage_in_boxes_turns_box_by_box_and_fills_them_in_order(field):
    lab = field(box_count=3, box_size=2, party_size=2)
    game = lab.game
    for _ in range(3):
        game.add_pet("bb", level=3)
    assert [p.box for p in game.stored_pets()] == [0, 0, 1, 1]
    screen = PetsScreen(lab.rt)
    keys = Keys(lab, screen)
    keys("move_right")
    assert (screen.column, screen.box, len(screen.pets())) == ("storage", 0, 2)
    keys.shot("boxes")
    keys("move_right", "move_right")
    assert screen.box == 2 and screen.pets() == ()
    keys.shot("box_empty")
    keys("move_right")
    assert screen.column == "party"
    keys("move_left")
    assert (screen.column, screen.box) == ("storage", 2)
    keys("move_right", "confirm")  # into the box shown last
    assert [p.box for p in game.stored_pets()].count(2) == 1
    game.add_pet("bb")
    assert game.no_place_for_more() is False
    game.add_pet("bb")
    assert game.no_place_for_more()
    with pytest.raises(GameSessionError):
        game.move_pet_to_storage(game.party_pets()[0].instance_id)


def test_nothing_more_is_caught_when_every_box_is_full(field):
    lab = field(box_count=1, box_size=1, party_size=2)
    lab.game.save.rpg_state.inventory.add("pet_ball", 1)
    lab.game.start_encounter("wild_cubs")
    foe = lab.game.active_enemy_ids()[0]
    assert lab.game.no_place_for_more() and lab.game.capture_chance(foe, "pet_ball") is None
    with pytest.raises(GameSessionError):
        lab.game.attempt_capture(MINE, foe, item_id="pet_ball")
    assert lab.game.save.rpg_state.inventory.count("pet_ball") == 1


def test_letting_go_asks_first_and_the_last_one_stays(field):
    lab = field()
    screen = PetsScreen(lab.rt)
    keys = Keys(lab, screen)
    keys("x")
    assert screen.asking is not None
    keys.shot("let_go")
    keys("cancel")
    assert len(lab.game.pets()) == 3 and not screen.closed
    keys("x", "confirm", "x", "confirm")
    assert len(lab.game.pets()) == 1
    keys("x", "confirm")
    assert len(lab.game.pets()) == 1 and screen.message


def test_the_pets_screen_gives_takes_and_puts_first(field):
    lab = field()
    screen = PetsScreen(lab.rt)
    keys = Keys(lab, screen)
    keys("h")
    assert "badge" not in screen.giving[1] and "berry" in screen.giving[1]
    keys.shot("hold_what")
    screen.item_index = screen.giving[1].index("berry")
    keys("confirm")
    pet = lab.game.party_pets()[0]
    assert pet.held_item_id == "berry"
    keys.shot("pets_held")
    keys("h")
    assert pet.held_item_id == ""
    keys("move_down", "f")
    assert lab.game.party_pets()[0].species_id == "cc" and lab.game.party_pets()[1] is pet


def test_the_rare_look_has_its_own_battle_pictures(field, tmp_path):
    lab = field()
    folder = tmp_path / "pictures"
    folder.mkdir()
    for name, colour in (("front_aa", (10, 200, 10)), ("front_variant_aa", (200, 10, 10))):
        picture = pygame.Surface((64, 64))
        picture.fill(colour)
        pygame.image.save(picture, str(folder / f"{name}.png"))
    lab.rt.manifest["battle"]["creature_screen"].update(
        front=f"{folder}/front_{{species}}.png",
        front_variant=f"{folder}/front_variant_{{species}}.png",
    )
    page, _keys = _menu(lab, "party")
    assert page._front_picture("aa").get_at((5, 5))[:3] == (10, 200, 10)
    assert page._front_picture("aa", True).get_at((5, 5))[:3] == (200, 10, 10)
    assert page._front_picture("bb", True) is None


def test_species_written_before_still_read():
    plain = PetSpeciesDefinition("a", "A", stats={HP: 5}, growth={})
    assert PetSpeciesDefinition.from_data(plain.to_data()) == plain
