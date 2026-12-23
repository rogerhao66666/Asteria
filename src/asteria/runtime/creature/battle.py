"""The creature battle screen: a one-on-one battle drawn the way handheld creature-collecting
games of the GBA era draw it, at their own 240 x 160 resolution scaled up by whole pixels.

The foe stands on its platform at the top right with an info box (name, level, health bar) at
the top left; the player's creature stands at the bottom left, seen from behind, with an info
box (name, level, health bar, health numbers, experience bar) at the right. The bottom of the
screen is the message window; when it is the player's turn the right half shows four
commands - fight, bag, party, run - and fight opens the creature's moves with their uses and
type. Everything is told through messages that wait for the confirm key, while health bars
drain and creatures appear, faint, switch and are caught in balls.

A project turns it on with the playtest manifest's ``battle.style: "creature"``; the rules are
the engine's creature party (``rpg.pets.PetRules``): the stage creature of each side fights,
the bench comes in when one falls, capture items come from the capture rules. Nothing here
names a game: every word goes through ``game.tr`` (``creature.*`` keys) and every picture is
project art found by the paths in ``battle.creature_screen`` (``front``, ``back``, ``trainer``
and ``background`` with ``{species}`` / ``{trainer}``); a missing picture is drawn as a plain
shape of the same size, so the battle always plays.

``battle.creature_screen.trainers`` maps an encounter id to a trainer: ``name``, ``title``
(the class shown before the name), ``sprite`` (a ``{trainer}`` key) and ``prize`` (currency).
An encounter tagged ``legendary`` opens with its own line. ``encounters`` maps an encounter id
to its own words: ``no_running_text`` is said when running is refused there; ``player_name`` /
``player_back`` stand for the player's (someone else's battle) and ``auto_choices`` (``["move",
id]`` / ``["ball", item]`` in order, ``auto_delay`` seconds apart) are chosen by the game.

``front_variant`` and ``back_variant`` are the pictures of a creature with the rare look (Pet
Rules, Rare Look Chance); without them it is drawn as any other. ``egg`` is the picture of an
egg in the party and on its page.

``sprite_offsets`` (a JSON path or a table) moves each species' picture from its battle spot:
``{species: {"front": dy, "back": dy, "lift": dy}}`` - the foe's picture is drawn ``front``
pixels lower and ``lift`` higher (a flier), the player's ``back`` pixels lower.

``music`` picks the tracks by the kind of battle: ``wild``, ``trainer``, ``legendary`` and
``victory_wild`` / ``victory_trainer`` (a trainer may name its own ``music`` and
``victory_music``; an encounter tag ``music:<key>`` picks any key of ``music``). A missing
key keeps the manifest's battle track.

Optional pictures replace the drawn parts one by one (paths in ``battle.creature_screen``):
``background`` (240 x 160), ``window_message`` / ``window_commands`` / ``window_moves`` (the
bottom 240 x 48 in its three states), ``healthbox_foe`` / ``healthbox_mine``, ``hp_label``
(24 x 8, drawn before the bar), ``hp_bar`` (``{"green", "yellow", "red"}``: strips of nine 8 x 8
tiles, 0 to 8 pixels filled), ``exp_bar`` (the same for experience) and ``font`` (a
``graphics.bitmap_font`` JSON; text it cannot draw falls back to a system face). ``layout``
moves any point of ``LAYOUT`` and ``colours`` any text colour pair of ``COLOURS``.
``backgrounds`` picks the background by where and whom the battle is fought - rows of
``picture``, each drawn only when all it names fit: ``tag`` (a property of the map tile the
player stands on), ``unless_tag`` (a property that tile must not have), ``scenes`` (the scenes
it is for), ``switch`` (a switch that is on), ``variable`` with ``value`` (a variable holding
that value), ``weather`` (the field's weather) and ``encounter_tag`` (a property of the
encounter), and the first row that fits is drawn, else the map area's own battle background,
else ``background``.

The opening: the foe (or its trainer) slides in from the left while the player's back picture
(``player_back``: frames of ``player_back_size`` under each other - standing, then throwing)
slides in from the right; creatures come out of a ball (``ball``: square frames under each
other - closed, opening, open) and grow from it, go back into it when called back, and their
info boxes slide in from their edges. ``ball_spin``: the turns a thrown ball makes in flight (0:
it does not spin). A switch's lines follow the foe's health as the
handheld games do ("Go!" / "Do it!" / "Go for it" / "Your foe's weak!", "that's enough" /
"come back" / "OK!" / "good!"); before a trainer's next creature the player is asked whether
to change theirs, and after a faint in the wild whether to send the next one (no: run). The
party screen lists the creatures in the battle's order (the one out first).

The rules' words: ``miss_tag`` / ``crit_tag`` (the hit-check outcome tags told as a miss and a
critical blow), ``effectiveness_rules`` (the id prefix of the interaction rules that count as
effectiveness - the type chart, not a critical blow), ``counters`` (battle counters told as
stat stages: ``{counter: name}``), ``state_messages`` (``{state: {applied, already, tick,
prevented, expired, cured}}``, with ``{name}``) and ``status_icons`` (``{state: picture}``,
drawn over the bar's HP label, or at ``status_at[side]`` from the info box's corner);
``outcome_lines`` (``{outcome tag: line}``, with ``{name}``: a hit whose interaction gave that
tag is told so - "protected itself!"). A trainer's ``defeat_text`` (a line or a list of pages)
is said by the trainer, back on the screen, after the win.

Several creatures a side: an encounter says how many fight at once, and each of the player's is
asked in turn (cancel goes back to the one before). ``layout`` has a place for each of them:
``foe1of2_at`` is the middle of the first of two foes and ``foe1of2_box`` the corner of its info
box, ``mine2of2_at`` the middle of the player's second, and so on up to three a side (``foe_at``
and ``mine_at`` when one fights alone). ``small_box`` moves what is written in those smaller
info boxes, for the ``foe`` and for ``mine``: ``name_at``, ``level_at``, ``hp_at`` and
``hp_text_at``, counted from the box's corner; ``healthbox_foe_small`` and
``healthbox_mine_small`` are their pictures. With three a side the boxes are narrower and lie
in a row: ``narrow_box``, ``healthbox_foe_narrow`` and ``healthbox_mine_narrow`` are theirs.

The bottom windows and the balls are ``layout`` points too. ``message1_at`` and ``message2_at``
are where the two lines of a message start and ``message_arrow`` is the mark that waits for a
key. ``commands_box`` is the top-left corner of the command window. ``command1_at``,
``command2_at``, ``command3_at`` and ``command4_at`` are its words: fight, bag, party and run.
``move1_at``, ``move2_at``, ``move3_at`` and ``move4_at`` are the four moves. ``move_info_box``
is the corner of the window beside them, with ``pp_at`` for its word, ``pp_count_at`` for the
right edge of the uses left and ``type_at`` for the type. ``yes_no`` is the corner of the
question's yes and no. ``ball_from_mine`` and ``ball_from_foe`` are where the ball a creature
comes out of is thrown from, and ``throw_from`` is where a ball thrown to catch one starts. The
mouse follows the words wherever they are. A trainer, the player and the info boxes leave and
come in by the side edge nearer to where they stand.

``strips`` makes a species' pictures move: rows of ``species`` (* for every species), ``side``
(front, back or both), ``frames`` (how many the picture holds, side by side or one under the
other), ``seconds`` (how long each shows), ``scale`` and ``flip`` (turned round left to right),
and a picture without a row is drawn still.

``party`` has the party screen's pictures, its ``places`` and its ``colours``: ``slot1`` to
``slot6`` are the creatures' boards, ``icon1`` and ``ball1`` what is drawn over the first of
them, ``first_name`` and the like the words inside the first slot and ``other_name`` inside the
others, ``cancel`` the way out and ``message`` the line asking for one. ``bag`` is the same for
the bag: ``list`` is where the goods stand (as many rows as fit in it), ``pocket`` the pocket's
name, ``description`` the chosen item's words (four numbers also say how wide they run and how high
they stand) and ``icon`` its picture."""

