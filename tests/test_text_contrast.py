"""Every label as drawn has at least 4.5:1 contrast on its background, in the light and the dark theme (1.1.5).

Regression for the grey hint text (palette(mid), 1.73:1), the red hot-key and disk-space warnings (#d93025, 4.15:1
on a light window, 2.97:1 on a dark one), the amber low-disk warning (#e69500, 2.2:1) and the About box fine print
(placeholder-text colour, 3.89:1). Earlier tests measured only the colours the code names (the transcript palette),
not what each label actually draws.
"""
import time
from collections import Counter

import pytest

from colour_check import contrast
from conftest import pump


@pytest.fixture
def ctl(qapp, tmp_path):
    import vrp.app as A
    from vrp.settings import Settings
    s = Settings()
    s.update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True, "vox.enabled": False})
    c = A.AppController(qapp, A._gui_args(["--fake-audio"]))
    c.window.show()
    yield c
    c.quit()


def _dark_palette():
    from PySide6.QtGui import QColor, QPalette
    p = QPalette()
    for role, c in ((QPalette.Window, "#202020"), (QPalette.WindowText, "#ffffff"), (QPalette.Base, "#1c1c1c"),
                    (QPalette.Text, "#ffffff"), (QPalette.Button, "#2d2d2d"), (QPalette.ButtonText, "#ffffff"),
                    (QPalette.Mid, "#5a5a5a"), (QPalette.PlaceholderText, "#9a9a9a")):
        p.setColor(role, QColor(c))
    return p


@pytest.fixture(params=["light", "dark"])
def theme(request, qapp):
    old = qapp.palette()
    qapp.setPalette(_dark_palette() if request.param == "dark" else qapp.style().standardPalette())
    pump(qapp, 0.05)                         # let open windows take the new palette, as they do in the app
    yield request.param
    qapp.setPalette(old)
    pump(qapp, 0.05)


def _drawn(widget):
    """(contrast of the pixel furthest from the background, background), as drawn."""
    img = widget.grab().toImage()
    px = [img.pixelColor(x, y).name() for y in range(img.height()) for x in range(img.width())]
    bg = Counter(px).most_common(1)[0][0]
    return max(contrast(p, bg) for p in set(px)), bg


def _labels(root):
    from PySide6.QtWidgets import QLabel
    return [lab for lab in root.findChildren(QLabel) if lab.isVisible() and lab.isEnabled() and
            lab.text().strip() and lab.pixmap().isNull()]


def test_options_format_and_about_labels(qapp, ctl, theme):
    from PySide6.QtWidgets import QTabWidget

    from vrp.core.model import FormatSpec
    from vrp.ui import icons
    from vrp.ui.dialogs import AboutDialog, FormatDialog
    from vrp.ui.options_dialog import OptionsDialog
    bad, n = [], 0
    d = OptionsDialog(ctl.settings, ctl.engine, ctl.hotkeys, ctl.ext, ctl.backend, None, ctl.window)
    d.resize(900, 900)
    d.show()
    tabs = d.findChild(QTabWidget)
    for i in range(tabs.count()):
        tabs.setCurrentIndex(i)
        pump(qapp, 0.02)
        for lab in _labels(tabs.widget(i)):
            n += 1
            c, bg = _drawn(lab)
            if c < 4.5:
                bad.append(f"Options/{tabs.tabText(i)}: {lab.text()[:40]!r} {c:.2f}:1 on {bg}")
    d.done(0)
    for w in (AboutDialog("libs", icons.app_icon(), ctl.window), FormatDialog(FormatSpec(), "Format", ctl.window)):
        w.show()
        pump(qapp, 0.02)
        for lab in _labels(w):
            n += 1
            c, bg = _drawn(lab)
            if c < 4.5:
                bad.append(f"{type(w).__name__}: {lab.text()[:40]!r} {c:.2f}:1 on {bg}")
        w.done(0)
    assert n >= 40, n
    assert not bad, bad


def test_hot_key_error_text(qapp, ctl, theme):
    from vrp.ui.options_dialog import OptionsDialog
    d = OptionsDialog(ctl.settings, ctl.engine, ctl.hotkeys, ctl.ext, ctl.backend, "Hot-keys", ctl.window)
    d.show()
    pump(qapp, 0.05)
    action, (_ed, _sc, st) = next(iter(d.hk_rows.items()))
    ctl.hotkeys.status[action] = "taken by another program"
    d._hk_set(ctl.settings.get("hotkeys") or {})
    pump(qapp, 0.02)
    assert st.text().startswith("⚠")                  # not colour alone: a warning sign and the reason
    c, bg = _drawn(st)
    d.done(0)
    ctl.hotkeys.status.pop(action, None)
    assert c >= 4.5, (c, bg)


@pytest.mark.parametrize("status", ["warn", "stop"])
def test_disk_space_warning_text(qapp, ctl, theme, status):
    w, e = ctl.window, ctl.engine
    w.refresh_all()
    e.disk_status, e.disk_free, e.disk_label = status, 300 * 1024 * 1024, "C:"
    w._flash_until = 0
    w._update_disk_line(time.monotonic())     # no event loop until measured: the engine re-reads the disk
    assert "MB free" in w.disk.text()                      # the words carry the warning, not only the colour
    c, bg = _drawn(w.disk)
    e.disk_status = "ok"
    assert c >= 4.5, (c, bg)
