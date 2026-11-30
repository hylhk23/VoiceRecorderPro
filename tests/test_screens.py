"""Windows stay on a connected screen (1.1.6).

Regression for the owner's report: on a laptop used with two external displays, the caption bar was out of sight
after the displays were unplugged, and turning it off and on did not bring it back. Its position, saved while the
displays were connected, was restored as it was, on no screen. These tests check the rule on plain rectangles for
the laptop's own screen and its office setup, and on the real windows: the caption bar and the main window opened at
a saved position on no screen, the caption bar turned off and on after its display went, and a screen change while
both are shown.
"""
import pytest
from PySide6.QtCore import QRect

from conftest import pump, wait_for
from vrp.ui.screens import GRIP, MARGIN, fit_rect, on_screens

# A laptop at 150 % (1280 x 800 logical, taskbar 48 high), alone and with two 1920 x 1080 displays to its right.
LAPTOP = QRect(0, 0, 1280, 752)
OFFICE = [LAPTOP, QRect(1280, 0, 1920, 1032), QRect(3200, 0, 1920, 1032)]
CAPTION = QRect(3950, 85, 820, 190)            # where the caption bar was, on the second external display


def test_a_window_on_a_display_that_is_gone_moves_to_the_laptop_screen():
    assert fit_rect(CAPTION, OFFICE, LAPTOP, "top") is None          # at the office it stays where it was
    new = fit_rect(CAPTION, [LAPTOP], LAPTOP, "top")
    assert new is not None and LAPTOP.contains(new)
    assert new.size() == CAPTION.size()
    assert new.y() == MARGIN and abs(new.center().x() - LAPTOP.center().x()) <= 1


def test_displays_to_the_left_have_negative_positions():
    left = [QRect(-1920, 0, 1920, 1032), LAPTOP]
    rect = QRect(-1500, 300, 820, 190)
    assert fit_rect(rect, left, LAPTOP) is None
    new = fit_rect(rect, [LAPTOP], LAPTOP)
    assert LAPTOP.contains(new)
    assert abs(new.center().x() - LAPTOP.center().x()) <= 1 and abs(new.center().y() - LAPTOP.center().y()) <= 1


@pytest.mark.parametrize("rect,stays", [
    (QRect(100, 100, 820, 190), True),                    # fully on the screen
    (QRect(870, 100, 820, 190), True),                    # half off the right edge: still reachable
    (QRect(1100, 100, 820, 190), False),                  # less than half on the screen
    (QRect(100, -170, 820, 190), False),                  # only the bottom shows: the title bar is above the screen
    (QRect(100, 740, 820, 190), False),                   # only the title bar's top shows above the taskbar
    (QRect(1280 - 60, 100, 820, 190), False),             # a strip too narrow to take hold of
])
def test_how_much_must_be_on_a_screen(rect, stays):
    assert on_screens(rect, [LAPTOP]) is stays
    new = fit_rect(rect, [LAPTOP], LAPTOP)
    assert (new is None) is stays
    if new is not None:
        assert LAPTOP.contains(new)


def test_a_window_larger_than_the_screen_is_made_smaller():
    big = QRect(5000, 0, 1900, 1000)
    new = fit_rect(big, [LAPTOP], LAPTOP)
    assert new.width() == LAPTOP.width() - 2 * MARGIN and new.height() == LAPTOP.height() - 2 * MARGIN
    assert LAPTOP.contains(new)


def test_no_screen_or_an_empty_window_counts_as_off_screen():
    assert not on_screens(QRect(0, 0, 100, 100), [])
    assert not on_screens(QRect(), [LAPTOP])
    assert GRIP <= 40


# ------------------------------------------------------------------ the real windows
FAR = "5000,3000"


@pytest.fixture
def make_ctl(qapp, tmp_path, monkeypatch):
    """The real window, with settings saved before it starts (as at the office), and the tests' speech engine."""
    from fake_speech import InProcWorker
    from vrp.core.engine import Engine
    from vrp.transcribe.pack import PackStatus
    ok_pack = PackStatus(True, "", "/pack", "m", "t", "v", "1.1.0", "SenseVoiceSmall int8", [])
    monkeypatch.setattr(Engine, "lt_pack_status", lambda self, refresh=False: ok_pack)
    made = []

    def make(**saved):
        import vrp.app as A
        from vrp.settings import Settings
        s = Settings()
        s.update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True, "vox.enabled": False,
                  **saved})
        c = A.AppController(qapp, A._gui_args(["--fake-audio"]))
        c.engine.transcriber.worker_factory = InProcWorker
        c.window.show()
        pump(qapp, 0.2)
        made.append(c)
        return c
    yield make
    for c in made:
        c.quit()


def _screen_areas():
    from vrp.ui.screens import available_areas
    return available_areas()


def _reachable(win):
    return on_screens(win.frameGeometry(), _screen_areas())


def test_caption_bar_saved_on_a_display_that_is_gone_opens_on_the_screen(qapp, make_ctl):
    c = make_ctl(**{"lt.enabled": True, "ui.caption_bar": True, "ui.caption_geometry": FAR + ",820,190"})
    cap = c.window._caption
    assert cap is not None and cap.isVisible()
    assert _reachable(cap), cap.frameGeometry()
    room = max(a.width() for a in _screen_areas()) - 2 * MARGIN
    assert cap.width() == min(820, room)                        # the size is kept when it fits


def test_caption_bar_turned_off_and_on_after_its_display_went(qapp, make_ctl):
    """The owner's steps: the caption bar was out of sight; turning it off and on again did not bring it back."""
    c = make_ctl(**{"lt.enabled": True, "ui.caption_bar": True})
    w = c.window
    c.settings.set("ui.caption_bar", False)
    pump(qapp, 0.1)
    cap = w._caption_win
    assert cap is not None and not cap.isVisible()
    cap.setGeometry(5000, 3000, 820, 190)                       # its display was unplugged while it was hidden
    c.settings.set("ui.caption_bar", True)
    pump(qapp, 0.2)
    assert cap.isVisible() and _reachable(cap), cap.frameGeometry()


def test_a_screen_change_brings_both_windows_back(qapp, make_ctl):
    c = make_ctl(**{"lt.enabled": True, "ui.caption_bar": True})
    w, cap = c.window, c.window._caption
    cap.move(5000, 3000)                                        # Windows left them where a display was
    w.move(6000, 4000)
    pump(qapp, 0.05)
    w.screen_guard._changed()                                   # what a display plugged in or out sends
    assert wait_for(qapp, lambda: _reachable(cap) and _reachable(w), 3), (cap.frameGeometry(), w.frameGeometry())
    x, y, _ww, _hh = (int(v) for v in c.settings.get("ui.caption_geometry").split(","))
    assert on_screens(QRect(x, y, 820, 190), _screen_areas())   # the new place is what is saved


def test_main_window_saved_on_a_display_that_is_gone_opens_on_the_screen(qapp, make_ctl):
    c = make_ctl(**{"general.window_geometry": FAR + ",600"})
    assert _reachable(c.window), c.window.frameGeometry()


def test_main_window_back_from_the_tray_after_its_display_went(qapp, make_ctl):
    c = make_ctl()
    w = c.window
    w.hide()
    w.move(5000, 3000)
    w.show_window()
    pump(qapp, 0.1)
    assert _reachable(w), w.frameGeometry()