from __future__ import annotations

from asteria.presentation.screens.creature import creature_settings
from asteria.runtime.creature.battle_doubles import BattleDoublesMixin, small_layout
from asteria.runtime.creature.battle_draw import BattleDrawMixin
from asteria.runtime.creature.battle_menus import BattleMenusMixin
from asteria.runtime.creature.battle_news import BattleNewsMixin
from asteria.runtime.creature.battle_party import BattlePartyMixin
from asteria.runtime.creature.battle_places import WINDOW_LAYOUT, BattlePlacesMixin
from asteria.runtime.creature.battle_round import BattleRoundMixin
from asteria.runtime.creature.battle_story import BattleStoryMixin
from asteria.runtime.creature.battle_style import FOE_CENTRE, MINE_CENTRE, H, W
from asteria.runtime.creature.page_places import PagePlacesMixin

# every point a project can move (battle.creature_screen.layout): boxes are top-left corners,
# names and bars start there, "level" and "hp_text" are right edges
LAYOUT = {
    "foe_box": (12, 14),
    "mine_box": (126, 72),
    "foe_name": (20, 15),
    "foe_level": (106, 15),
    "foe_hp": (52, 31),
    "mine_name": (140, 73),
    "mine_level": (226, 73),
    "mine_hp": (174, 89),
    "mine_hp_text": (222, 94),
    "exp": (158, 106),
    "foe_at": FOE_CENTRE,
    "mine_at": MINE_CENTRE,
    **WINDOW_LAYOUT,
    **small_layout(),
}


COLOURS = {  # (letter, shadow) of each kind of text
    "message": ((248, 248, 248), (104, 88, 112)),
    "menu": ((72, 72, 72), (208, 208, 200)),
    "box": ((64, 64, 64), (216, 208, 176)),
}


MSG_TEXT, MSG_SHADOW = (248, 248, 248), (104, 88, 112)


