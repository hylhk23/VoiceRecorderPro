"""Keep windows on a screen that is connected now.

Windows are put back where they were last time, from a position saved in the settings. That position can belong to a
screen that is no longer there: a laptop used with two external displays at the office and on its own at home. The
window then opens, or comes back, off every screen, and nothing can be seen to drag. Before a window is shown, and
whenever screens are added, removed or change size, it is checked and, if too little of it can be reached, moved onto
a connected screen.

``fit_rect`` is the rule itself, on plain rectangles, so it can be tested without screens.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QGuiApplication

MARGIN = 24          # from the screen's edge when a window is moved
GRIP = 40            # the top strip of a window (its title bar) that must be on a screen to drag it


def _area(r: QRect) -> int:
    return max(0, r.width()) * max(0, r.height())


def on_screens(rect: QRect, areas: list[QRect]) -> bool:
    """True when at least half the window is on the screens and enough of its top strip to take hold of it."""
    if rect.isEmpty() or not areas:
        return False
    shown = sum(_area(rect.intersected(a)) for a in areas)            # screens do not overlap
    grip = QRect(rect.x(), rect.y(), rect.width(), min(GRIP, rect.height()))
    grip_w = max((grip.intersected(a).width() for a in areas if grip.intersects(a)), default=0)
    return shown * 2 >= _area(rect) and grip_w >= min(120, rect.width() // 2)


def fit_rect(rect: QRect, areas: list[QRect], target: QRect, where: str = "centre") -> QRect | None:
    """Where to move a window of frame ``rect`` so it can be seen, or None when it can already.

    ``areas`` are the available areas of the connected screens (without the taskbar); ``target`` is the one to move
    to. ``where`` is "centre" (the middle of the target) or "top" (centred, near the top, like Windows' own live
    captions). A window larger than the target is made smaller to fit."""
    if on_screens(rect, areas):
        return None
    w = min(rect.width(), max(1, target.width() - 2 * MARGIN))
    h = min(rect.height(), max(1, target.height() - 2 * MARGIN))
    x = target.x() + (target.width() - w) // 2
    y = target.y() + (MARGIN if where == "top" else (target.height() - h) // 2)
    return QRect(x, y, w, h)


def available_areas() -> list[QRect]:
    return [s.availableGeometry() for s in QGuiApplication.screens()]


def keep_on_screen(win, near=None, where: str = "centre") -> bool:
    """Move the top-level window ``win`` onto a connected screen if too little of it can be reached. ``near`` is a
    window whose screen is preferred (the main window, for the caption bar); otherwise the primary screen.
    Returns True if it was moved."""
    areas = available_areas()
    if not areas:
        return False
    frame = win.frameGeometry() if win.isVisible() else win.geometry()
    screen = None
    if near is not None and near.isVisible() and on_screens(near.frameGeometry(), areas):
        screen = near.screen()
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    new = fit_rect(frame, areas, screen.availableGeometry(), where)
    if new is None:
        return False
    # The frame (title bar and border) is outside the window's own geometry: keep the same offset.
    inner = win.geometry()
    dx, dy = inner.x() - frame.x(), inner.y() - frame.y()
    dw, dh = frame.width() - inner.width(), frame.height() - inner.height()
    win.setGeometry(QRect(new.topLeft() + QPoint(dx, dy), QSize(max(1, new.width() - dw), max(1, new.height() - dh))))
    return True
