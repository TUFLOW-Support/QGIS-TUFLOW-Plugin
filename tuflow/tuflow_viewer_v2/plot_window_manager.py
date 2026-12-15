from __future__ import annotations

import logging
import typing
from datetime import datetime

from qgis.gui import QgsMapTool

from .widgets.plot_window import PlotWindow

if typing.TYPE_CHECKING:
    from .tuflow_viewer import TuflowViewer
    from .fmts.tvoutput import TuflowViewerOutput

logger = logging.getLogger('tuflow_viewer')


class PlotWindowManager:
    """The open plot windows. Available as `TuflowViewer.plot_windows`."""

    def __init__(self, viewer: 'TuflowViewer'):
        self._viewer = viewer
        self.windows = {}  # [window id] = PlotWindow - kept so they can be closed if the tool is unloaded
        self._id_counter = {}

    def create(self, *args):
        """Creates a new plotting window. Triggered when the time-series icon is clicked in the plugin toolbar."""
        id_ = self._next_id()
        w = PlotWindow(self._viewer, id_)
        w.set_theme(self._viewer.theme)
        w.closed.connect(self._on_destroyed)
        self.windows[id_] = w
        w.show()

    def close_all(self):
        for id_, w in self.windows.copy().items():
            try:
                self.windows.pop(id_)
                w.close()
            except RuntimeError as e:
                logger.debug(f'[PlotWindowManager.close_all - window close] Error occurred: {e}')

    def set_theme(self, theme):
        for plot_window in self.windows.values():
            plot_window.set_theme(theme)

    def map_tool_changed(self, tool: QgsMapTool):
        for w in self.windows.values():
            w.map_tool_changed(tool)

    def plot_widget(self, window_id: int = 0, view_id: int = 0, tab_id: int = 0):
        window = self.windows.get(window_id)
        if not window:
            raise ValueError(f'Plot window with id {window_id} not found.')
        if view_id == 0:
            view = window.tabWidget_view1
        elif view_id == 1:
            view = window.tabWidget_view2
        else:
            raise ValueError(f'View with id {view_id} not found.')
        plot_widget = view.widget(tab_id)
        if not plot_widget:
            raise ValueError(f'Plot widget with id {tab_id} not found in view {view_id} of window {window_id}.')
        return plot_widget

    def update_reference_time(self, output: 'TuflowViewerOutput', old_reference_time: datetime):
        for plot in self.windows.values():
            plot.update_reference_time(output, old_reference_time)

    def _on_destroyed(self, w):
        if w in self.windows.values():
            id_ = list(self.windows.keys())[list(self.windows.values()).index(w)]
            self.windows.pop(id_)
            self._reset_id(id_)

    def _reset_id(self, i: int):
        if i in self._id_counter:
            self._id_counter[i] = False

    def _next_id(self) -> int:
        i, key = None, None
        for key, val in self._id_counter.items():
            if not val:
                i = key
                break
        if i is None:
            if key is None:
                i = 0
            else:
                i = key + 1
        self._id_counter[i] = True
        return i
