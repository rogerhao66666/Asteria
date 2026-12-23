"""UI_PLAN_2 V2: the message window as layout data - the ordinary window through the
``dialogue`` / ``dialogue_choice`` layouts, the picture window as project data (no longer
manifest-only) with the editor's one-click conversion drawing the very same pixels."""

import json

import pytest

from asteria.events.dialogue import ChoiceRequest, DialogueChoice, DialogueLine, DialogueRequest
from asteria.presentation.screens.menu_layout import MenuElement, MenuLayout
from asteria.presentation.text.dialogue_window import DialogueWindowStyle

GOLD = (255, 200, 0)


def _layout(runtime, screen_id, *elements):
    library = runtime.project.battle_presentation_library
    library.set("menu_layout", screen_id, MenuLayout(screen_id, tuple(elements)))


def _draw(runtime, request):
    from asteria.runtime.menus.dialogue import draw_message_window

    runtime.screen.fill((0, 0, 0))
    draw_message_window(runtime, request, getattr(request, "line", None))
    return runtime.pg.image.tobytes(runtime.screen, "RGB")


# --- data ------------------------------------------------------------------------------------
def test_the_picture_window_record_is_written_only_when_it_differs():
    assert DialogueWindowStyle().to_data() == {}
    style = DialogueWindowStyle(window="ui/win.png", font="pix", speeds=(20, 40, 120))
    data = style.to_data()
    assert data == {"window": "ui/win.png", "font": "pix", "speeds": [20.0, 40.0, 120.0]}
    assert DialogueWindowStyle.from_data(data) == style
    settings = style.settings()
    assert settings["font_id"] == "pix" and settings["window"] == "ui/win.png"
    assert settings["colours"] == [[98, 98, 98], [213, 213, 205]]
    assert "arrow" not in settings  # unset: the drawing code's own default
    assert DialogueWindowStyle(window="w.png", enabled=False).settings() is None
    assert DialogueWindowStyle().settings() is None  # no picture: the ordinary window
    with pytest.raises(ValueError):
        DialogueWindowStyle(line_height=0)
    with pytest.raises(ValueError):
        DialogueWindowStyle.from_data({"windw": "x"})


def test_a_manifest_window_reads_into_the_record():
    dialogue = {
        "window": "w.png",
        "text_area": [8, 4, 200, 30],
        "line_height": 14,
        "colours": [[1, 2, 3], [4, 5, 6]],
        "speeds": [10, 20],
        "arrow": "a.png",
        "choice_frame": "f.png",
        "choice_right": 230,
        "cancel_picks_last": True,
    }
    style = DialogueWindowStyle.from_manifest(dialogue, "pix", "ok.ogg")
    assert style.text_area == (8, 4, 200, 30) and style.line_height == 14
    assert style.letter_color == (1, 2, 3) and style.shadow_color == (4, 5, 6)
    assert style.speeds == (10.0, 20.0) and style.choice_right == 230
    assert style.choice_bottom is None and style.cancel_picks_last
    assert style.font == "pix" and style.confirm_sound == "ok.ogg"


# --- the ordinary window ---------------------------------------------------------------------
LINE = DialogueRequest(DialogueLine("Hello there", "Hana"))


def test_without_a_layout_the_window_is_the_engines(runtime):
    plain = _draw(runtime, LINE)
    canvas_boxes = runtime._menu_boxes = {}  # record what the canvases draw
    assert _draw(runtime, LINE) == plain
    assert {"window", "speaker", "text", "continue"} <= set(canvas_boxes["dialogue"])
    # 960 x 540: the window is (60, 310, 840, 130), drawn in the engine's panel
    assert runtime.screen.get_at((300, 320))[:3] != (0, 0, 0)


def test_the_layout_moves_the_window_and_styles_its_pieces(runtime):
    _layout(
        runtime,
        "dialogue",
        MenuElement("window", rect=(100, 40, 500, 160), fill=(20, 60, 20, 255), border=GOLD),
        MenuElement("continue", "hint", visible=False),
        MenuElement("text", "text", rect=(130, 100, 400, 80), size=30, color=GOLD),
    )
    calls = []
    original = runtime.text

    def text(value, x, y, **kw):
        calls.append((str(value), int(x), int(y), kw.get("size"), kw.get("color")))
        return original(value, x, y, **kw)

    runtime.text = text
    _draw(runtime, LINE)
    assert runtime.screen.get_at((300, 190))[:3] == (20, 60, 20)  # the moved window
    assert ("Hana", 124, 52, 24, (255, 220, 124)) in calls  # the speaker follows it
    assert ("Hello there", 130, 100, 30, GOLD) in calls  # the line in its own text area
    assert not any(c[0].startswith("Enter") for c in calls)  # continue words hidden


