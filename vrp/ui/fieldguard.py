"""Click to change a field (1.1.4).

Reused from Neo Time Consulting's PDF Toolkit 0.1.10 (`pdftoolkit/gui/fieldguard.py`); only the colour lookup and
the module paths differ.

The mouse wheel no longer changes a drop-down list, number box or slider just because the pointer is over it while
the page scrolls. A field takes the wheel only after it has been clicked ("armed"); it then shows bold text and a
2-pixel outline in the theme's armed colour. Over any field that is not armed, the wheel scrolls the page (the
nearest scrolling area) instead. Clicking anywhere that is not a field, pressing Tab away, or hiding the field
disarms it again; clicking another field moves the highlight there.

One application-wide event filter does this for every window and dialog, so no field needs its own code. The
keyboard is not affected: arrow keys and typing still change a field that has the keyboard focus, because a key
press is always deliberate.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
                               QLineEdit, QPlainTextEdit, QScrollBar, QTextEdit, QWidget)

ARMED = "ntcArmed"                      # dynamic property, True while a field is armed (tests, style sheets)
_WATCH = {QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.Wheel, QEvent.FocusOut, QEvent.Resize,
          QEvent.Hide}
_KEY_AWAY = {Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason}


def _alive(w) -> bool:
    try:
        import shiboken6
        return w is not None and shiboken6.isValid(w)
    except ImportError:                 # pragma: no cover - always present with PySide6
        return w is not None


def _in_popup(obj) -> bool:
    """True inside an open drop-down list, menu or other popup: clicks and wheel there are always deliberate."""
    w = obj if isinstance(obj, QWidget) else None
    while w is not None:
        if w.isWindow():
            return bool(w.windowType() in (Qt.Popup, Qt.ToolTip))
        w = w.parentWidget()
    return False


def field_of(obj) -> QWidget | None:
    """The value field that obj is part of: a drop-down list, number box, slider or editable text box, else None.

    Parts of a field count as the field (the text part of a number box, the page of a text box). Scroll bars,
    read-only text (the Log) and disabled fields are not fields.
    """
    w = obj if isinstance(obj, QWidget) else None
    while w is not None:
        if isinstance(w, QScrollBar):
            return None
        if isinstance(w, (QComboBox, QAbstractSpinBox, QAbstractSlider)):
            return w if w.isEnabled() else None
        if isinstance(w, QLineEdit):
            parent = w.parentWidget()
            if isinstance(parent, (QComboBox, QAbstractSpinBox)):
                w = parent
                continue
            return w if w.isEnabled() and not w.isReadOnly() else None
        if isinstance(w, (QPlainTextEdit, QTextEdit)):
            return w if w.isEnabled() and not w.isReadOnly() else None
        if w.isWindow():
            return None
        w = w.parentWidget()
    return None


class _Outline(QWidget):
    """The armed outline: drawn on top of the field, inside its edge, and never in the way of the mouse."""

    def __init__(self, field: QWidget):
        super().__init__(field)
        self.setObjectName("ntcArmedOutline")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setGeometry(field.rect())
        self.raise_()
        self.show()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from vrp.ui.transcript_panel import colours, is_dark
        p.setPen(QPen(QColor(colours(is_dark(self.parentWidget() or self))["armed"]), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)
        p.end()


class FieldGuard(QObject):
    """The application-wide filter. Use install(app); armed() tells which field is armed (or None)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._armed: QWidget | None = None
        self._outline: _Outline | None = None
        self._font: QFont | None = None
        self._last_press = None

    # ------------------------------------------------------------------ state
    def armed(self) -> QWidget | None:
        return self._armed if _alive(self._armed) else None

    def arm(self, field: QWidget) -> None:
        if field is self.armed():
            return
        self.disarm(clear_focus=False)
        self._armed = field
        self._font = QFont(field.font()) if field.testAttribute(Qt.WA_SetFont) else None
        bold = QFont(field.font()) if self._font is not None else QFont()
        bold.setBold(True)
        field.setFont(bold)
        if isinstance(field, QComboBox):            # the open list keeps normal text
            normal = QFont()
            normal.setBold(False)
            field.view().setFont(normal)
        field.setProperty(ARMED, True)
        self._outline = _Outline(field)
        field.destroyed.connect(self._gone)

    def disarm(self, clear_focus: bool = False) -> None:
        field, self._armed = self._armed, None
        outline, self._outline = self._outline, None
        if not _alive(field):
            return
        try:
            field.destroyed.disconnect(self._gone)
        except (RuntimeError, TypeError):
            pass
        field.setFont(self._font if self._font is not None else QFont())
        if isinstance(field, QComboBox):
            field.view().setFont(QFont())
        field.setProperty(ARMED, False)
        if _alive(outline):
            outline.hide()
            outline.setParent(None)                     # gone from the field at once, deleted later
            outline.deleteLater()
        if clear_focus:
            fw = QApplication.focusWidget()
            if fw is not None and (fw is field or field.isAncestorOf(fw)):
                field.clearFocus()

    def _gone(self, *_args) -> None:
        self._armed = None
        self._outline = None

    # ------------------------------------------------------------------ events
    def eventFilter(self, obj, ev) -> bool:                       # noqa: C901 - one switch on the event type
        t = ev.type()
        if t not in _WATCH or not isinstance(obj, QWidget):
            return False
        armed = self.armed()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            # one press reaches the widget under the mouse and then its parents: act on the first only
            key = (ev.timestamp(), ev.globalPosition().x(), ev.globalPosition().y(),
                   getattr(ev.button(), "value", ev.button()), getattr(t, "value", t))
            if key == self._last_press:
                return False
            self._last_press = key
            if _in_popup(obj):
                return False
            field = field_of(obj)
            if field is not None:
                self.arm(field)
            else:
                self.disarm(clear_focus=True)
            return False
        if t == QEvent.Wheel:
            if _in_popup(obj):
                return False
            field = field_of(obj)
            if field is None or field is armed:
                return False
            self._scroll_page(field, ev)
            return True
        if armed is None:
            return False
        if t == QEvent.Resize and obj is armed and _alive(self._outline):
            self._outline.setGeometry(armed.rect())
        elif t == QEvent.Hide and obj is armed:
            self.disarm()
        elif t == QEvent.FocusOut and field_of(obj) is armed and ev.reason() in _KEY_AWAY:
            self.disarm()
        return False

    @staticmethod
    def _scroll_page(field: QWidget, ev) -> None:
        """Give the wheel to the nearest scrolling area around the field; with none, the wheel does nothing."""
        w = field.parentWidget()
        while w is not None and not w.isWindow() and not isinstance(w, QAbstractScrollArea):
            w = w.parentWidget()
        if not isinstance(w, QAbstractScrollArea):
            return
        vp = w.viewport()
        gp = ev.globalPosition()
        fwd = QWheelEvent(QPointF(vp.mapFromGlobal(gp.toPoint())), gp, ev.pixelDelta(), ev.angleDelta(), ev.buttons(),
                          ev.modifiers(), ev.phase(), ev.inverted(), ev.source())
        QApplication.sendEvent(vp, fwd)


_guard: FieldGuard | None = None


def install(app: QApplication | None = None) -> FieldGuard:
    """Install the guard once per application (safe to call again)."""
    global _guard
    app = app or QApplication.instance()
    if _guard is None or not _alive(_guard):
        _guard = FieldGuard(app)
        app.installEventFilter(_guard)
    return _guard


def guard() -> FieldGuard | None:
    return _guard if _alive(_guard) else None
