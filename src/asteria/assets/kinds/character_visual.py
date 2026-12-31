"""Generic character visuals for placing a playable character on a map.

A ``CharacterVisualSet`` is what ``CreateCharacterCommand`` needs: a walking
sprite sheet as a canonical asset (first in ``canonical_assets``), its frame
size and standing anchor, and optionally files the command owns. It can come
from any source — a plain walking sheet from a free asset pack or a
Character Generator bundle — so character placement does not depend on the
Generator.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from asteria.assets.canonical import AssetSource, CanonicalAsset

WALK_COLUMNS = 3
WALK_ROWS = 4  # down, left, right, up
DIRECTIONS_4 = ("down", "left", "right", "up")
DIRECTIONS_8 = (
    "down",
    "down_left",
    "left",
    "up_left",
    "up",
    "up_right",
    "right",
    "down_right",
)

# Square-frame standard RPG / ARPG sheet layouts checked in priority order.
# (3, 4) precedes (6, 8) because both share a 0.75 aspect ratio and RPG Maker MV/MZ 3x4 is default.
_SQUARE_WALK_LAYOUTS = (
    (3, 4),  # RPG Maker MV/MZ 4-dir (step1, idle, step2)
    (5, 4),  # Asteria 4-dir (idle + 4 distinct walk frames)
    (4, 4),  # RPG Maker XP / standard 4-dir (idle + 3 walk)
    (5, 8),  # Asteria 8-dir (idle + 4 distinct walk frames)
    (4, 8),  # Standard 8-dir field (idle + 3 walk)
    (6, 4),  # Smooth 6-col 4-dir walk
    (28, 8),  # Asteria ARPG 8-dir full action sheet
    (28, 4),  # Asteria ARPG 4-dir full action sheet
    (25, 8),  # Legacy ARPG 8-dir full action sheet
    (25, 4),  # Legacy ARPG 4-dir full action sheet
    (6, 8),  # Smooth 6-col 8-dir walk
)


def detect_walking_grid(
    width: int,
    height: int,
    *,
    columns: int | None = None,
    rows: int | None = None,
) -> tuple[int, int]:
    """Infer ``(columns, rows)`` for a walking or ARPG character sprite sheet.

    Supports RPG Maker MV/MZ ``3x4``, RPG Maker XP ``4x4``, Asteria ``5x4`` / ``5x8``
    (idle + 4 distinct walk frames), ``4x8`` / ``6x4`` / ``6x8``, and ARPG ``25x4``/``28x4`` /
    ``25x8``/``28x8`` sheets, as well as any explicit ``(columns, rows)`` override.
    """
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid image size ({width}x{height})")
    if columns is not None or rows is not None:
        cols = int(columns if columns is not None else WALK_COLUMNS)
        rws = int(rows if rows is not None else WALK_ROWS)
        if cols <= 0 or rws <= 0 or width % cols or height % rws:
            raise ValueError(f"image ({width}x{height}) does not divide evenly into {cols}x{rws}")
        return (cols, rws)

    for cols, rws in _SQUARE_WALK_LAYOUTS:
        if width % cols == 0 and height % rws == 0:
            fw, fh = width // cols, height // rws
            if fw != fh:
                continue
            # Avoid misclassifying arbitrary square icons (e.g. 100x100) as a 4x4 grid.
            if (cols, rws) == (4, 4) and fw % 8 != 0:
                continue
            return (cols, rws)

    # Classic tall non-square RPG Maker 3x4 sheets (e.g. 48x64 frames -> 144x256).
    if width % WALK_COLUMNS == 0 and height % WALK_ROWS == 0:
        fw, fh = width // WALK_COLUMNS, height // WALK_ROWS
        ratio = fw / max(1, fh)
        if 0.45 <= ratio <= 1.25:
            return (WALK_COLUMNS, WALK_ROWS)

    raise ValueError(
        f"image ({width}x{height}) is not a recognized walking sheet "
        "(expected 3 columns by 4 rows, or 4x4, 5x4, 4x8, 5x8, 6x4, 28x4, 28x8)"
    )


def walking_preview_column(columns: int) -> int:
    """Column index showing the clean standing pose for a sheet with ``columns`` columns."""
    if columns == 3:
        return 1  # RPG Maker MV/MZ middle standing column
    if columns >= 25:
        return 13  # Asteria ARPG dedicated idle block (cols 13..15)
    return 0  # 4-col, 5-col, 6-col sheets place standing idle in col 0


def walking_clip_specs(columns: int, rows: int) -> dict[str, dict]:
    """Build directional ``idle_<dir>`` and ``walk_<dir>`` clip dicts for ``(columns, rows)``."""
    directions = DIRECTIONS_8 if rows == 8 else DIRECTIONS_4[:rows]
    if rows not in (4, 8):
        directions = tuple(
            DIRECTIONS_4[i] if i < len(DIRECTIONS_4) else f"dir_{i}" for i in range(rows)
        )
    clips: dict[str, dict] = {}
    for row, direction in enumerate(directions):
        base = row * columns
        if columns == 3:
            idle_seq = [1]
            walk_seq = [1, 2, 1, 0]
        elif columns == 4:
            idle_seq = [0]
            walk_seq = [1, 2, 3, 0]
        elif columns == 5:
            idle_seq = [0]
            walk_seq = [1, 2, 3, 4]
        elif columns >= 25:
            idle_seq = [13, 14, 15, 14]
            walk_seq = [1, 2, 3, 0]
        elif columns > 5:
            idle_seq = [0]
            walk_seq = list(range(1, columns))
        else:
            idle_seq = [0]
            walk_seq = list(range(columns))

        clips[f"idle_{direction}"] = {
            "keyframes": [
                {"frame_index": base + idx, "duration": 0.25 if len(idle_seq) > 1 else 0.4}
                for idx in idle_seq
            ],
            "loop": True,
        }
        clips[f"walk_{direction}"] = {
            "keyframes": [{"frame_index": base + idx, "duration": 0.12} for idx in walk_seq],
            "loop": True,
        }
    return clips


def _companion_grid(
    path: Path, width: int, height: int
) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """If ``<stem>_sheet.json`` sits beside ``path``, read its frame size and grid."""
    sheet_json = path.with_name(f"{path.stem}_sheet.json")
    if not sheet_json.is_file():
        return None
    try:
        data = json.loads(sheet_json.read_text(encoding="utf-8"))
        frames = data.get("frames") or ()
        if not frames:
            return None
        fw, fh = int(frames[0]["width"]), int(frames[0]["height"])
        if fw <= 0 or fh <= 0 or width % fw or height % fh:
            return None
        return (fw, fh), (width // fw, height // fh)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _key(value):
    key = re.sub(r"[^a-z0-9_]+", "_", str(value).strip().lower()).strip("_")
    if not key:
        raise ValueError("character key is required")
    return key


@dataclass(frozen=True, slots=True)
class CharacterVisualSet:
    key: str
    canonical_assets: tuple[CanonicalAsset, ...]
    frame_size: tuple[int, int]
    anchor: tuple[int, int]
    owned_paths: tuple[Path, ...] = ()
    grid: tuple[int, int] = (WALK_COLUMNS, WALK_ROWS)

    def __post_init__(self):
        if not self.canonical_assets or self.canonical_assets[0].kind != "character.walking":
            raise ValueError("first canonical asset must be a character.walking sheet")
        width, height = (int(self.frame_size[0]), int(self.frame_size[1]))
        if width <= 0 or height <= 0:
            raise ValueError("frame size must be positive")

    @property
    def walking_asset(self):
        return self.canonical_assets[0]

    @classmethod
    def from_walking_sheet(cls, path, *, key, uri=None, frame_size=None, columns=None, rows=None):
        """Wrap a walking sprite sheet (3x4, 4x4, 5x4, 4x8, 5x8, ARPG, or ``_sheet.json``)
        that the project does not own.

        ``uri`` is the path stored in the project (relative to the project
        file when possible); it defaults to ``path``. ``frame_size`` defaults
        to the companion ``_sheet.json`` frame size or the auto-detected grid.
        """
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(path)
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size

        grid = (WALK_COLUMNS, WALK_ROWS)
        if frame_size is None:
            companion = (
                _companion_grid(path, width, height) if columns is None and rows is None else None
            )
            if companion is not None:
                frame_size, grid = companion
            else:
                try:
                    cols, rws = detect_walking_grid(width, height, columns=columns, rows=rows)
                except ValueError as exc:
                    raise ValueError(f"{path.name}: {exc}") from exc
                grid = (cols, rws)
                frame_size = (width // cols, height // rws)
        else:
            fw, fh = int(frame_size[0]), int(frame_size[1])
            if fw > 0 and fh > 0 and width % fw == 0 and height % fh == 0:
                grid = (width // fw, height // fh)
        key = _key(key)
        frame_size = (int(frame_size[0]), int(frame_size[1]))
        asset = CanonicalAsset(
            f"character/{key}/walking",
            "character.walking",
            AssetSource(str(uri if uri is not None else path), "walking_sheet"),
            tags=frozenset({"character"}),
            metadata=(("representation", "walking"), ("grid", grid)),
        )
        return cls(key, (asset,), frame_size, (frame_size[0] // 2, frame_size[1]), grid=grid)
