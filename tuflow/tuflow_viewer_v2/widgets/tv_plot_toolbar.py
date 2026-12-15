from __future__ import annotations

from qgis.PyQt.QtWidgets import QToolBar, QComboBox, QWidget, QLabel, QHBoxLayout, QMenu
from qgis.PyQt.QtCore import QSize, pyqtSignal, QSettings
from qgis.PyQt.QtGui import QIcon

from qgis.core import QgsApplication
from qgis.gui import QgsMapCanvasItem
from qgis.utils import iface

from ..tvinstance import get_viewer_instance
from .menu_button import MenuButton, PersistentMenu
from .checked_badge import CheckedActionOverlay
from .branch_selector_menu import BranchSelectorMenu
from .depth_averaging.depth_averaging_menu import DepthAveragingMenu
from .drawn_item_menu import DrawnItemMenu
from .drawn_item_action import DrawnItemAction
from ..fmts.tvoutput import TuflowViewerOutput
from ..theme import TuflowViewerTheme
from ..enums import PlotType, FluxDataType

from tuflow.compatibility_routines import is_qt6

if is_qt6:
    from qgis.PyQt.QtGui import QAction
else:
    from qgis.PyQt.QtWidgets import QAction


class TVPlotToolBar(QToolBar):

    result_name_selection_changed = pyqtSignal()
    data_type_selection_changed = pyqtSignal()
    branch_selection_changed = pyqtSignal()

    plot_by_selection_cleared = pyqtSignal()

    # draw menu
    draw_tool_toggled = pyqtSignal(bool)
    draw_menu_cleared = pyqtSignal()
    draw_menu_action_toggled = pyqtSignal(DrawnItemAction, bool)
    draw_menu_action_removed = pyqtSignal(DrawnItemAction)
    draw_menu_hover_changed = pyqtSignal([], [QgsMapCanvasItem])

    # selection tool
    selection_tool_toggled = pyqtSignal(bool)

    # flux tool
    flux_tool_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIconSize(QSize(16, 16))

        viewer_instance = get_viewer_instance()

        # layer selection
        self.selection_action = QAction(QgsApplication.getThemeIcon('mActionSelectRectangle.svg'), 'Selection', self)
        self.selection_action.setCheckable(True)
        if iface is not None:
            self.selection_action.triggered.connect(iface.actionSelect().trigger)
            self.selection_action.triggered.connect(self.selection_tool_toggled.emit)
        self.selection_action_menu = PersistentMenu(self)
        self.extract_map_outputs_action = QAction('Extract from map outputs', self)
        self.extract_map_outputs_action.setCheckable(True)
        self.selection_action_menu.addAction(self.extract_map_outputs_action)
        self.selection_action_menu.addSeparator()
        self.clear_selection_action = QAction('Clear', self)
        self.clear_selection_action.triggered.connect(self.plot_by_selection_cleared.emit)
        self.selection_action_menu.addAction(self.clear_selection_action)
        self.selection_action.setMenu(self.selection_action_menu)
        self.addAction(self.selection_action)

        # draw menu
        self.draw_action = QAction(viewer_instance.icon('draw') if viewer_instance else QIcon(), 'Draw', self)
        self.draw_action.setCheckable(True)
        self.draw_action.toggled.connect(self.draw_tool_toggled.emit)
        self.draw_action_menu = DrawnItemMenu(self)
        self.draw_action_menu.cleared.connect(self.draw_menu_cleared.emit)
        self.draw_action_menu.action_toggled.connect(self.draw_menu_action_toggled.emit)
        self.draw_action_menu.action_removed.connect(self.draw_menu_action_removed.emit)
        self.draw_action_menu.action_hover_changed.connect(self.on_draw_menu_hover_changed)
        self.draw_action_menu.action_hover_changed[QgsMapCanvasItem].connect(self.on_draw_menu_hover_changed)
        self.draw_action.setMenu(self.draw_action_menu)
        # the time series plot draws lines (for flux) as well as markers, and lists both in the draw menu
        self.flux_capable = self.parent().PLOT_TYPE == PlotType.TIMESERIES
        self.addAction(self.draw_action)

        # flux toggle / menu
        self.flux_btn_action = QAction(
            viewer_instance.icon('flux') if viewer_instance else QIcon(),
            'Flux toggle', 
            self
            )
        self.flux_btn_action.setCheckable(True)
        self.flux_btn_action.setToolTip(
            'Toggles the flux tool on/off.\n\nUse the Draw tool with the flux tool toggled on to draw a flux line.'
        )
        self.flux_action_menu = PersistentMenu(self)
        self.flux_btn_action.setMenu(self.flux_action_menu)
        self.flux_action = QAction('flux', self)
        self.flux_action.setCheckable(True)
        self.flux_integral_action = QAction('flux integral', self)
        self.flux_integral_action.setCheckable(True)
        self.flux_action_menu.addActions([self.flux_action, self.flux_integral_action])
        self.addAction(self.flux_btn_action)
        if not self.flux_capable:
            self.flux_btn_action.setVisible(False)
        self._checked_flux_types = []
        self.flux_btn_action.toggled.connect(self.on_flux_toggled)
        self.flux_action_menu.triggered.connect(self.on_flux_data_type_changed)

        # maximum menu - plots a single point at the maximum result of the checked data types (time series results only)
        self.maximum_capable = self.flux_capable
        self.maximum_btn_action = QAction(
            viewer_instance.icon('double-arrow-up') if viewer_instance else QIcon(),
            'Maximum',
            self
        )
        self.maximum_btn_action.setToolTip(
            'Plot the maximum result of the checked data types as a single point (time series results only).'
        )
        self.maximum_menu = PersistentMenu(self)
        self.maximum_btn_action.setMenu(self.maximum_menu)
        self.addAction(self.maximum_btn_action)
        if not self.maximum_capable:
            self.maximum_btn_action.setVisible(False)
        self.maximum_menu.triggered.connect(self.on_maximum_data_type_changed)

        # result names
        self.active_result_names = []
        self.result_names_menu = MenuButton(
            viewer_instance.icon('layers') if viewer_instance else QIcon(),
            'Result Names',
            self,
            persistent_menu=True
        )
        self.addWidget(self.result_names_menu)
        self.result_names_menu.triggered.connect(self.active_result_names_changed)

        # data types
        self.data_types_menu = MenuButton(
            viewer_instance.icon('selection-filter') if viewer_instance else QIcon(),
            'Data Types',
            self,
            persistent_menu=True
        )
        self.addWidget(self.data_types_menu)
        self.data_types_menu.triggered.connect(self.data_type_selection_changed.emit)

        self.dep_avg_menu = DepthAveragingMenu('Depth Averaging', self.data_types_menu)
        self.dep_avg_menu.changed.connect(self.data_type_selection_changed.emit)

        self.outputs_changed(None)
        if viewer_instance:
            viewer_instance.outputs_changed.connect(self.outputs_changed)
            viewer_instance.outputs_removed.connect(self.outputs_removed)
            viewer_instance.output_renamed.connect(self.output_renamed)

        # branch selector - only for section plots, and only visible when the current long plot has multiple branches
        self.branch_selector = BranchSelectorMenu(
            viewer_instance.icon('branch') if viewer_instance else QIcon(),
            'Branch Selector',
            self,
            persistent_menu=True
        )
        self.branch_selector.setCheckable(False)
        self.branch_selector_action = self.addWidget(self.branch_selector)
        self.branch_selector_action.setVisible(False)
        self.branch_selector.triggered.connect(self.branch_selection_changed.emit)

        self.checked_overlay = CheckedActionOverlay(
            self, [self.selection_action, self.draw_action, self.flux_btn_action]
        )

    def set_theme(self, theme: TuflowViewerTheme):
        if not get_viewer_instance():
            return
        icon = get_viewer_instance().icon if get_viewer_instance() else None
        self.draw_action.setIcon(icon('draw'))
        self.result_names_menu.setIcon(icon('layers'))
        self.data_types_menu.setIcon(icon('selection-filter'))
        self.branch_selector.setIcon(icon('branch'))
        self.flux_btn_action.setIcon(icon('flux'))
        self.maximum_btn_action.setIcon(icon('double-arrow-up'))

    def selection_includes_map_outputs(self) -> bool:
        return self.extract_map_outputs_action.isChecked()

    def flux_active(self) -> bool:
        return self.flux_capable and self.flux_btn_action.isChecked()

    def selected_flux_data_types(self) -> list[str]:
        data_types = []
        if self.flux_action.isChecked():
            data_types.append(FluxDataType.FLUX)
        if self.flux_integral_action.isChecked():
            data_types.append(FluxDataType.FLUX_INTEGRAL)
        return data_types

    def selected_maximum_data_types(self) -> list[str]:
        return [x.text() for x in self.maximum_menu.actions() if x.isChecked()]

    def on_maximum_data_type_changed(self, *args):
        self.data_type_selection_changed.emit()

    def _update_maximum_menu(self):
        """Lists the data types of the time series results that are checked on. Checked data types are retained."""
        if not self.maximum_capable:
            return
        checked = self.selected_maximum_data_types()
        self.maximum_menu.clear()
        actions = [QAction(x, self.maximum_menu) for x in self.parent().plot_maximum_data_types(self.active_result_names)]
        for action in actions:
            action.setCheckable(True)
            action.setChecked(action.text() in checked)
        self.maximum_menu.addActions(actions)
        self.maximum_btn_action.setEnabled(bool(actions))

    def on_flux_toggled(self, checked: bool):
        self.flux_tool_toggled.emit(checked)

    def on_flux_data_type_changed(self, *args):
        checked_types = [x.text() for x in self.flux_action_menu.actions() if x.isChecked()]
        if checked_types and not self._checked_flux_types and not self.selection_action.isChecked() \
                and not self.flux_btn_action.isChecked():
            self.flux_btn_action.setChecked(True)
        elif not checked_types:
            self.flux_btn_action.setChecked(False)
        self._checked_flux_types = checked_types.copy()
        self.data_type_selection_changed.emit()

    def selection_active(self) -> bool:
        return self.selection_action.isChecked()

    def _geom_filter(self, geom: str | None) -> str | None:
        """Only the time series plot lists more than one geometry type in its draw menu."""
        return geom if self.flux_capable else None

    def drawn_item_actions(self, geom: str | None = None) -> list[DrawnItemAction]:
        return self.draw_action_menu.drawn_item_actions(self._geom_filter(geom))

    def draw_menu_editable_action(self, geom: str | None = None) -> DrawnItemAction | None:
        return self.draw_action_menu.editable_action(self._geom_filter(geom))

    def add_drawn_item_action(self, text: str, item: QgsMapCanvasItem, checked: bool, geom: str | None = None):
        self.draw_action_menu.add_action(text, item, checked)

    def remove_drawn_item_action(self, action: DrawnItemAction, geom: str | None = None):
        self.draw_action_menu.remove_action(action)

    def on_draw_menu_hover_changed(self, item: QgsMapCanvasItem = None):
        if item is None:
            self.draw_menu_hover_changed.emit()
            return
        self.draw_menu_hover_changed[QgsMapCanvasItem].emit(item)

    def result_names(self) -> list[str]:
        return [x.text() for x in self.result_names_menu.actions() if not x.isSeparator()]

    def selected_result_names(self) -> list[str]:
        return [x.text() for x in self.result_names_menu.actions() if x.isChecked()]

    def active_result_names_changed(self, action: QAction):
        if action.isSeparator() or action == self.dep_avg_menu.menuAction():
            return
        if action.isChecked() and action.text() not in self.active_result_names:
            self.active_result_names.append(action.text())
        elif action.text() in self.active_result_names:
            self.active_result_names.remove(action.text())

        # data types
        checked_dtypes = [x.text() for x in self.data_types_menu.actions() if x.isChecked()]
        self.data_types_menu.clear()
        data_types = self.parent().plot_data_types(self.active_result_names)
        actions = [QAction(x, self.data_types_menu) for x in data_types]
        _ = [x.setCheckable(True) for x in actions]
        _ = [x.setChecked(True) for x in actions if x.text() in checked_dtypes]
        self.data_types_menu.addActions(actions)
        self._update_maximum_menu()

        self.result_name_selection_changed.emit()

    def data_types(self) -> list[str]:
        return [x.text() for x in self.data_types_menu.actions() if not x.isSeparator() and x != self.dep_avg_menu.menuAction()]

    def selected_data_types(self) -> list[str]:
        dtypes = [x.text() for x in self.data_types_menu.actions() if x.isChecked()]
        if self.dep_avg_menu is None:
            return dtypes
        for menu in self.dep_avg_menu.menus:
            if not menu.menuAction().isChecked():
                continue
            for action in menu.actions():
                if not action.isChecked():
                    continue
                string = action.to_string()
                if string:
                    dtypes.append(action.to_string())
        return dtypes

    def output_renamed(self, output: TuflowViewerOutput):
        names = [x.name for x in get_viewer_instance().registry.outputs()]
        actions = [x for x in self.result_names_menu.actions() if not x.isSeparator()]
        if len(names) != len(actions):
            return
        for action, name in zip(actions, names):
            if action.text() != name:
                if action.text() in self.active_result_names:
                    self.active_result_names[self.active_result_names.index(action.text())] = name
                action.setText(name)

    def outputs_removed(self, output_ids: list[str]):
        self.outputs_changed(None)

    def outputs_changed(self, output: TuflowViewerOutput = None):
        """output parameter is newly added."""
        loaded_output_names = get_viewer_instance().registry.result_names() if get_viewer_instance() else []
        previous_count = len(self.active_result_names)

        # remove results that were removed from QGIS
        for output_name in reversed(self.active_result_names):
            if output_name not in loaded_output_names:
                self.active_result_names.remove(output_name)

        # add
        for output_name in loaded_output_names:
            if output_name not in self.active_result_names:
                self.active_result_names.append(output_name)

        # re-populate menu
        self.result_names_menu.clear()
        actions = [QAction(x, self.result_names_menu) for x in loaded_output_names]
        _ = [x.setCheckable(True) for x in actions]
        _ = [x.setChecked(True) for x in actions if x.text() in self.active_result_names]
        self.result_names_menu.addActions(actions)
        new_count = len([x.text() for x in self.result_names_menu.actions() if x.isChecked()])
        require_update_plot = previous_count != new_count and output is None

        # data types
        checked_dtypes = [x.text() for x in self.data_types_menu.actions() if x.isChecked()]
        self.data_types_menu.clear()
        data_types = self.parent().plot_data_types(self.active_result_names)
        actions = [QAction(x, self.data_types_menu) for x in data_types]
        _ = [x.setCheckable(True) for x in actions]
        _ = [x.setChecked(True) for x in actions if x.text() in checked_dtypes]
        self.data_types_menu.addActions(actions)
        self._update_maximum_menu()

        # depth averaging - this needs sorting out
        dtypes_3d = self.parent().plot_data_types_3d(self.active_result_names)
        if dtypes_3d:
            # add 2d depth average options for 3d results
            self.data_types_menu.addSeparator()
            self.dep_avg_menu.set_data_types(dtypes_3d)
            self.data_types_menu.addMenu(self.dep_avg_menu)

        if require_update_plot:
            self.result_name_selection_changed.emit()

    def selected_branches(self) -> list[int]:
        return self.branch_selector.selected_branches()