class CreatureBattleScreen(
    BattleStoryMixin,
    BattleRoundMixin,
    BattleNewsMixin,
    BattleMenusMixin,
    BattleDrawMixin,
    BattlePartyMixin,
    BattleDoublesMixin,
    BattlePlacesMixin,
    PagePlacesMixin,
):
    """Made when a battle starts; each frame ``update(dt, events)`` then ``draw()``.
    ``done`` turns true when the battle is over and the field resumes; ``defeated`` when the
    player lost."""

    def __init__(self, runtime):
        self.rt = runtime
        self.game = runtime.game
        self.pg = runtime.pg
        # the project's settings (Creature screens…), else the manifest's (V5)
        self.settings = creature_settings(runtime, "battle.creature_screen")
        # opaque pixels with an alpha channel: the window's surface keeps per-pixel alpha, and a
        # plain surface blitted onto it left alpha 0 (frames captured as see-through)
        self.surface = self.pg.Surface((W, H), self.pg.SRCALPHA)
        self.time = 0.0
        self.done = self.defeated = False
        self.steps = []
        self.step = None
        self.step_time = 0.0
        self.shown_chars = 0.0
        self.message = ""
        self.phase = "story"  # story / command / fight / bag / party
        self.cursor = 0
        self.list_cursor = 0
        self.pocket = 0
        self.forced_switch = False
        self.free_switch = False  # a switch offered before a trainer's next creature (no turn)
        self.party_note = ""
        self.choice = None
        self.shown_hp = {}  # member id -> health drawn on the bar now
        self.max_hp = {}  # member id -> its top health, kept after the battle ends
        self.target_hp = {}  # member id -> health the bar is draining towards
        self.visible = {"heroes": None, "enemies": None}  # the creature drawn on each side
        self.trainer_shown = False
        self.throw = None  # the ball in flight: {"start", "shakes", "caught", "member"}
        self.flash = {}  # member id -> seconds left blinking (a hit)
        self.drop = {}  # member id -> seconds into fainting
        self._images = {}
        self._fonts = {}
        self.layout = {
            **LAYOUT,
            **{k: tuple(v) for k, v in self.settings.get("layout", {}).items()},
        }
        self.colours = {
            **COLOURS,
            **{k: (tuple(v[0]), tuple(v[1])) for k, v in self.settings.get("colours", {}).items()},
        }
        self._begin_pages()
        self.font = self._load_font("font")
        # the party screen's smaller face (``font_small``), else the main one
        self.font_small = self._load_font("font_small") or self.font
        self._cjk = {}
        self._glyphs = {}
        self._remember_hp()
        encounter = self.game.project.rpg_database.encounters.get(self.game.encounter_id or "")
        self.tags = set(encounter.tags) if encounter is not None else set()
        self.usable_items = set(encounter.usable_items) if encounter is not None else set()
        self.trainer = dict(self.settings.get("trainers", {}).get(self.game.encounter_id, {}))
        self.game.trainer_battle = bool(self.trainer)
        # per-encounter words: "no_running_text" (what refusing to run says in this battle)
        self.encounter = dict(self.settings.get("encounters", {}).get(self.game.encounter_id, {}))
        if self.encounter.get("player_back"):  # someone else's battle (a tutorial)
            self.settings = {**self.settings, "player_back": self.encounter["player_back"]}
        # a battle the game plays by itself: its choices in order (["move", id], ["ball", id])
        self.auto_choices = [tuple(c) for c in self.encounter.get("auto_choices") or ()]
        self._auto_at = None
        # counters the battle moves (stat stages) -> their names; ailment lines by state id
        self.counter_names = dict(self.settings.get("counters") or {})
        self.state_messages = dict(self.settings.get("state_messages") or {})
        self.sounds = dict(self.settings.get("sounds") or {})
        self.weather_rules = dict(self.settings.get("weather") or {})
        self.low_beep_at = 0.0
        self.counter_seen = {}  # (member id, counter) -> the value last told
        self.order = []  # the battle's party order (instance ids): the creature out comes first
        self.foe_hp_mark = None  # the foe's health when someone was last sent in
        self.prompt = None  # a yes / no question: {"kind", "cursor", "member"}
        self.slides = {}  # "intro" / "trainer_out" / "back_out" -> (start, seconds)
        self.boxes = {"heroes": None, "enemies": None}  # when each info box began sliding in
        self.grow = {}  # member id -> (start, seconds, appearing): out of / into a ball
        self.ball = None  # a ball in flight to a spot: {"start", "side"}
        self.back_shown = False  # the player's back picture (before the first throw)
        self.back_frame = 0
        self._begin_places()
        self._intro()

    BOX_KEYS = {
        "enemies": ("foe_box", "foe_name", "foe_level", "foe_hp"),
        "heroes": ("mine_box", "mine_name", "mine_level", "mine_hp", "mine_hp_text", "exp"),
    }

    BAG_POCKETS = ("items", "balls")


__all__ = ["CreatureBattleScreen"]
