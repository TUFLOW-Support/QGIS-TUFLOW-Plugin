from __future__ import annotations

import numpy as np
from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QBrush, QPen

from .polygon import PolygonItemSample


class ColourBarSample(PolygonItemSample):
    """Legend sample that draws a vertical colour bar (with title and tick labels) for a curtain plot item.

    The size is fixed when created, so rebuild the sample if the font size changes.
    """

    BAR_WIDTH = 18
    GAP = 6
    TICK_COUNT = 5
    GRADIENT_STOPS = 20

    def __init__(self, item, title: str, point_size: float = 9., horizontal: bool = False,
                 bar_length: float | None = None):
        super().__init__(item)
        self._title = title
        self._horizontal = horizontal
        self._font = QFont()
        self._font.setPointSizeF(point_size)
        metrics = QFontMetrics(self._font)
        self._line_height = metrics.height()
        self._labels = self._tick_labels()
        label_width = max((metrics.horizontalAdvance(t) for _, t in self._labels), default=0)
        title_width = metrics.horizontalAdvance(title)
        lh = self._line_height
        if horizontal:
            self._bar_length = bar_length or max(lh * 8, (label_width + self.GAP) * self.TICK_COUNT)
            first_width = metrics.horizontalAdvance(self._labels[0][1]) if self._labels else 0
            last_width = metrics.horizontalAdvance(self._labels[-1][1]) if self._labels else 0
            self._bar_left = first_width / 2  # room for half of the first label
            self._bar_top = lh * 1.2
            width = max(title_width, self._bar_left + self._bar_length + last_width / 2) + 2
            height = self._bar_top + self.BAR_WIDTH + 3 + lh + 2
        else:
            self._bar_length = bar_length or lh * 8
            self._bar_left = 0
            self._bar_top = lh * 1.5  # room for the title and half a label above the bar
            width = max(title_width, self.BAR_WIDTH + self.GAP + label_width) + 4
            height = self._bar_top + self._bar_length + lh / 2
        self._size = (width, height)
        self.setMinimumSize(*self._size)
        self.setPreferredSize(*self._size)
        self.setMaximumSize(*self._size)

    def mouseClickEvent(self, event):
        """Unlike a normal legend sample, clicking the colour bar must not hide the plotted item."""
        event.accept()

    def _range(self) -> tuple[float, float]:
        minval, maxval = self.item.minval, self.item.maxval
        if minval is None or maxval is None or not np.isfinite([minval, maxval]).all():
            return 0., 1.
        return float(minval), float(maxval)

    def _tick_labels(self) -> list[tuple[float, str]]:
        minval, maxval = self._range()
        return [(pos, f'{minval + pos * (maxval - minval):.3g}') for pos in np.linspace(0., 1., self.TICK_COUNT)]

    def boundingRect(self):
        return QRectF(0, 0, *self._size)

    def _text_colour(self) -> QColor:
        legend = self.parentItem()
        colour = getattr(legend, 'opts', {}).get('labelTextColor', '#000000')
        return QColor(colour)

    def paint(self, p, *args):
        text_colour = self._text_colour()
        p.setFont(self._font)
        p.setPen(QPen(text_colour))
        alignment = Qt.AlignmentFlag.AlignHCenter if self._horizontal else Qt.AlignmentFlag.AlignLeft
        p.drawText(QRectF(0, 0, self._size[0], self._line_height), alignment, self._title)

        horizontal = self._horizontal
        left, top, length, thickness = self._bar_left, self._bar_top, self._bar_length, self.BAR_WIDTH
        if horizontal:
            gradient = QLinearGradient(left, 0, left + length, 0)
            bar = QRectF(left, top, length, thickness)
        else:
            gradient = QLinearGradient(0, top, 0, top + length)
            bar = QRectF(left, top, thickness, length)
        for pos in np.linspace(0., 1., self.GRADIENT_STOPS):
            gradient.setColorAt(pos if horizontal else 1. - pos, self.item.colour_gradient.color(float(pos)))
        p.setBrush(QBrush(gradient))
        p.drawRect(bar)

        for pos, text in self._labels:
            if horizontal:
                x = left + pos * length
                p.drawLine(int(x), int(top + thickness), int(x), int(top + thickness + 3))
                p.drawText(QRectF(x - length, top + thickness + 3, 2 * length, self._line_height),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
            else:
                y = top + (1. - pos) * length
                p.drawLine(int(thickness), int(y), int(thickness + 3), int(y))
                p.drawText(QRectF(thickness + self.GAP, y - self._line_height / 2, self._size[0], self._line_height),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
