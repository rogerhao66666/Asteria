"""Where the creature battle screen's windows, words and balls go, and which way each side leaves:
the points a project moves in ``layout``, read by the drawing and by the mouse alike."""

from __future__ import annotations

from asteria.runtime.creature.battle_style import (
    BOX_TOP,
    CMD_X,
    FOE_BOX,
    INFO_X,
    MINE_BOX,
    MOVE_X,
    MSG_X,
    ROW_1,
    ROW_2,
    H,
    W,
)

# the bottom windows' corners and words, the balls' starts (battle.creature_screen.layout)
WINDOW_LAYOUT = {
    "message1_at": (MSG_X, ROW_1),
    "message2_at": (MSG_X, ROW_2),
    "message_arrow": (226, H - 12),
    "commands_box": (120, BOX_TOP),
    **{f"command{i + 1}_at": (CMD_X[i % 2], (ROW_1, ROW_2)[i // 2]) for i in range(4)},
    **{f"move{i + 1}_at": (MOVE_X[i % 2], (ROW_1, ROW_2)[i // 2]) for i in range(4)},
    "move_info_box": (160, BOX_TOP),
    "pp_at": (INFO_X, ROW_1),
    "pp_count_at": (232, ROW_1),  # the right edge of the numbers
    "type_at": (INFO_X, ROW_2),
    "yes_no": (200, 72),
    "ball_from_mine": (36, 92),
    "ball_from_foe": (W - 20, 24),
    "throw_from": (40, 90),
}


class BattlePlacesMixin:
    """The battle screen's places that follow the layout."""

    def _message_width(self):
        """How wide a line of the message window is: as much room right of it as left."""
        return max(40, W - 2 * min(self.layout["message1_at"][0], self.layout["message2_at"][0]))

    # -- which way a side leaves -----------------------------------------------------------------
    @staticmethod
    def _edge_sign(x):
        """The nearer side edge of something standing at ``x``: -1 left, 1 right."""
        return -1 if x < W / 2 else 1

    def _way_out(self, x, distance):
        """How far, and which way, a 64-wide picture at ``x`` goes to be off the screen."""
        sign = self._edge_sign(x)
        room = x if sign < 0 else W - x
        return sign * max(distance, room + 32)

    def _box_sign(self, side):
        """The edge the info box of a lone creature slides in from."""
        name, size = ("foe", FOE_BOX) if side == "enemies" else ("mine", MINE_BOX)
        return self._edge_sign(self.layout[f"{name}_box"][0] + size[2] / 2)

    # -- what the mouse points at ----------------------------------------------------------------
    def _word_spots(self, name, count, width):
        """The rectangles of ``name1_at`` to ``name<count>_at``, the cursor before each word
        counted in: as wide as there is room before the next word of the row (``width`` when the
        columns are where the engine puts them), no taller than the rows are apart."""
        places = [self.layout[f"{name}{i + 1}_at"] for i in range(4)]
        spots = []
        for x, y in places[:count]:
            row = [other[0] - x for other in places if abs(other[1] - y) < 8]
            after = [gap for gap in row if gap > 0]
            before = [-gap for gap in row if gap < 0]
            # the last word of a row gets at least the room the one before it has
            wide = min(after) if after else max(width, min(before, default=0))
            below = [o[1] - y for o in places if o[1] - y >= 8 and abs(o[0] - x) < wide]
            spots.append((x - 9, y - 3, wide, min([16, *below])))
        return spots


__all__ = ["WINDOW_LAYOUT", "BattlePlacesMixin"]
