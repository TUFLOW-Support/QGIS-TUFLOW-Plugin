from __future__ import annotations

import typing
import logging
from datetime import datetime

import matplotlib.pyplot as plt
try:
    import plotly.express as px
except ImportError:
    px = None

from qgis.gui import QgsMapCanvasItem
from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QWidget, QAction, QToolTip

from .ui_plot_widget import Ui_TVPlotWidget
from .colours import ColourAllocator
from .secondary_axis import SecondaryAxis
from .exporter import PlotExporter
from .qgis_hooks import get_channel_feature, get_node_feature
from ...enums import PlotType
from ...selection import Selection
from .plot_manager import PlotManager
from .context_menu import ContextMenu
from .legend import PlotLegend
from .axis_padding import AxisPadding
from .axis_style import AxisStyle
from .axis_labels import AxisLabels
from .configure import PlotConfigure
from .map_feedback import MapFeedback
from .qgis_hooks import QgisHooks
from .plot_linker import PlotLinker
from .draw_controller import DrawController
from .selection_tool import SelectionTool
from .active_tool_label import ActiveToolLabel
from ...plotting.plotsourceitem import PlotSourceItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from ..drawn_item_action import DrawnItemAction
from ...theme import TuflowViewerTheme, load_theme
from ...tvinstance import get_viewer_instance

from tuflow.compatibility_routines import QT_TAB_FOCUS, QT_PAINTER_ANTIALIASING
from tuflow.pyqtgraph import setConfigOption, mkPen

if typing.TYPE_CHECKING:
    # noinspection PyUnusedImports
    from ...tvinstance import TuflowViewer
    from qgis.PyQt.QtCore import QEvent
    from qgis.PyQt.QtWidgets import QMenu
    from .pyqtgraph_subclass.custom_view_box import CustomViewBox
    from tuflow.pyqtgraph import PlotCurveItem
    from ...fmts.tvoutput import TuflowViewerOutput


logger = logging.getLogger('tuflow_viewer')


