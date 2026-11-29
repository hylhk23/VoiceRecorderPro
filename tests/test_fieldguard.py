"""Click to change a field (1.1.4): the mouse wheel changes a field only after it has been clicked.

Regression for the owner's rule, first reported in another app: scrolling a settings page with the wheel changed
whatever drop-down list or number box happened to pass under the pointer. Reused from PDF Toolkit 0.1.10's tests;
each test checks what the window does (values, scroll position, the drawn outline), not only the guard's state.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer                     # noqa: E402
from PySide6.QtGui import QColor, QWheelEvent                                         # noqa: E402
from PySide6.QtTest import QTest                                                     # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QLabel, QLineEdit, QPlainTextEdit, QScrollArea,  # noqa: E402
                               QSlider, QSpinBox, QVBoxLayout, QWidget)

from conftest import pump                                                             # noqa: E402
from vrp.ui import fieldguard                                                         # noqa: E402
from vrp.ui.transcript_panel import colours, is_dark                                  # noqa: E402


@pytest.fixture
def app(qapp):
    fieldguard.install(qapp)
    yield qapp


def spin_loop(ms=30):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wheel(widget, dy=-120):
    """One wheel notch down (dy < 0) over the middle of widget, delivered as Qt delivers it (through the filters)."""
    c = widget.rect().center()
    ev = QWheelEvent(QPointF(c), QPointF(widget.mapToGlobal(c)), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                     Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, ev)
    spin_loop(10)


class Page:
    """A scrolling page with one field of each kind, like an options screen."""

    def __init__(self):
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        self.label = QLabel("A label, not a field")
        self.spin = QSpinBox()
        self.spin.setRange(0, 100)
        self.spin.setValue(50)
        self.combo = QComboBox()
        self.combo.addItems(["one", "two", "three", "four", "five"])
        self.combo.setCurrentIndex(2)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(50)
        self.text = QPlainTextEdit("\n".join(f"line {i}" for i in range(200)))
        self.line = QLineEdit("one line")
        self.log = QPlainTextEdit("\n".join(f"log {i}" for i in range(200)))
        self.log.setReadOnly(True)
        self.off = QSpinBox()
        self.off.setValue(5)
        self.off.setEnabled(False)
        for w in (self.label, self.spin, self.combo, self.slider, self.text, self.line, self.log, self.off):
            lay.addWidget(w)
        lay.addSpacing(3000)
        self.area.setWidget(inner)
        self.area.resize(360, 420)
        self.area.show()
        spin_loop()

    @property
    def page_y(self) -> int:
        return self.area.verticalScrollBar().value()

    def top(self):
        self.area.verticalScrollBar().setValue(0)
        spin_loop(10)

    def values(self):
        return (self.spin.value(), self.combo.currentIndex(), self.slider.value(),
                self.text.verticalScrollBar().value())

    def close(self):
        self.area.close()
        self.area.deleteLater()
        spin_loop()


@pytest.fixture
def page(app):
    g = fieldguard.guard()
    g.disarm()
    p = Page()
    yield p
    g.disarm()
    p.close()


def is_bold(w) -> bool:
    return w.font().bold()


def test_wheel_over_fields_not_clicked_scrolls_the_page_and_changes_nothing(page):
    before = page.values()
    for field in (page.spin, page.combo, page.slider, page.text, page.spin.lineEdit(), page.text.viewport()):
        page.top()
        wheel(field)
        assert page.values() == before, field
        assert page.page_y > 0, f"page did not scroll over {field}"


def test_click_arms_the_field_and_then_the_wheel_changes_it(page):
    g = fieldguard.guard()
    page.top()
    QTest.mouseClick(page.spin, Qt.LeftButton)
    assert g.armed() is page.spin and page.spin.property(fieldguard.ARMED) is True
    assert is_bold(page.spin) and page.spin.findChild(QWidget, "ntcArmedOutline") is not None
    wheel(page.spin)
    assert page.spin.value() == 49 and page.page_y == 0
    wheel(page.combo)                                     # another field, not clicked: still scrolls the page
    assert page.combo.currentIndex() == 2 and page.page_y > 0


def test_click_in_the_text_part_of_a_number_box_arms_the_number_box(page):
    QTest.mouseClick(page.spin.lineEdit(), Qt.LeftButton)
    assert fieldguard.guard().armed() is page.spin


@pytest.mark.parametrize("name", ["combo", "slider", "text"])
def test_each_kind_of_field_takes_the_wheel_only_after_a_click(page, name):
    field = getattr(page, name)
    QTest.mouseClick(field.viewport() if name == "text" else field, Qt.LeftButton)
    if name == "combo":
        field.hidePopup()
        spin_loop()
    assert fieldguard.guard().armed() is field
    before = page.values()
    page.top()
    wheel(field.viewport() if name == "text" else field)
    assert page.values() != before and page.page_y == 0


def test_click_elsewhere_removes_the_highlight_and_the_focus(page):
    g = fieldguard.guard()
    QTest.mouseClick(page.spin, Qt.LeftButton)
    assert page.spin.hasFocus() or page.spin.lineEdit().hasFocus()
    QTest.mouseClick(page.label, Qt.LeftButton)
    spin_loop()
    assert g.armed() is None and page.spin.property(fieldguard.ARMED) is False
    assert not is_bold(page.spin) and page.spin.findChild(QWidget, "ntcArmedOutline") is None
    assert not page.spin.hasFocus() and not page.spin.lineEdit().hasFocus()
    page.top()
    wheel(page.spin)
    assert page.spin.value() == 50 and page.page_y > 0


def test_clicking_another_field_moves_the_highlight(page):
    g = fieldguard.guard()
    QTest.mouseClick(page.spin, Qt.LeftButton)
    QTest.mouseClick(page.slider, Qt.LeftButton)
    assert g.armed() is page.slider and is_bold(page.slider) and not is_bold(page.spin)
    assert page.spin.findChild(QWidget, "ntcArmedOutline") is None


def test_a_one_line_text_box_is_highlighted_and_scrolls_the_page_when_not_clicked(page):
    QTest.mouseClick(page.line, Qt.LeftButton)
    assert fieldguard.guard().armed() is page.line and is_bold(page.line)
    QTest.mouseClick(page.label, Qt.LeftButton)
    page.top()
    wheel(page.line)
    assert page.page_y > 0 and page.line.text() == "one line"


def test_read_only_text_and_disabled_fields_are_not_fields(page):
    assert fieldguard.field_of(page.log.viewport()) is None and fieldguard.field_of(page.off) is None
    QTest.mouseClick(page.log.viewport(), Qt.LeftButton)
    assert fieldguard.guard().armed() is None
    page.top()
    wheel(page.log.viewport())                            # the Log scrolls itself, as before
    assert page.log.verticalScrollBar().value() > 0 and page.page_y == 0


def test_tab_away_disarms_but_the_keyboard_still_works(page):
    g = fieldguard.guard()
    QTest.mouseClick(page.spin, Qt.LeftButton)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    spin_loop()
    assert g.armed() is None
    page.spin.setFocus()                                  # a key press is deliberate: arrows change a focused field
    QTest.keyClick(page.spin, Qt.Key_Up)
    assert page.spin.value() == 51 and g.armed() is None


def test_hiding_or_deleting_the_armed_field_disarms_it(page):
    g = fieldguard.guard()
    QTest.mouseClick(page.spin, Qt.LeftButton)
    page.spin.hide()
    assert g.armed() is None
    page.spin.show()
    QTest.mouseClick(page.combo, Qt.LeftButton)
    page.combo.hidePopup()
    page.combo.deleteLater()
    spin_loop()
    assert g.armed() is None


def test_clicks_inside_the_open_list_keep_the_drop_down_armed(page):
    g = fieldguard.guard()
    QTest.mouseClick(page.combo, Qt.LeftButton)
    spin_loop()
    view = page.combo.view()
    assert fieldguard._in_popup(view.viewport()) or not view.isVisible()
    if view.isVisible():
        QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        assert g.armed() is page.combo
        assert not view.font().bold()                     # the list itself keeps normal text
    page.combo.hidePopup()


def test_the_outline_is_drawn_in_the_armed_colour_inside_the_field(page):
    QTest.mouseClick(page.spin, Qt.LeftButton)
    spin_loop(60)
    img = page.spin.grab().toImage()
    want = QColor(colours(is_dark(page.spin))["armed"])
    edge = [img.pixelColor(img.width() // 2, y) for y in (0, 1, 2)]
    assert any(abs(c.red() - want.red()) + abs(c.green() - want.green()) + abs(c.blue() - want.blue()) < 60
               for c in edge), [c.name() for c in edge]


# ------------------------------------------------------------------ the real window
@pytest.fixture
def ctl(app, tmp_path):
    import vrp.app as A
    from vrp.settings import Settings
    s = Settings()
    s.update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True, "vox.enabled": True})
    c = A.AppController(app, A._gui_args(["--fake-audio"]))
    c.window.show()
    pump(app, 0.2)
    yield c
    fieldguard.guard().disarm()
    c.quit()


def test_main_window_vox_slider_ignores_the_wheel_until_clicked(ctl):
    """The Vox threshold slider has no page around it: the wheel does nothing until it is clicked."""
    w = ctl.window
    before = w.vox_slider.value()
    wheel(w.vox_slider)
    assert w.vox_slider.value() == before
    QTest.mouseClick(w.vox_slider, Qt.LeftButton, Qt.NoModifier, QPoint(w.vox_slider.width() // 2, 2))
    assert fieldguard.guard().armed() is w.vox_slider
    clicked = w.vox_slider.value()
    wheel(w.vox_slider, 120)
    assert w.vox_slider.value() != clicked


def test_options_ignore_the_wheel_until_clicked(ctl):
    """The real Options dialog: a drop-down list on a page that scrolls."""
    from vrp.ui.options_dialog import OptionsDialog
    d = OptionsDialog(ctl.settings, ctl.engine, ctl.hotkeys, ctl.ext, ctl.backend, parent=ctl.window)
    d.resize(560, 300)
    d.show()
    d.tabs.setCurrentIndex(next(i for i in range(d.tabs.count()) if d.tabs.tabText(i) == "Recording"))
    spin_loop(100)
    try:
        area = d.tabs.currentWidget()                      # the Recording page scrolls at this size
        assert isinstance(area, QScrollArea) and area.verticalScrollBar().maximum() > 0
        spin = next(s for s in area.widget().findChildren(QSpinBox) if s.isVisible() and s.isEnabled()
                    and s.value() > s.minimum())
        area.verticalScrollBar().setValue(0)
        value = spin.value()
        wheel(spin)
        assert spin.value() == value and area.verticalScrollBar().value() > 0
        area.verticalScrollBar().setValue(0)
        combo = next(c for c in area.widget().findChildren(QComboBox) if c.isVisible() and c.count() > 1)
        before = combo.currentIndex()
        wheel(combo)
        assert combo.currentIndex() == before and area.verticalScrollBar().value() > 0
        QTest.mouseClick(combo, Qt.LeftButton)
        combo.hidePopup()
        spin_loop()
        assert fieldguard.guard().armed() is combo and combo.font().bold()
        wheel(combo, -120 if before == 0 else 120)
        assert combo.currentIndex() != before
    finally:
        fieldguard.guard().disarm()
        d.reject()
        d.deleteLater()
        spin_loop()


def test_armed_colour_contrast_and_colour_vision():
    """3:1 against every background in both themes; at least 40 CIEDE2000 from the clip red (the app's error
    colour) under deutan and protan simulation; and never the only cue (bold text and a 2-pixel outline)."""
    import inspect

    from colour_check import contrast, cvd_distance
    from vrp.ui.widgets import meter_colours
    backgrounds = {False: ["#ffffff", "#f3f3f3", "#f0f0f0", "#e5e5e5"], True: ["#1e1e1e", "#202020", "#2d2d2d",
                                                                               "#3a3a3a"]}
    for dark, bgs in backgrounds.items():
        armed = colours(dark)["armed"]
        for bg in bgs:
            assert contrast(armed, bg) >= 3.0, (dark, armed, bg)
        error = meter_colours(dark)["clip"]
        for kind in ("deutan", "protan"):
            assert cvd_distance(armed, error, kind) >= 40, (dark, kind)
    src = inspect.getsource(fieldguard)
    assert "setBold(True)" in src and "QPen(QColor(" in src and "), 2))" in src
