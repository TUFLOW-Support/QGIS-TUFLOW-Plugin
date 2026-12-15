from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from qgis.core import QgsDateTimeRange
from qgis.PyQt.QtWidgets import QApplication

from tuflow.pyqtgraph.exporters import ImageExporter

from .map_layout import (DEFAULT_DATETIME_FORMAT, DEFAULT_RELATIVE_FORMAT, GraphicItem, MapLayout, PlotItem,
                         format_datetime, format_relative)
from .plot_animation import FrameAnimator

logger = logging.getLogger('tuflow_viewer')


def time_text_function(relative: bool, fmt: str, reference: datetime | None) -> Callable[[datetime], str]:
    """A function that formats the frame times as dates, or as the time since the reference time."""
    if relative:
        return lambda t: format_relative(t, reference, fmt or DEFAULT_RELATIVE_FORMAT)
    return lambda t: format_datetime(t, fmt or DEFAULT_DATETIME_FORMAT)


def to_python_datetime(secs: int, like: datetime) -> datetime:
    """A datetime from seconds since the epoch (UTC) that is naive/aware in the same way as `like`."""
    dt = datetime.fromtimestamp(secs, timezone.utc)
    return dt if like.tzinfo is not None else dt.replace(tzinfo=None)


def plot_choices(manager) -> dict[int, dict[int, list[str]]]:
    """[window id][view id] = the names of the plot widgets in the view, for the open plot windows."""
    choices = {}
    for window_id, window in sorted(manager.windows.items()):
        choices[window_id] = {}
        for view_id, view in enumerate((window.tabWidget_view1, window.tabWidget_view2)):
            choices[window_id][view_id] = [view.tabText(i) or f'Widget {i + 1}' for i in range(view.count())]
    return choices


def render_plot_image(widget, size: tuple[float, float] | None = None):
    """Renders the plot widget exactly as it appears, at the size of the widget. If `size` (pixels) is given, the
    plot widget is temporarily resized to it so the plot is laid out natively at that size (text and line sizes are
    not scaled)."""
    graph = widget.plot_graph
    if size is None or size[0] < 1 or size[1] < 1:
        return ImageExporter(item=graph.scene()).export(toBytes=True)
    old_min, old_max = graph.minimumSize(), graph.maximumSize()
    graph.setFixedSize(round(size[0]), round(size[1]))
    try:
        QApplication.processEvents()
        return ImageExporter(item=graph.scene()).export(toBytes=True)
    finally:
        graph.setMinimumSize(old_min)
        graph.setMaximumSize(old_max)
        QApplication.processEvents()


def collect_graphics(manager) -> list[GraphicItem]:
    """The markers and lines drawn on the map canvas by the plot windows."""
    graphics = []
    for window_id, window in sorted(manager.windows.items()):
        for i, marker in enumerate(window.markers(), 1):
            graphics.append(GraphicItem(f'Window {window_id} - Marker {i}', [marker.center()], marker.color()))
        for i, line in enumerate(window.lines(), 1):
            points = list(line.asGeometry().asPolyline())
            if points:
                graphics.append(GraphicItem(f'Window {window_id} - Line {i}', points, line.fillColor()))
    return graphics


class MapAnimator(FrameAnimator):
    """Exports a print layout of the map canvas, with the plots added to it, at each frame. A new layout is created
    for every frame, like the legacy animation tool, and exported with the layout exporter.

    `create_layout()` creates the layout, `frame_info(frame)` gives the time label text and the temporal range of
    the map for the frame, and `plots` are the plot widgets (in the order of the layout options' plots)."""

    def __init__(self, create_layout: Callable[[], MapLayout], set_frame: Callable[[int], None],
                 frame_info: Callable[[int], tuple[str, QgsDateTimeRange | None]], plots: list):
        super().__init__(set_frame)
        self._create_layout = create_layout
        self._frame_info = frame_info
        self._plots = plots

    def frame_layout(self, frame: int) -> MapLayout:
        """A new layout for the frame. The caller closes it."""
        text, temporal_range = self._frame_info(frame)
        layout = self._create_layout()
        try:
            images = [render_plot_image(w, layout.plot_pixel_size(i)) for i, w in enumerate(self._plots)]
            layout.set_frame(text, temporal_range, images)
        except Exception:
            layout.close()
            raise
        return layout

    def render(self, file: Path, frame: int):
        layout = self.frame_layout(frame)
        try:
            layout.export_image(str(file))
        finally:
            layout.close()


def resolve_plots(manager, plots: list[PlotItem]) -> list:
    """The plot widgets of the plot items. Raises a ValueError if one no longer exists."""
    return [manager.plot_widget(p.window, p.view, p.widget) for p in plots]