class TVPlotWidget(QWidget, Ui_TVPlotWidget):
    """Composite widget with a common lifecycle for its composed collaborators.

    Collaborators are plain classes, created after the ones they depend on and torn down in reverse. Dependencies
    between collaborators are passed explicitly (`SecondaryAxis` and `PlotExporter` take the `context_menu`,
    `DrawController` takes the `exporter`), so the creation order in `__init__` is enforced by the signatures:
      - `plot_manager` (PlotManager): the current selection, and adding/removing items on the plot
      - `qgis` (QgisHooks): QGIS current layer and temporal range tracking
      - `map_feedback` (MapFeedback): hover marker/rubber band/cursor trackers in the map canvas
      - `context_menu` (ContextMenu): custom actions in the right-click menu
      - `secondary_axis` (SecondaryAxis): secondary axis and moving curves between axes
      - `exporter` (PlotExporter): copy/export of plot data and images
      - `linker` (PlotLinker): x-axis linking between plots
      - `legend` (PlotLegend): optional legend toggled from the context menu
      - `axis_style` (AxisStyle): axis font size option in the context menu
      - `axis_padding` (AxisPadding): per-side padding around the axes, set from the context menu
      - `axis_labels` (AxisLabels): axis labels from the result types on the plot
      - `drawing` (DrawController): marker/line draw tool and drawn item handling
      - `selection_tool` (SelectionTool): map canvas feature selection

    Notes:
      - leaveEvent delegates to on_focus_change to reset hover state.
      - subclasses extend `qgis_time_changed()` to react to the QGIS temporal range changing, implement
        `_update_plot()` for their plotting, and set `SECONDARY_AXIS_POS`.
      - the signals below are declared here (Qt requirement) and forward the toolbar's signals.
    """
    SECONDARY_AXIS_POS = 'right'

    selection_changed = pyqtSignal(list, list, bool)  # emitted by `qgis` when the current layer's selection changes
    plot_link_toggled = pyqtSignal(object, bool)
    drawn_item_geom_changed = pyqtSignal(QgsMapCanvasItem)

    # clear plot signals
    clear_all_selection_requested = pyqtSignal()
    clear_drawn_selection_requested = pyqtSignal()
    clear_feature_selection_requested = pyqtSignal()

    # draw tool
    draw_tool_toggled = pyqtSignal(bool)
    draw_item_toggled = pyqtSignal(DrawnItemAction, bool)
    draw_item_removed = pyqtSignal(DrawnItemAction)
    draw_item_hovered = pyqtSignal([], [QgsMapCanvasItem])

    # selection tool
    selection_tool_toggled = pyqtSignal(bool)

    # result types and results
    results_changed = pyqtSignal()
    data_types_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tv: 'TuflowViewer' = get_viewer_instance()
        self._time_updated = False
        self._closed = False

        # init collaborators
        self.map_feedback = MapFeedback()
        self.qgis = QgisHooks(self)
        self.branch_count = 1
        self.plot_manager = PlotManager(self)
        self._setup_gui()
        self.context_menu = ContextMenu(self)
        self._connect_toolbar_signals()
        self.linker = PlotLinker(self)
        self._init_plot_interaction()
        self.secondary_axis = SecondaryAxis(self, self.context_menu)
        self.exporter = PlotExporter(self, self.context_menu)
        self.legend = PlotLegend(self, self.context_menu)
        self.axis_style = AxisStyle(self, self.context_menu)
        self.axis_padding = AxisPadding(self, self.context_menu)
        self.axis_labels = AxisLabels(self)
        self.configure = PlotConfigure(self, self.context_menu)
        self.drawing = DrawController(self, self.exporter)
        self.selection_tool = SelectionTool(self)
        self.active_tool_label = ActiveToolLabel(self.plot_graph, self.toolbar)

    def __repr__(self):
        return f"<TVPlotWidget {self.__class__.__name__}>"

    @property
    def secondary_vb(self) -> 'CustomViewBox | None':
        return self.secondary_axis.vb

    def _init_plot_interaction(self):
        self._active_curve = None  # curve closest to the cursor

        self.plot_graph.getViewBox().hovered.connect(self._on_view_box_hover)
        self.plot_graph.getViewBox().hoveredLeave.connect(self._on_view_box_hover_leave)
        self.results_changed.connect(self.update_plot)
        self.data_types_changed.connect(self.update_plot)

        self._clear_plot_action = QAction('Clear', self)
        self._clear_plot_separator = QAction(self)
        self._clear_plot_separator.setSeparator(True)
        self._clear_plot_action.triggered.connect(self.clear_plot_all)
        self.context_menu.add_action(self._clear_plot_action, position=1, group_name='', callback=lambda x: True)
        self.context_menu.add_action(self._clear_plot_separator, position=2, group_name='', callback=lambda x: True)


    def _teardown_plot_interaction(self):
        for signal, slot, name in (
            (self.plot_graph.getViewBox().hovered, self._on_view_box_hover, 'view box hovered'),
            (self.results_changed, self.update_plot, 'results_changed'),
            (self.data_types_changed, self.update_plot, 'data_types_changed'),
        ):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[BasePlotWidget._teardown_plot_interaction - disconnect {name}] Error occurred: {e}')

    def clear_plot_all(self):
        self.drawing.clear_drawn_items()
        self.plot_manager.clear_feature_selection()
        self.update_plot()

    def _on_view_box_hover(self, ev):
        for item in self.plot_graph.scene().items():
            if hasattr(item, 'data_type'):
                if not item.selected:
                    item.reset_hover()
        self._on_hover(ev.pos(), 'dynamic')

    def _on_view_box_hover_leave(self):
        if self._geom_type == 'line':
            self.map_feedback.update_cursor_tracking(None)
        for item in self.plot_graph.scene().items():
            if isinstance(item, TuflowViewerCurve):
                item.reset_hover()

    def _on_hover(self, pos, feedback_context: str):
        # position is local viewbox coordinates, not the coordinates displayed in the viewbox
        dist = 9e29
        plot_item = None
        curve_item = None
        zValue = -9e29
        for item in self.plot_graph.items():
            if hasattr(item, 'hover_dist'):
                if item.hover_dist < dist or item.active_channel_curve:
                    if item.hover_dist < dist:
                        dist = item.hover_dist
                        plot_item = item
                    elif item.active_channel_curve and dist > 1e20 and item.zValue() > zValue:
                        plot_item = item
                        zValue = item.zValue()
                if item.is_cursor_over_curve:
                    curve_item = item

        if plot_item is None:
            self.map_feedback.update_static_feedback(None)
            QToolTip.hideText()
            self.setToolTip('')

        for item in self.plot_graph.items():
            if hasattr(item, 'hover_dist'):
                item.set_hover_visible(item == plot_item)

        if plot_item is None and curve_item:
            plot_item = curve_item  # not snapped to a point, but cursor is over a curve, so still show that in map canvas

        if 'static' in feedback_context:
            self.map_feedback.update_static_feedback(plot_item.geom if plot_item else None)

        if 'channel feature' in feedback_context:
            feat = get_channel_feature(self.tv, plot_item.src_item.output_id,
                                       plot_item.active_channel_curve.channel_id) if plot_item and plot_item.active_channel_curve else None
            geom = feat.geometry() if feat is not None else None
            if geom is not None:
                geom = Selection.geom_extract(geom)
            self.map_feedback.update_static_feedback(geom)

        if 'node feature' in feedback_context:
            feat = get_node_feature(self.tv, plot_item.src_item.output_id,
                                    plot_item.active_channel_curve.channel_id) if plot_item and plot_item.active_channel_curve else None
            geom = feat.geometry() if feat is not None else None
            if geom is not None:
                geom = Selection.geom_extract(geom)
            self.map_feedback.update_static_feedback(geom)

        if 'dynamic' in feedback_context:
            self.map_feedback.update_cursor_tracking(pos)

        self._active_curve = plot_item

    def selected_curve(self) -> 'PlotCurveItem | None':
        selected = [x for x in self.plot_graph.scene().items() if hasattr(x, 'selected') and x.selected]
        z = -9e29
        active = None
        for sel in selected:
            if sel.zValue() > z:
                z = sel.zValue()
                active = sel
        return active

    def reset_all_mouse_shapes(self):
        for item in self.plot_graph.items():
            if hasattr(item, '_mouseShape'):
                item._mouseShape = None
        if self.secondary_vb is None:
            return
        for item in self.secondary_vb.scene().items():
            if hasattr(item, '_mouseShape'):
                item._mouseShape = None

    def _update_plot(self, for_adding: list['PlotSourceItem'], for_overwrite: list['PlotSourceItem']):
        """Subclass for specific plotting code."""
        pass

    def update_plot(self):
        comb_have = self.plot_manager.get_current_combinations_on_plot()
        comb_want = self.plot_manager.get_result_combinations_for_plotting(comb_have)
        if not comb_have:
            self.plot_graph.getViewBox().enableAutoRange()
        if self._time_updated and self.PLOT_TYPE != PlotType.TIMESERIES:
            for_adding = [x for x in comb_want if not x.static]
            for_overwrite = [x for x in comb_have if not x.static]
        else:
            for_adding = [x for x in comb_want if x not in comb_have]
            for_overwrite = [x for x in comb_have if x not in comb_want]
        with self.active_tool_label.busy():
            self._update_plot(for_adding, for_overwrite)
        self.legend.refresh()
        self.axis_labels.refresh()
        self._time_updated = False
        self.reset_all_mouse_shapes()

    def extract_from_map_outputs(self) -> bool:
        """Whether selected features are also used to extract data from the map outputs."""
        return self.toolbar.selection_includes_map_outputs()

    def _current_plot_output(self):
        output = None
        for item in self.plot_graph.items():
            if isinstance(item, TuflowViewerCurve):
                output = self.tv.registry.output(item.output_id)
                break
        if output is None:
            for result_name in self.toolbar.selected_result_names():
                for output in self.tv.registry.outputs(result_name):
                    break
        if output is None:
            for output in self.tv.registry.outputs():
                break
        return output

    def _setup_gui(self):
        if self.tv:
            self.theme_palette = self.tv.theme.palette
        else:
            self.theme_palette = load_theme('default').palette
        self.setupUi(self)
        self.setFocusPolicy(QT_TAB_FOCUS)
        self.plot_graph.setParent(self)
        self.plot_graph.setBackground(self.theme_palette.base() if self.theme_palette else QColor('#ffffff'))
        setConfigOption('foreground', self.theme_palette.text().color() if self.theme_palette else QColor('#000000'))
        self.plot_graph.showGrid(x=True, y=True)
        self.plot_graph.setRenderHints(QT_PAINTER_ANTIALIASING)

        for axis_name in ['left', 'bottom']:
            axis = self.plot_graph.getAxis(axis_name)
            axis.setPen(mkPen(self.theme_palette.text().color() if self.theme_palette else '#000000'))
            axis.setTextPen(mkPen(self.theme_palette.text().color() if self.theme_palette else '#000000'))

        self._plot_window = None

        # colour cycle
        available_colours = plt.rcParams['axes.prop_cycle'].by_key()['color']
        if px is not None:
            available_colours += px.colors.qualitative.Plotly
        self._colours = ColourAllocator(available_colours)

    def _connect_toolbar_signals(self):
        """Forward the toolbar's signals through this widget's signals."""
        t = self.toolbar
        self._toolbar_connections = [
            (t.draw_menu_cleared, self.clear_drawn_selection_requested.emit),
            (t.draw_tool_toggled, self.draw_tool_toggled.emit),
            (t.draw_menu_action_toggled, self.draw_item_toggled.emit),
            (t.draw_menu_action_removed, self.draw_item_removed.emit),
            (t.draw_menu_hover_changed, self.draw_item_hovered.emit),
            (t.draw_menu_hover_changed[QgsMapCanvasItem], self.draw_item_hovered.emit),
            (t.selection_tool_toggled, self.selection_tool_toggled.emit),
            (t.plot_by_selection_cleared, self.clear_feature_selection_requested.emit),
            (t.result_name_selection_changed, self.results_changed.emit),
            (t.data_type_selection_changed, self.data_types_changed.emit),
        ]
        self._toolbar_connections = [(signal, signal.connect(slot)) for signal, slot in self._toolbar_connections]

    def _disconnect_toolbar_signals(self):
        for i, (signal, connection) in enumerate(self._toolbar_connections):
            try:
                signal.disconnect(connection)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[BasePlotWidget._disconnect_toolbar_signals - disconnect toolbar signal {i}] Error occurred: {e}')
        self._toolbar_connections = []

    @property
    def plot_window(self):
        return self._plot_window

    @plot_window.setter
    def plot_window(self, pw):
        self.drawing.connect_to_plot_window(pw)
        self._plot_window = pw
        self.drawing.set_plot_window_items()

    def uses_geom_type(self, geom_type: str) -> bool:
        """Whether the plot's draw tool can draw the geometry type ('marker' or 'line')."""
        return self._geom_type == geom_type

    def plot_items(self) -> list[TuflowViewerCurve]:
        items = []
        for item in self.plot_graph.items():
            if isinstance(item, TuflowViewerCurve):
                items.append(item)
        return items

    def qgis_time_changed(self):
        """Called when the temporal range in the QGIS map canvas changes. Extended by the plot types."""
        self._time_updated = True

    def toggle_selection_tool(self, active: bool):
        self.selection_tool.toggle(active)

    def add_context_menu_group(self, group_name: str, insert_before: list[str]):
        self.context_menu.add_group(group_name, insert_before)

    def add_context_menu_action(self, action: QAction, position: int, group_name: str,
                                callback: typing.Callable[['CustomViewBox'], bool]):
        self.context_menu.add_action(action, position, group_name, callback)

    def create_context_menu(self, vb: 'CustomViewBox', menu: 'QMenu') -> 'QMenu':
        """Called by the view box when the context menu is raised. Subclasses may extend (see `PreviewPlotWidget`)."""
        return self.context_menu.create(vb, menu)

    def draw_tool_updated(self, *args, **kwargs):
        self.drawing.on_tool_updated(*args, **kwargs)

    def clear_drawn_items(self):
        self.drawing.clear_drawn_items()

    def set_theme(self, theme: TuflowViewerTheme):
        self.theme_palette = self.tv.theme.palette
        if not self.theme_palette:
            return
        self.toolbar.set_theme(theme)
        self.plot_graph.setBackground(self.theme_palette.base())
        setConfigOption('foreground', self.theme_palette.text().color())
        self.plot_graph.setRenderHints(QT_PAINTER_ANTIALIASING)

        for axis_name in ['left', 'bottom', 'right', 'top']:
            axis = self.plot_graph.getAxis(axis_name)
            if not axis:
                continue
            axis.setPen(mkPen(self.theme_palette.text().color()))
            axis.setTextPen(mkPen(self.theme_palette.text().color()))
        self.legend.set_theme()

    def next_colour(self, sel_type: str, geom_type: str | None = None) -> str:
        """Get the next available colour from the plot window's colour allocator.
        The colour is allocated based on the geometry type (marker/line).
        """
        if self._plot_window:
            return self._plot_window.next_colour(geom_type or self._geom_type, sel_type)
        return ''

    def release_colour(self, name: str, sel_type: str, geom_type: str | None = None):
        """Release a previously allocated colour back to the plot window's colour allocator.
        The colour is released based on the geometry type (marker/line), which is the plot's geometry type by default.
        """
        self._colours.release(name)  # required to release colour shifting which is per plot basis
        if self._plot_window:
            self._plot_window.release_colour(name, geom_type or self._geom_type, sel_type)

    def reset_colours(self):
        """Reset all colours in the plot window's colour allocator for the geometry type (marker/line)."""
        self._colours.reset_colours()  # required to release colour shifting which is per plot basis
        if self._plot_window:
            self._plot_window.reset_colours(self._geom_type)

    def on_focus_change(self, old: 'QWidget | None' = None, new: 'QWidget | None' = None):
        """Called when the focus changes in the application."""
        self.map_feedback.hide_hover()
        for item in self.plot_graph.items():
            if hasattr(item, 'hover_dist'):
                item.set_hover_visible(False)

    def suppress_tooltip(self, suppress: bool):
        """Suppress or enable tooltips on all items in the plot graph."""
        for item in self.plot_graph.scene().items():
            if hasattr(item, 'suppress_tooltip'):
                item.suppress_tooltip = suppress

    def get_top_view_box(self) -> 'CustomViewBox':
        """Returns the top-most visible view box, which is the secondary view box if it exists and is visible,
        otherwise the primary view box of the plot graph.
        """
        return self.secondary_vb if self.secondary_vb is not None and self.secondary_vb.isVisible() \
            and self.secondary_vb.zValue() > self.plot_graph.getViewBox().zValue() else self.plot_graph.getViewBox()

    def plot_data_types(self, output_names: list[str]) -> list[str]:
        """Returns all supported/available data types for the plot type and the checked-on results.

        Overridden by subclasses; also called by the toolbar.
        """
        return []

    def plot_maximum_data_types(self, output_names: list[str]) -> list[str]:
        """Returns the data types that a maximum can be plotted for. Overridden by subclasses; also called by the
        toolbar."""
        return []

    def plot_data_types_3d(self, output_names: list[str]) -> list[str]:
        """Returns all supported/available 3D data types for the plot type and the checked-on results.

        Overridden by subclasses; also called by the toolbar.
        """
        return []

    def leaveEvent(self, event: 'QEvent'):
        # override method - this is why camelCase is used here
        self.on_focus_change()
        super().leaveEvent(event)

    def close(self):
        """Tear down the collaborators. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        try:
            self.plot_manager.release_plot_colours()
        except RuntimeError as e:  # plot graph already deleted
            logger.debug(f'[BasePlotWidget.close - release_plot_colours] Error occurred: {e}')
        self._disconnect_toolbar_signals()
        self.selection_tool.teardown()
        self.drawing.teardown()
        self.legend.teardown()
        self._teardown_plot_interaction()
        self.linker.teardown()

        self.plot_manager.teardown()
        self.map_feedback.teardown()
        self.qgis.teardown()
        super().close()

    def update_reference_time(self, output: 'TuflowViewerOutput', old_reference_time: datetime):
        pass
