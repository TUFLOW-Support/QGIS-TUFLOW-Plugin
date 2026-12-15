from __future__ import annotations

import typing
import logging

from qgis.utils import iface

if typing.TYPE_CHECKING:
    from qgis.PyQt.QtWidgets import QAction
    from .base_plot_widget import TVPlotWidget


logger = logging.getLogger('tuflow_viewer')


class SelectionTool:
    """Updates the plot based on feature selection in the map canvas.

    Uses the widget's toolbar, selection signals, `plot_manager.update_feature_selection()`, `plot_manager.clear_feature_selection()` and
    `update_plot()`, so it must be created after the widget's GUI, menus/toolbar, interaction and plot manager.
    """

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget
        self._started = False  # whether this tool holds a reference on the shared map tool
        self._map_tool = None
        if not widget.tv:
            return
        self._map_tool = widget.tv.selection_map_tool
        widget.selection_changed.connect(self._on_layer_selection_changed)
        widget.clear_feature_selection_requested.connect(self._on_clear_requested)
        widget.selection_tool_toggled.connect(self._on_toggled)
        self._map_tool.finished.connect(self._on_map_tool_finished)

    @property
    def active(self) -> bool:
        """The toolbar's selection action is the single source of truth."""
        return self._widget.toolbar.selection_active()

    @property
    def action(self) -> 'QAction':
        return iface.actionSelect()

    def teardown(self):
        w = self._widget
        for signal, slot, name in (
            (w.selection_changed, self._on_layer_selection_changed, 'selection_changed'),
            (w.clear_feature_selection_requested, self._on_clear_requested, 'clear_feature_selection_requested'),
            (w.selection_tool_toggled, self._on_toggled, 'selection_tool_toggled'),
            (getattr(self._map_tool, 'finished', None), self._on_map_tool_finished, 'map_tool.finished'),
        ):
            if signal is None:
                continue
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[SelectionTool.teardown - disconnect {name}] Error occurred: {e}')
        self._release_map_tool()
        try:
            w.toolbar.selection_action.setChecked(False)
        except RuntimeError as e:  # toolbar already deleted
            logger.debug(f'[SelectionTool.teardown - selection_action.setChecked] Error occurred: {e}')

    def toggle(self, active: bool):
        """Programmatically (un)check the toolbar's selection action."""
        self._widget.toolbar.selection_action.setChecked(active)
        self._apply(active)

    def _apply(self, active: bool):
        if active:
            if self._widget.toolbar.draw_action.isChecked():  # selection and draw tools are mutually exclusive
                self._widget.drawing.stop_for_selection()
            if self._map_tool is not None and not self._started:
                self._started = True
                self._map_tool.start()
        else:
            self._release_map_tool()

    def _release_map_tool(self):
        if self._started:
            self._started = False
            self._map_tool.finish()

    def _on_toggled(self, active: bool):
        # switching away from the draw tool changes the QGIS map tool, which can uncheck the button as a side effect
        self._widget.toolbar.selection_action.setChecked(active)
        self._apply(active)

    def _on_map_tool_finished(self):
        # the map tool has already stopped completely (e.g. Esc), so only the toolbar needs updating
        self._started = False
        try:
            self._widget.toolbar.selection_action.setChecked(False)
        except RuntimeError as e:  # toolbar already deleted
            logger.debug(f'[SelectionTool._on_map_tool_finished] Error occurred: {e}')

    def _on_layer_selection_changed(self, selected_ids: list[int], *args, **kwargs):
        w = self._widget
        if not w.toolbar.selection_active():
            return
        w.plot_manager.update_feature_selection(w.qgis.current_layer, selected_ids)
        w.update_plot()

    def _on_clear_requested(self):
        self._widget.plot_manager.clear_feature_selection()
        self._widget.update_plot()
