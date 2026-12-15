from __future__ import annotations

import typing
import logging
from collections import OrderedDict

from qgis.PyQt.QtWidgets import QAction

from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve

from tuflow.pt.pytuflow import AppendDict

if typing.TYPE_CHECKING:
    from qgis.PyQt.QtWidgets import QMenu
    from .pyqtgraph_subclass.custom_view_box import CustomViewBox
    from .base_plot_widget import TVPlotWidget


logger = logging.getLogger('tuflow_viewer')


class ContextMenu:
    """Manages the custom actions in the plot's right-click context menu.

    Actions are registered with a group, a position and a callback that decides if the action applies to the
    clicked view box. Groups are inserted before the default menu entries named in `insert_before`.
    """

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget
        self._actions = []
        self._groups = OrderedDict()
        self._sep_actions = []
        self._anchored = []

        # hide some default context menu actions
        for plot_menu_context_action in ['Transforms', 'Downsample', 'Average', 'Alpha', 'Points']:
            widget.plot_graph.plotItem.setContextMenuActionVisible(plot_menu_context_action, False)

        # remove default export action
        widget.plot_graph.scene().contextMenu.pop(0)

    def add_group(self, group_name: str, insert_before: list[str]):
        if group_name not in self._groups:
            self._groups[group_name] = insert_before

    def add_action(self,
                   action: QAction,
                   position: int,
                   group_name: str,
                   callback: typing.Callable[['CustomViewBox'], bool]):
        """Adds custom actions to the context menu."""
        self._actions.append((action, callback, position, group_name))

    def add_action_after(self, action: QAction, anchor_text: str, callback: typing.Callable[['CustomViewBox'], bool] = None):
        """Adds an action directly below the menu entry with the given text, or at the end if it's missing.
        The action is left out when the callback is given and returns False."""
        self._anchored.append((action, anchor_text, callback))

    def create(self, vb: 'CustomViewBox', menu: 'QMenu') -> 'QMenu':
        w = self._widget
        sel = w.selected_curve()
        if sel:
            sel.context_menu_about_to_show()

        for plot_item in w.plot_graph.items():
            if isinstance(plot_item, TuflowViewerCurve):
                plot_item.reset_hover()

        # clear context menu of existing custom actions
        self.clear(menu)

        # sort actions into groups
        menus = AppendDict()
        for action, handler, idx, group in self._actions:
            if handler(vb):
                menus[group] = (action, idx)

        # sort actions within groups by position
        menus_ordered = {}
        for group in menus:
            menus_ordered[group] = sorted(menus[group], key=lambda x: x[1])

        # add ungrouped actions first
        ungrouped = menus_ordered.pop('', ())
        for action, idx in ungrouped:
            if idx >= len(menu.actions()):
                menu.addAction(action)
            else:
                a = menu.actions()[idx]
                menu.insertAction(a, action)

        def add_separator_if_required(i: int, menu: 'QMenu') -> bool:
            a = QAction(w)
            a.setSeparator(True)
            if i >= len(menu.actions()):
                a0 = menu.actions()[-1]
                if not a0.isSeparator():
                    self._sep_actions.append(a)
                    menu.addAction(a)
                    return True
            elif i > 0:
                a0 = menu.actions()[i]
                if not a0.isSeparator():
                    self._sep_actions.append(a)
                    menu.insertAction(a0, a)
                    return True
            return False

        # sort the groups
        groups = []
        while len(groups) < len(self._groups):
            for group, insert_before_txt in self._groups.items():
                idx = None
                for group1 in menus:
                    if group == group1:
                        continue
                    actions = [x[0].text() for x in menus[group1]]
                    for insert_before in insert_before_txt:
                        if insert_before in actions:
                            idx = 999
                            if group1 in groups:
                                i = groups.index(group1)
                                idx = min(i, idx)
                            else:
                                idx = -999
                if idx is None:
                    if group not in groups:
                        groups.append(group)
                elif -999 < idx < 999:
                    groups.insert(idx, group)
        groups = {x: self._groups[x] for x in groups}

        # add grouped actions
        for group, insert_before_txt in groups.items():
            idx = len(menu.actions())
            for txt in insert_before_txt:
                a = [x for x in menu.actions() if x.text() == txt]
                if a:
                    idx = menu.actions().index(a[0])
                    break
            if group not in menus_ordered:
                continue
            if add_separator_if_required(idx, menu):
                idx += 1
            for j, (action, action_idx) in enumerate(menus_ordered[group]):
                k = idx + j
                if k >= len(menu.actions()):
                    menu.addAction(action)
                else:
                    a = menu.actions()[k]
                    menu.insertAction(a, action)
            add_separator_if_required(len(menus_ordered[group]) + idx, menu)

        for action, anchor_text, callback in self._anchored:
            if callback is not None and not callback(vb):
                continue
            anchors = [x for x in menu.actions() if x.text() == anchor_text]
            below = menu.actions()[menu.actions().index(anchors[0]) + 1:] if anchors else []
            if below:
                menu.insertAction(below[0], action)
            else:
                menu.addAction(action)

        self.apply_theme(menu)
        return menu

    def apply_theme(self, menu: 'QMenu'):
        """The pyqtgraph menus are parentless so they don't inherit the plot window's theme."""
        theme = self._widget.tv.theme
        if not theme.valid:
            return
        menu.setStyleSheet(theme.style_sheet)
        menu.setPalette(theme.palette)
        for a in menu.actions():
            sub = a.menu()
            if sub is not None:
                sub.setStyleSheet(theme.style_sheet)
                sub.setPalette(theme.palette)

    def clear(self, menu: 'QMenu'):
        ctx_actions = [x[0] for x in self._actions] + [x[0] for x in self._anchored] + self._sep_actions
        for action in menu.actions():
            if action in ctx_actions:
                menu.removeAction(action)
        self._sep_actions.clear()