def test_letters_are_typed_at_the_layouts_speed(runtime, monkeypatch):
    _layout(runtime, "dialogue", MenuElement("text", "text", fps=10))
    clock = {"now": 1000}
    monkeypatch.setattr(runtime.pg.time, "get_ticks", lambda: clock["now"])
    shown = []
    original = runtime.text

    def text(value, x, y, **kw):
        shown.append(str(value))
        return original(value, x, y, **kw)

    runtime.text = text
    _draw(runtime, LINE)
    clock["now"] = 1500  # half a second: five letters
    shown.clear()
    _draw(runtime, LINE)
    assert "Hello" in shown and "Hello there" not in shown
    clock["now"] = 5000
    shown.clear()
    _draw(runtime, LINE)
    assert "Hello there" in shown


def test_the_choice_layout_sets_columns_rows_and_the_chosen_frame(runtime):
    request = ChoiceRequest("Which?", tuple(DialogueChoice(w, n) for n, w in
                                            enumerate(("One", "Two", "Three"))))  # fmt: skip
    calls = []
    original = runtime.text

    def text(value, x, y, **kw):
        calls.append((str(value), int(x), int(y)))
        return original(value, x, y, **kw)

    runtime.text = text
    _draw(runtime, request)
    assert ("> 1. One", 84, 356) in calls and ("   2. Two", 354, 356) in calls
    _layout(
        runtime,
        "dialogue_choice",
        MenuElement("choices", "list", columns=1, row_height=40, selection_fill=GOLD),
    )
    calls.clear()
    _draw(runtime, request)
    assert ("   1. One", 84, 356) in calls  # the frame marks it, not the "> "
    assert ("   2. Two", 84, 396) in calls  # one column, 40 a row
    assert runtime.screen.get_at((80, 360))[:3] == GOLD


# --- the picture window ----------------------------------------------------------------------
def _legacy_files(root):
    """A 240 x 48 window, a two-tone font (A, B, space) and a manifest naming them."""
    from PIL import Image

    (root / "ui").mkdir(exist_ok=True)
    Image.new("RGBA", (240, 48), (250, 250, 250, 255)).save(root / "ui" / "window.png")
    sheet = Image.new("RGBA", (32, 8), (0, 0, 0, 0))
    for x in range(5):
        for y in range(7):
            sheet.putpixel((x, y), (255, 255, 255, 255))  # A: a block
            sheet.putpixel((8 + x, y), (255, 255, 255, 255) if x % 2 else (0, 0, 0, 0))
        sheet.putpixel((x + 1, 7), (128, 128, 128, 255))  # A's shadow
    sheet.save(root / "ui" / "font.png")
    font = {"image": "font.png", "cell": 8, "columns": 4, "widths": [6, 6, 4],
            "chars": {"A": 0, "B": 1, " ": 2}}  # fmt: skip
    (root / "ui" / "font.json").write_text(json.dumps(font), encoding="utf-8")
    path = root / "playable_test_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["dialogue"] = {"window": "ui/window.png", "font": "ui/font.json", "speed": 0,
                            "text_area": [12, 10, 200, 30], "line_height": 12}  # fmt: skip
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def test_the_converted_picture_window_draws_the_manifests_pixels(runtime, document_for):
    manifest = _legacy_files(runtime.resource_root)
    runtime.manifest = manifest
    line = DialogueRequest(DialogueLine("AB BA", "Hana"))

    def picture():
        runtime._dialogue_window_cache.clear()
        runtime.screen.fill((0, 0, 0))
        runtime._draw_dialogue_window(line.line)
        return runtime.pg.image.tobytes(runtime.screen, "RGB")

    from_manifest = picture()
    assert runtime.screen.get_at((480, 530))[:3] == (250, 250, 250)  # the window, scaled
    document = document_for(runtime.project, runtime.resource_root)
    from asteria.editor.menus.layout_authoring import MenuLayoutAuthoringController

    controller = MenuLayoutAuthoringController(document)
    style = controller.import_dialogue_manifest(runtime.resource_root)
    assert style.font == "dialogue" and controller.font("dialogue").colours == "two_tone"
    runtime.manifest = {**manifest, "dialogue": {}}  # the manifest no longer has it
    assert runtime.dialogue_settings()["font_id"] == "dialogue"
    assert picture() == from_manifest  # the project data draws the very same pixels
    document.undo()
    document.undo()
    assert runtime.dialogue_settings() == {}


@pytest.fixture
def document_for():
    def make(project, root):
        from asteria.editor import EditorDocument

        document = EditorDocument()
        document.set_project(project, file_path=root / "project.asteria.json")
        return document

    return make


def test_the_choice_window_grows_to_hold_every_row(runtime):
    request = ChoiceRequest("Which?", tuple(DialogueChoice(w, n) for n, w in
                                            enumerate(("One", "Two", "Three"))))  # fmt: skip
    boxes = runtime._menu_boxes = {}  # record what the canvases draw
    _draw(runtime, request)
    assert boxes["dialogue_choice"]["box"] == (60, 310, 840, 130)  # the engine's: as before
    _layout(runtime, "dialogue_choice", MenuElement("choices", "list", columns=1, row_height=50))
    _draw(runtime, request)
    # three rows of 50 from y 356: the window reaches 6 under the last (512)
    assert boxes["dialogue_choice"]["box"] == (60, 310, 840, 202)
    _layout(
        runtime,
        "dialogue_choice",
        MenuElement("choices", "list", columns=1, row_height=50),
        MenuElement("box", "panel", rect=(40, 300, 500, 100)),
    )
    _draw(runtime, request)
    assert boxes["dialogue_choice"]["box"] == (40, 300, 500, 100)  # placed: kept as it is


