"""Icons drawn with QPainter so the app ships without image files."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

RED = QColor("#d93025")
GREY = QColor("#8a8f98")
AMBER = QColor("#f2a900")
GREEN = QColor("#1e9e5a")
BLUE = QColor("#2f6fde")


def _pix(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    return pm, p


def transport_icon(kind: str, color: QColor, size: int = 32) -> QIcon:
    pm, p = _pix(size)
    p.setPen(Qt.NoPen)
    s = size
    if kind == "record":
        p.setBrush(RED)
        p.drawEllipse(QRectF(s * 0.28, s * 0.28, s * 0.44, s * 0.44))
    else:
        p.setBrush(color)
        if kind == "play":
            p.drawPolygon(QPolygonF([QPointF(s * 0.32, s * 0.24), QPointF(s * 0.76, s * 0.5),
                                     QPointF(s * 0.32, s * 0.76)]))
        elif kind == "pause":
            p.drawRect(QRectF(s * 0.3, s * 0.26, s * 0.14, s * 0.48))
            p.drawRect(QRectF(s * 0.56, s * 0.26, s * 0.14, s * 0.48))
        elif kind == "stop":
            p.drawRect(QRectF(s * 0.3, s * 0.3, s * 0.4, s * 0.4))
        elif kind == "rewind":
            for x0 in (0.5, 0.18):
                p.drawPolygon(QPolygonF([QPointF(s * (x0 + 0.32), s * 0.28), QPointF(s * x0, s * 0.5),
                                         QPointF(s * (x0 + 0.32), s * 0.72)]))
        elif kind == "ffwd":
            for x0 in (0.18, 0.5):
                p.drawPolygon(QPolygonF([QPointF(s * x0, s * 0.28), QPointF(s * (x0 + 0.32), s * 0.5),
                                         QPointF(s * x0, s * 0.72)]))
    p.end()
    return QIcon(pm)


NAVY = QColor("#1f3b73")
WHITE = QColor("#ffffff")
# 1.1.5: lines of text beside the microphone stand for the live transcript. Light blue, not amber: amber is the
# tray's colour for "paused" and "Vox waiting", and too close to the red recording dot for red-green colour
# weakness. 7.0:1 on the navy square.
CAPTION = QColor("#8fd8ff")


def _caption_lines(p: QPainter, s: int) -> None:
    """Three short lines of text to the right of the microphone (two at 16 px), clear of the tray's state dot."""
    n = 3 if s >= 24 else 2
    y0, gap = (0.27, 0.15) if n == 3 else (0.31, 0.22)
    small = s <= 32
    t = max(1, round(s * 0.07)) if small else s * 0.065
    pen = QPen(CAPTION, t)
    pen.setCapStyle(Qt.FlatCap if small else Qt.RoundCap)
    p.setPen(pen)
    for i, f in enumerate((1.0, 0.72, 0.9)[:n]):
        y = s * (y0 + i * gap)
        xa, xb = s * 0.60, s * (0.60 + 0.27 * f)
        if small:                       # whole pixels, so the lines stay sharp at tray and taskbar sizes
            y = int(y) + (0.5 if t % 2 else 0.0)
            xa, xb = round(xa), max(round(xa) + 1, round(xb))
        else:                           # a round cap sticks out by half the width: keep the ends inside
            xa, xb = xa + t / 2, xb - t / 2
        p.drawLine(QPointF(xa, y), QPointF(xb, y))


def app_icon(state_color: QColor | None = None, size: int = 64) -> QIcon:
    """Microphone with lines of text beside it, in a rounded square; a coloured dot shows the state (tray)."""
    icon = QIcon()
    for sz in (16, 20, 24, 32, 48, 64, 128, 256):
        pm, p = _pix(sz)
        s = sz
        p.setBrush(NAVY)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
        # The microphone, at 92 % size with its centre at x = 0.33 to make room for the text.
        k, cx = 0.92, 0.33

        def X(v: float) -> float:
            return s * (cx + (v - 0.5) * k)

        def Y(v: float) -> float:
            return s * (0.5 + (v - 0.5) * k)
        p.setBrush(WHITE)
        p.drawRoundedRect(QRectF(X(0.38), Y(0.16), s * 0.24 * k, s * 0.42 * k), s * 0.12 * k, s * 0.12 * k)
        pen = QPen(WHITE, max(1.0, s * 0.06 * k))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(X(0.28), Y(0.44))
        path.cubicTo(X(0.28), Y(0.72), X(0.72), Y(0.72), X(0.72), Y(0.44))
        p.drawPath(path)
        p.drawLine(QPointF(X(0.5), Y(0.66)), QPointF(X(0.5), Y(0.8)))
        _caption_lines(p, s)
        if state_color is not None:
            p.setPen(QPen(WHITE, max(1.0, s * 0.05)))
            p.setBrush(state_color)
            r = s * 0.34
            p.drawEllipse(QRectF(s - r - 1, s - r - 1, r, r))
        p.end()
        icon.addPixmap(pm)
    return icon


def tray_icon(state: str) -> QIcon:
    color = {"idle": GREY, "stopped": GREY, "armed": AMBER, "recording": RED, "rec_paused": AMBER,
             "playing": GREEN, "play_paused": GREEN, "seeking": GREEN}.get(state, GREY)
    return app_icon(color)


# Recorder state -> taskbar badge kind (None = no badge). Same colours as the tray icon.
BADGE_FOR_STATE = {"recording": "recording", "armed": "armed", "rec_paused": "paused"}


def badge_image(kind: str, size: int) -> QImage:
    """Taskbar badge: a red dot while recording, amber while Vox waits or recording is paused.

    The white ring keeps the dot visible on both light and dark taskbars.
    """
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    ring = max(1.5, size * 0.13)
    m = ring / 2 + 0.5
    p.setPen(QPen(QColor("#ffffff"), ring))
    p.setBrush(RED if kind == "recording" else AMBER)
    p.drawEllipse(QRectF(m, m, size - 2 * m, size - 2 * m))
    if kind == "paused":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        bw, bh = size * 0.11, size * 0.38
        for x in (size * 0.335, size * 0.555):
            p.drawRect(QRectF(x, (size - bh) / 2, bw, bh))
    p.end()
    return img
