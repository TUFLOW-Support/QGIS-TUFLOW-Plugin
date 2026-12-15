from __future__ import annotations

import contextlib
import time

from qgis.PyQt.QtCore import Qt, QRect, QRectF
from qgis.PyQt.QtGui import QPainter, QColor, QFont
from qgis.PyQt.QtWidgets import QWidget, QApplication

from ...tvinstance import get_viewer_instance

ICON_SIZE = 12
PADDING = 6
SPACING = 4
MARGIN = 6
BAR_HEIGHT = 3
BAR_SPACING = 3
BAR_CHUNK = 0.3  # fraction of the bar width


class ActiveToolLabel(QWidget):
    """Subtle label drawn in the top left corner of the plot, naming the toolbar tools that are currently active
    (e.g. paint brush icon + 'Draw Tool / Flux Tool'). Hidden when no tool is active."""

    def __init__(self, plot_graph: QWidget, toolbar):
        super().__init__(plot_graph)
        self.toolbar = toolbar
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.text = ''
        self._busy = 0
        self._phase = 0.
        self._last_pump = 0.
        self._fraction = None  # None = indeterminate
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(7.)
        self.setFont(font)
        self.plot_graph = plot_graph
        self.plot_graph.getPlotItem().getViewBox().sigResized.connect(self.reposition)
        for action, _ in self.tools():
            action.changed.connect(self.refresh)
        self.refresh()

    @contextlib.contextmanager
    def busy(self):
        """Shows an indeterminate progress bar under the label while a tool is performing a task. The bar is only
        shown if a tool is active. Call `pump()` during the work to animate it."""
        self._busy += 1
        self.refresh()
        self.repaint()
        try:
            yield
        finally:
            self._busy -= 1
            self._fraction = None
            self.refresh()
            self.repaint()

    def set_progress(self, done: int, total: int):
        """Switches the bar to determinate and shows `done / total`. Matches the pytuflow `callback(done, total)`
        signature. The bar is painted synchronously (throttled) because the GUI thread is blocked by the extraction."""
        if not self._bar_visible():
            return
        fraction = min(max(done / total, 0.), 1.) if total > 0 else None
        now = time.monotonic()
        finished = fraction is None or fraction >= 1. or fraction == 0.
        if not finished and now - self._last_pump < 0.04:
            return
        self._last_pump = now
        self._fraction = fraction
        self.repaint()

    def clear_progress(self):
        """Returns the bar to indeterminate."""
        self._fraction = None

    def pump(self):
        """Advances the progress bar and paints it synchronously. Call between steps of blocking work. This does not
        run the event loop, so there is no re-entrancy and no user input is processed."""
        if not self._bar_visible():
            return
        now = time.monotonic()
        if now - self._last_pump < 0.04:
            return
        self._last_pump = now
        if self._fraction is not None:
            return
        self._phase = (self._phase + 0.06) % (1. + BAR_CHUNK)
        self.repaint()

    def _bar_visible(self) -> bool:
        return bool(self._busy and self.text)

    def reposition(self, *args):
        """Places the label just inside the top left of the plot area, to the right of the left axis."""
        view_box = self.plot_graph.getPlotItem().getViewBox()
        top_left = self.plot_graph.mapFromScene(view_box.sceneBoundingRect().topLeft())
        top_left = self.plot_graph.viewport().mapTo(self.plot_graph, top_left)
        self.move(top_left.x() + MARGIN, top_left.y() + MARGIN)

    def tools(self) -> list:
        return [
            (self.toolbar.selection_action, 'Selection Tool'),
            (self.toolbar.draw_action, 'Draw Tool'),
            (self.toolbar.flux_btn_action, 'Flux Tool'),
        ]

    def active_tool_names(self) -> list[str]:
        return [name for action, name in self.tools() if action.isChecked() and action.isVisible()]

    def refresh(self, *args):
        self.text = ' / '.join(self.active_tool_names())
        if not self.text:
            self.hide()
            return
        bar_height = BAR_HEIGHT + BAR_SPACING if self._bar_visible() else 0
        self.setFixedSize(
            PADDING * 2 + ICON_SIZE + SPACING + self.fontMetrics().horizontalAdvance(self.text),
            PADDING * 2 + max(ICON_SIZE, self.fontMetrics().height()) + bar_height,
        )

        self.reposition()
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        if not self.text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = QApplication.instance().palette()
        viewer = get_viewer_instance()
        if viewer and viewer.theme.palette:
            palette = viewer.theme.palette
        background = palette.base().color()
        background.setAlpha(150)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(self.rect(), 4, 4)

        if viewer and viewer.theme.theme_name == 'Blend of Gray':  # don't use theme paintbrush.svg for this
            icon = viewer.icon('paintbrush', override_theme='light') if viewer else None
        else:
            icon = viewer.icon('paintbrush') if viewer else None
        painter.setOpacity(0.7)
        if icon is not None and not icon.isNull():
            painter.drawPixmap(
                QRect(PADDING, (self._content_height() - ICON_SIZE) // 2, ICON_SIZE, ICON_SIZE),
                icon.pixmap(ICON_SIZE * 2, ICON_SIZE * 2),
            )
        colour = QColor(palette.text().color())
        painter.setPen(colour)
        text_rect = QRect(PADDING + ICON_SIZE + SPACING, 0, self.width(), self._content_height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text)
        if self._bar_visible():
            self._paint_bar(painter, palette)
        painter.end()

    def _content_height(self) -> int:
        return self.height() - (BAR_HEIGHT + BAR_SPACING if self._bar_visible() else 0)

    def _paint_bar(self, painter: QPainter, palette):
        width = self.width() - PADDING * 2
        y = self.height() - PADDING // 2 - BAR_HEIGHT - 1
        track = QColor(palette.text().color())
        track.setAlpha(40)
        painter.setOpacity(1.)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(PADDING, y, width, BAR_HEIGHT), BAR_HEIGHT / 2, BAR_HEIGHT / 2)
        if self._fraction is not None:
            painter.setBrush(palette.highlight().color())
            painter.drawRoundedRect(QRectF(PADDING, y, width * self._fraction, BAR_HEIGHT),
                                    BAR_HEIGHT / 2, BAR_HEIGHT / 2)
            return
        chunk = width * BAR_CHUNK
        start = (self._phase - BAR_CHUNK) * width
        left, right = max(0., start), min(float(width), start + chunk)
        if right > left:
            painter.setBrush(palette.highlight().color())
            painter.drawRoundedRect(QRectF(PADDING + left, y, right - left, BAR_HEIGHT),
                                    BAR_HEIGHT / 2, BAR_HEIGHT / 2)