# --- the speaker's name board, wrapped lines, pages (D113) -----------------------------------
def test_a_long_line_wraps_and_waits_at_each_full_window(runtime):
    """``wrap`` + ``pages`` on the picture window: the text stays inside its area and the
    confirm key turns the page before it closes the line."""
    manifest = _legacy_files(runtime.resource_root)
    manifest["dialogue"].update(text_area=[12, 10, 30, 30], wrap=True, pages=True, rows=2)
    runtime.manifest = manifest
    line = DialogueLine("ABA BAB ABA BAB ABA", "Hana")  # 18 wide each, 22 with the space
    runtime._draw_dialogue_window(line)
    cache = runtime._dialogue_window_cache
    assert cache["wrapped"][1] == "ABA\nBAB\nABA\nBAB\nABA"
    assert cache["more"] and not cache["written"]
    assert runtime._next_page() and runtime._dialogue_window_cache["page"] == 1
    runtime._draw_dialogue_window(line)
    assert cache["more"] and runtime._next_page()
    runtime._draw_dialogue_window(line)
    assert cache["written"] and not runtime._next_page()  # its last window: the line closes
    runtime._draw_dialogue_window(DialogueLine("AB", "Hana"))
    assert cache["page"] == 0  # the next line starts on its first window


def test_chinese_wraps_between_letters_but_not_before_a_closing_mark():
    from asteria.runtime.playtest.dialogue_ui import wrap_pieces

    assert wrap_pieces("河水倒流，燈 ok go") == ["河", "水", "倒", "流，", "燈 ", "ok ", "go"]


def test_the_speaker_has_a_name_board_on_the_picture_window(runtime):
    from PIL import Image

    manifest = _legacy_files(runtime.resource_root)
    root = runtime.resource_root
    Image.new("RGBA", (60, 16), (200, 20, 20, 255)).save(root / "ui" / "name.png")
    manifest["dialogue"].update(name_board="ui/name.png", name_at=[8, -16], name_text_at=[4, 4])
    runtime.manifest = manifest
    top = runtime.height - 48 * (runtime.width // 240)
    runtime.screen.fill((0, 0, 0))
    runtime._draw_dialogue_window(DialogueLine("AB", "AB"))
    scale = runtime.width // 240
    left = (runtime.width - 240 * scale) // 2
    assert runtime.screen.get_at((left + 10 * scale, top - 14 * scale))[:3] == (200, 20, 20)
    runtime.screen.fill((0, 0, 0))
    runtime._draw_dialogue_window(DialogueLine("AB", ""))  # nobody speaks: no board
    assert runtime.screen.get_at((left + 10 * scale, top - 14 * scale))[:3] == (0, 0, 0)


def test_a_choice_in_the_picture_window_is_drawn_in_a_face_that_has_its_words(runtime):
    from PIL import Image

    from asteria.platform.pygame_battle_ui import cjk_font_path

    manifest = _legacy_files(runtime.resource_root)
    Image.new("RGBA", (24, 24), (30, 30, 30, 255)).save(runtime.resource_root / "ui" / "f.png")
    manifest["dialogue"].update(choice_frame="ui/f.png", choice_after_text=False)
    runtime.manifest = manifest
    used = []
    real = runtime._window_face
    runtime._window_face = lambda value: used.append((value, real(value))) or real(value)
    runtime._draw_dialogue_window(None, text="A")
    runtime._draw_choice_window(ChoiceRequest("A", (DialogueChoice("好", 1),)))
    font, face = dict(used)["好"]
    assert font is None  # the window's own bitmap font lacks it
    if cjk_font_path(runtime.pg) is not None:  # (a machine without one has only the built-in)
        assert face.size("好")[0] >= 8  # a CJK face, not the built-in one
    assert runtime._window_text_width("好") == face.size("好")[0]


def test_the_new_window_settings_round_trip_and_reach_the_editor():
    style = DialogueWindowStyle(
        window="w.png", rows=3, wrap=True, pages=True, name_board="n.png", name_at=(4, -20)
    )
    assert DialogueWindowStyle.from_data(style.to_data()) == style
    settings = style.settings()
    assert settings["rows"] == 3 and settings["wrap"] and settings["pages"]
    assert settings["name_at"] == [4, -20] and settings["name_colours"][0] == [98, 98, 98]
    back = DialogueWindowStyle.from_manifest(settings)
    assert back.rows == 3 and back.name_board == "n.png" and back.pages
