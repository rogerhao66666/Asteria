"""The edge fade keeps its pixels and supports Pillow releases before 12.1."""

import pytest

from reference_projects.full_verification_demo.trial_lucifer import fade_cut_edges

Image = pytest.importorskip("PIL.Image")
pytestmark = pytest.mark.filterwarnings("error::DeprecationWarning")


@pytest.fixture(autouse=True, params=[False, True], ids=["installed-api", "pre-12.1-api"])
def pillow_api(request, monkeypatch):
    if request.param:
        monkeypatch.delattr(Image.Image, "get_flattened_data", raising=False)


@pytest.mark.parametrize(
    ("edge", "transpose"),
    [
        ("left", None),
        ("right", Image.Transpose.FLIP_LEFT_RIGHT),
        ("top", Image.Transpose.TRANSPOSE),
        ("bottom", Image.Transpose.ROTATE_90),
    ],
)
@pytest.mark.parametrize(
    ("width", "rows"),
    [
        (
            1,
            [
                (127, 255, 255, 255, 255, 255, 255),
                (63, 128, 128, 128, 128, 128, 128),
                (20, 41, 41, 41, 41, 41, 41),
            ],
        ),
        (
            2,
            [
                (85, 170, 255, 255, 255, 255, 255),
                (42, 85, 128, 128, 128, 128, 128),
                (13, 27, 41, 41, 41, 41, 41),
            ],
        ),
        (
            5,
            [
                (42, 85, 127, 170, 212, 255, 255),
                (21, 42, 63, 85, 106, 128, 128),
                (6, 13, 20, 27, 34, 41, 41),
            ],
        ),
        (
            9,
            [
                (25, 51, 76, 102, 127, 153, 178),
                (12, 25, 38, 51, 63, 76, 89),
                (4, 8, 12, 16, 20, 24, 28),
            ],
        ),
    ],
)
def test_fade_preserves_rgb_and_scales_alpha(edge, transpose, width, rows):
    frame = Image.new("RGBA", (7, 3), (17, 83, 201, 255))
    frame.putalpha(Image.frombytes("L", frame.size, bytes([255] * 7 + [128] * 7 + [41] * 7)))
    expected = Image.frombytes("L", frame.size, bytes(a for row in rows for a in row))
    if transpose is not None:
        frame = frame.transpose(transpose)
        expected = expected.transpose(transpose)
    before = frame.tobytes()

    faded = fade_cut_edges(frame, edges=(edge,), width=width)

    assert faded.mode == "RGBA" and faded.size == frame.size
    assert faded.getchannel("A").tobytes() == expected.tobytes()
    assert faded.convert("RGB").tobytes() == frame.convert("RGB").tobytes()
    assert frame.tobytes() == before


def test_fade_preserves_rounding_for_every_alpha_value():
    frame = Image.new("RGBA", (256, 1), (17, 83, 201, 255))
    frame.putalpha(Image.frombytes("L", frame.size, bytes(range(256))))

    faded = fade_cut_edges(frame, edges=("top",), width=2)

    assert faded.getchannel("A").tobytes() == bytes(alpha // 3 for alpha in range(256))


@pytest.mark.parametrize("include_bottom", [False, True])
def test_overlapping_fades_use_nearest_edge_and_default_keeps_feet(include_bottom):
    frame = Image.new("RGBA", (4, 3), (17, 83, 201, 255))
    if include_bottom:
        faded = fade_cut_edges(frame, edges=("left", "top", "right", "bottom"), width=2)
        bottom = [85, 85, 85, 85]
    else:
        faded = fade_cut_edges(frame, width=2)
        bottom = [85, 170, 170, 85]

    assert faded.getchannel("A").tobytes() == bytes([85] * 4 + [85, 170, 170, 85] + bottom)


@pytest.mark.parametrize("alpha", [0, 40, 41, 128, 255])
@pytest.mark.parametrize("edges", [(), ("left",), ("left", "top", "right", "bottom")])
def test_unselected_or_untouched_edges_leave_frame_unchanged(alpha, edges):
    frame = Image.new("RGBA", (5, 4), (17, 83, 201, 0))
    frame.paste((17, 83, 201, alpha), (1, 1, 4, 3))
    before = frame.tobytes()

    assert fade_cut_edges(frame, edges=edges) is frame
    assert frame.tobytes() == before


@pytest.mark.parametrize("alpha", [0, 40])
def test_faint_pixels_at_edges_do_not_trigger_fade(alpha):
    frame = Image.new("RGBA", (7, 3), (17, 83, 201, alpha))
    assert fade_cut_edges(frame) is frame


def test_zero_width_preserves_pixels():
    frame = Image.new("RGBA", (7, 3), (17, 83, 201, 128))
    assert fade_cut_edges(frame, width=0).tobytes() == frame.tobytes()
