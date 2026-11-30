"""App icon (1.1.5): microphone with lines of text beside it for the live transcript.

Checks the icon as drawn, at every size the app and the Windows icon file use: the text lines are there, the tray's
state dot never covers them, the colours pass contrast and red-green colour-vision checks, and packaging/vrp.ico was
made from the same drawing.
"""
import struct
from pathlib import Path

import pytest
from colour_check import contrast, cvd_distance, ciede2000

SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
ROOT = Path(__file__).resolve().parent.parent


def _pixels(img, hex_colour, tol=24):
    """(x, y) of every opaque pixel within tol of the colour."""
    from PySide6.QtGui import QColor
    want = QColor(hex_colour)
    out = []
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 200 and abs(c.red() - want.red()) + abs(c.green() - want.green()) + \
                    abs(c.blue() - want.blue()) <= tol:
                out.append((x, y))
    return out


def _count(img, hex_colour):
    return len(_pixels(img, hex_colour))


def _image(icon, size):
    from PySide6.QtCore import QSize
    img = icon.pixmap(QSize(size, size)).toImage()
    assert (img.width(), img.height()) == (size, size)
    return img


@pytest.mark.parametrize("size", SIZES)
def test_text_lines_are_drawn_beside_the_microphone(qapp, size):
    from vrp.ui import icons
    img = _image(icons.app_icon(), size)
    lines = _pixels(img, icons.CAPTION.name())
    assert len(lines) >= 6, f"no text lines at {size} px"
    rows = {y for _, y in lines}
    groups = sum(1 for y in rows if y - 1 not in rows)                 # separate lines, top to bottom
    assert groups == (3 if size >= 24 else 2), (size, sorted(rows))
    # The lines are on the right, the white microphone on the left; they do not touch.
    white = _pixels(img, "#ffffff", tol=60)
    assert white and min(x for x, _ in lines) > max(x for x, _ in white)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("state", ["recording", "rec_paused", "armed", "playing", "idle"])
def test_the_tray_state_dot_does_not_cover_the_text_lines(qapp, size, state):
    from vrp.ui import icons
    plain = _count(_image(icons.app_icon(), size), icons.CAPTION.name())
    tray = _count(_image(icons.tray_icon(state), size), icons.CAPTION.name())
    assert tray == plain, f"{state} dot covers {plain - tray} pixels of the text lines at {size} px"


def test_icon_colours_contrast_and_colour_vision(qapp):
    from vrp.ui import icons
    navy, caption = icons.NAVY.name(), icons.CAPTION.name()
    assert contrast(caption, navy) >= 4.5
    assert contrast(icons.WHITE.name(), navy) >= 4.5
    # The text lines must never look like a state colour, for normal, deutan and protan vision.
    for state in (icons.RED, icons.AMBER, icons.GREEN):
        assert ciede2000(caption, state.name()) >= 40
        for kind in ("deutan", "protan"):
            assert cvd_distance(caption, state.name(), kind) >= 40, (state.name(), kind)


def test_windows_icon_file_is_the_same_drawing(qapp):
    """packaging/vrp.ico (shortcuts) must be regenerated whenever the drawing changes."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage
    from vrp.ui import icons
    data = (ROOT / "packaging" / "vrp.ico").read_bytes()
    _, kind, count = struct.unpack_from("<HHH", data, 0)
    assert kind == 1 and count >= 8
    seen = set()
    for i in range(count):
        w, h, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        w = w or 256
        img = QImage.fromData(data[offset:offset + size], "PNG")
        assert not img.isNull() and img.width() == w
        drawn = icons.app_icon().pixmap(QSize(w, w)).toImage().convertToFormat(img.format())
        assert img == drawn, f"vrp.ico {w} px differs from the icon the app draws: run packaging/make_icon.py"
        seen.add(w)
    assert {16, 32, 48, 256} <= seen
