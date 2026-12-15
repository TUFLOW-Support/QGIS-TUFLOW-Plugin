from __future__ import annotations

from qgis.PyQt.QtWidgets import QMenu

from .context_menu import ContextMenu
from ..spinbox_action import SpinBoxAction

SIDES = ('Left', 'Right', 'Top', 'Bottom')


class AxisPadding:
    """Padding around the plot's axes, set per side from the plot's context menu.

    The plot is tight by default. Adding padding makes room around it, e.g. to move the legend off the plot.
    """

    MAX_PADDING = 500

    def __init__(self, widget, context_menu: ContextMenu):
        self._widget = widget
        self.menu = QMenu('Axis padding', widget)
        self.actions = {}
        for side in SIDES:
            action = SpinBoxAction(side, 0, self.MAX_PADDING, 0, ' px', widget)
            action.value_changed.connect(self.apply)
            self.menu.addAction(action)
            self.actions[side.lower()] = action
        context_menu.add_group('axis_settings', insert_before=['X axis'])
        context_menu.add_action(self.menu.menuAction(), position=1, group_name='axis_settings', callback=lambda x: True)

    def padding(self) -> dict[str, int]:
        return {side: action.value() for side, action in self.actions.items()}

    def apply(self, *_):
        p = self.padding()
        self._widget.plot_graph.getPlotItem().layout.setContentsMargins(p['left'], p['top'], p['right'], p['bottom'])
