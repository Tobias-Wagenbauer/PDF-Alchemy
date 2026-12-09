"""Small line icons painted in code (close, pop-out, more, fit, merge, add page,
grip, print, compress).

Painting them keeps the icon set tiny and theme-aware without shipping
image files; they follow the outline style described in docs/DESIGN.md.
Each icon uses ``text.secondary`` normally (unless noted) and
``text.primary`` when hovered (Qt's ``Active`` icon mode).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from pdfalchemy.ui.theme import Colors

#: Logical edge length (px) the icons are designed for.
ICON_SIZE = 16
_SCALES = (1.0, 2.0)

_Painter = Callable[[QPainter, QColor], None]


def _paint_close(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    painter.drawLine(QPointF(4.5, 4.5), QPointF(11.5, 11.5))
    painter.drawLine(QPointF(11.5, 4.5), QPointF(4.5, 11.5))


def _paint_popout(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    # Window outline, open at the top-right corner where the arrow leaves it.
    painter.drawPolyline(
        [
            QPointF(7.0, 3.5),
            QPointF(3.5, 3.5),
            QPointF(3.5, 12.5),
            QPointF(12.5, 12.5),
            QPointF(12.5, 9.0),
        ]
    )
    painter.drawLine(QPointF(7.5, 8.5), QPointF(12.5, 3.5))
    painter.drawPolyline([QPointF(9.0, 3.5), QPointF(12.5, 3.5), QPointF(12.5, 7.0)])


def _paint_more(painter: QPainter, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for x in (3.5, 8.0, 12.5):
        painter.drawEllipse(QRectF(x - 1.25, 6.75, 2.5, 2.5))


def _paint_fit_width(painter: QPainter, color: QColor) -> None:
    pen = _pen(color)
    pen.setWidthF(1.25)
    painter.setPen(pen)
    # Two edges with a double-headed arrow stretched between them.
    painter.drawLine(QPointF(1.5, 3.0), QPointF(1.5, 13.0))
    painter.drawLine(QPointF(14.5, 3.0), QPointF(14.5, 13.0))
    painter.drawLine(QPointF(4.0, 8.0), QPointF(12.0, 8.0))
    painter.drawPolyline([QPointF(6.0, 6.0), QPointF(4.0, 8.0), QPointF(6.0, 10.0)])
    painter.drawPolyline([QPointF(10.0, 6.0), QPointF(12.0, 8.0), QPointF(10.0, 10.0)])


def _paint_fit_height(painter: QPainter, color: QColor) -> None:
    painter.translate(8.0, 8.0)
    painter.rotate(90.0)
    painter.translate(-8.0, -8.0)
    _paint_fit_width(painter, color)


def _page_outline(x: float, y: float, width: float, height: float) -> list[QPointF]:
    """A page with a folded top-right corner."""
    fold = min(width, height) * 0.35
    return [
        QPointF(x + width - fold, y),
        QPointF(x, y),
        QPointF(x, y + height),
        QPointF(x + width, y + height),
        QPointF(x + width, y + fold),
        QPointF(x + width - fold, y),
        QPointF(x + width - fold, y + fold),
        QPointF(x + width, y + fold),
    ]


def _paint_add_page(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    painter.drawPolyline(_page_outline(3.0, 1.5, 9.0, 12.0))
    painter.drawLine(QPointF(7.5, 6.0), QPointF(7.5, 11.0))
    painter.drawLine(QPointF(5.0, 8.5), QPointF(10.0, 8.5))


def _paint_merge(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    # Two lines joining into one arrow.
    painter.drawPolyline([QPointF(3.0, 2.5), QPointF(3.0, 5.0), QPointF(8.0, 9.0)])
    painter.drawPolyline([QPointF(13.0, 2.5), QPointF(13.0, 5.0), QPointF(8.0, 9.0)])
    painter.drawLine(QPointF(8.0, 9.0), QPointF(8.0, 13.5))
    painter.drawPolyline([QPointF(5.5, 11.0), QPointF(8.0, 13.5), QPointF(10.5, 11.0)])


def _paint_pages_append(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    painter.drawRect(QRectF(4.5, 1.5, 7.0, 5.5))
    painter.drawRect(QRectF(4.5, 9.0, 7.0, 5.5))
    painter.drawLine(QPointF(6.5, 4.25), QPointF(9.5, 4.25))
    painter.drawLine(QPointF(8.0, 10.25), QPointF(8.0, 13.25))
    painter.drawLine(QPointF(6.5, 11.75), QPointF(9.5, 11.75))


def _paint_pages_interleave(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    for row, x in enumerate((2.5, 6.5, 2.5)):
        painter.drawRect(QRectF(x, 1.5 + row * 4.75, 7.0, 3.5))


def _paint_print(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    # Paper going in at the top, the printer body, and the printed sheet.
    painter.drawPolyline(
        [QPointF(4.5, 5.5), QPointF(4.5, 1.5), QPointF(11.5, 1.5), QPointF(11.5, 5.5)]
    )
    painter.drawPolyline(
        [
            QPointF(4.5, 11.5),
            QPointF(1.5, 11.5),
            QPointF(1.5, 5.5),
            QPointF(14.5, 5.5),
            QPointF(14.5, 11.5),
            QPointF(11.5, 11.5),
        ]
    )
    painter.drawRect(QRectF(4.5, 9.0, 7.0, 5.5))


def _paint_grip(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    for y in (5.0, 8.0, 11.0):
        painter.drawLine(QPointF(3.5, y), QPointF(12.5, y))


def _paint_compress(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color))
    # Two arrows pressing down on / up against a line.
    painter.drawLine(QPointF(2.5, 8.0), QPointF(13.5, 8.0))
    painter.drawLine(QPointF(8.0, 1.5), QPointF(8.0, 5.5))
    painter.drawPolyline([QPointF(5.75, 3.5), QPointF(8.0, 5.5), QPointF(10.25, 3.5)])
    painter.drawLine(QPointF(8.0, 14.5), QPointF(8.0, 10.5))
    painter.drawPolyline(
        [QPointF(5.75, 12.5), QPointF(8.0, 10.5), QPointF(10.25, 12.5)]
    )


def _pen(color: QColor) -> QPen:
    pen = QPen(color, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _make_icon(paint: _Painter, normal_color: str = Colors.TEXT_SECONDARY) -> QIcon:
    icon = QIcon()
    for mode, color in (
        (QIcon.Mode.Normal, normal_color),
        (QIcon.Mode.Active, Colors.TEXT_PRIMARY),
        (QIcon.Mode.Disabled, Colors.TEXT_DISABLED),
    ):
        for scale in _SCALES:
            pixmap = QPixmap(round(ICON_SIZE * scale), round(ICON_SIZE * scale))
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint(painter, QColor(color))
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon


def close_icon() -> QIcon:
    """An "X" icon."""
    return _make_icon(_paint_close)


def popout_icon() -> QIcon:
    """A window with an arrow pointing out of it ("open in new window")."""
    return _make_icon(_paint_popout)


def more_icon() -> QIcon:
    """A horizontal "..." icon."""
    return _make_icon(_paint_more)


def add_page_icon() -> QIcon:
    """A page with a "+" ("add empty page")."""
    return _make_icon(_paint_add_page)


def merge_icon() -> QIcon:
    """Two lines joining into one arrow ("merge documents")."""
    return _make_icon(_paint_merge)


def append_icon() -> QIcon:
    """Two stacked pages with a "+" ("append documents")."""
    return _make_icon(_paint_pages_append)


def interleave_icon() -> QIcon:
    """Pages alternating left and right ("interleave documents")."""
    return _make_icon(_paint_pages_interleave)


def grip_icon() -> QIcon:
    """Three horizontal lines ("drag to move")."""
    return _make_icon(_paint_grip)


def print_icon() -> QIcon:
    """A printer with a sheet coming out ("print")."""
    return _make_icon(_paint_print)


def compress_icon() -> QIcon:
    """Two arrows pressing against a line ("compress")."""
    return _make_icon(_paint_compress)


def fit_width_icon() -> QIcon:
    """Arrows stretched between two vertical edges ("fit page to width").

    Drawn in ``text.primary`` to match the zoom control's text buttons.
    """
    return _make_icon(_paint_fit_width, Colors.TEXT_PRIMARY)


def fit_height_icon() -> QIcon:
    """Arrows stretched between two horizontal edges ("fit page to height")."""
    return _make_icon(_paint_fit_height, Colors.TEXT_PRIMARY)
