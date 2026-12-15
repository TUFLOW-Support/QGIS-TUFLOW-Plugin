from __future__ import annotations

import logging

from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import QAction

from .context_menu import ContextMenu
from ..spinbox_action import SpinBoxAction

logger = logging.getLogger('tuflow_viewer')

AXIS_NAMES = ('left', 'bottom', 'right', 'top')


class AxisStyle:
    """Axis font size option in the plot's context menu."""

    def __init__(self, widget, context_menu: ContextMenu):
        self._widget = widget
        self.action = SpinBoxAction('Axis font size', 4, 48, self._default_size(), ' pt', widget)
        self.action.value_changed.connect(self.apply)
        self._separator = QAction(widget)
        self._separator.setSeparator(True)
        context_menu.add_group('axis_settings', insert_before=['X axis'])
        # context_menu.add_action(self._separator, position=9, group_name='', callback=lambda x: True)
        context_menu.add_action(self.action, position=0, group_name='axis_settings', callback=lambda x: True)

    def _default_size(self) -> int:
        try:
            size = self._widget.plot_graph.getAxis('bottom').font().pointSize()
        except RuntimeError:
            size = -1
        return size if size > 0 else 9

    def label_style(self) -> dict:
        return {'font-size': f'{self.action.value()}pt'}

    def apply(self, *_):
        """Applies the font size to all axes, including a secondary axis created later."""
        size = self.action.value()
        plot_graph = self._widget.plot_graph
        for name in AXIS_NAMES:
            axis = plot_graph.getAxis(name)
            if axis is None:
                continue
            font = QFont(axis.font())
            font.setPointSize(size)
            axis.setTickFont(font)
            if axis.labelText:
                axis.setLabel(axis.labelText, axis.labelUnits, axis.labelUnitPrefix, **self.label_style())
