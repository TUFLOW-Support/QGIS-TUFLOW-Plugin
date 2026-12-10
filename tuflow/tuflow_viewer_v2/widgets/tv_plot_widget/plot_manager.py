from __future__ import annotations
import typing

from qgis.core import QgsProject, Qgis
from qgis.gui import QgsVertexMarker
from ...selection import Selection, DrawnSelection, SelectionItem
from ...enums import SelectionType, FluxDataType, PlotType
from ...plotting.item_resolver import PlotItemResolver
from .plot_data.base import split_depth_averaging
from ...plotting.plotsourceitem import PlotSourceItem
from .pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve


if typing.TYPE_CHECKING:
    from qgis.core import QgsVectorLayer
    from qgis.gui import QgsMapCanvasItem
    from ...fmts.tvoutput import TuflowViewerOutput
    from .base_plot_widget import TVPlotWidget
    from .pyqtgraph_subclass.custom_plot_widget import CustomPlotWidget

import logging
logger = logging.getLogger('tuflow_viewer')


class PlotManager:
    """Owns the plot's current selection and adds/removes items on the plot.

    Available as `widget.plot_manager`. Uses the widget's `plot_graph`, `toolbar`, `_colours`, `map_feedback`,
    `PLOT_TYPE`, `_geom_type`, `_time_updated`, and `release_colour()`.
    """

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget
        self.selection = Selection(None, [])
        self._drawn_ids = {}  # id(map item) -> selection id, so a drawn item is removed by identity and not by colour
        QgsProject.instance().layersRemoved.connect(self.layers_removed)

    def teardown(self):
        try:
            QgsProject.instance().layersRemoved.disconnect(self.layers_removed)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[PlotManager.teardown - layersRemoved.disconnect] Error occurred: {e}')

    def layers_removed(self, lyrids: list[str]):
        for lyrid in lyrids:
            self.selection.remove(SelectionType.SELECTION, lyrid=lyrid)

    def update_feature_selection(self, lyr: 'QgsVectorLayer | None', selected_fids: list[int]):
        """Updates the selection with the selected features from the given layer."""
        lyrid = lyr.id() if lyr and lyr.isValid() else ''
        if lyrid and self._widget.toolbar.flux_active() and lyr.geometryType() != Qgis.GeometryType.Line:
            return  # the flux tool only accepts lines, so the existing selection is left as is
        self.selection.remove(SelectionType.SELECTION, lyrid=lyrid)
        if lyrid:
            self.selection.add(Selection(lyr, lyr.getFeatures(selected_fids), self._widget.tv.registry.output))

    def add_drawn_item(self, map_item: 'QgsMapCanvasItem'):
        """Adds a drawn item to the current selection."""
        drawn = DrawnSelection(map_item)
        self._drawn_ids[id(map_item)] = drawn.ids[0]
        self.selection.add(drawn)

    def remove_drawn_item(self, map_item: 'QgsMapCanvasItem') -> SelectionItem | None:
        """Removes a drawn item from the current selection. Returns the removed selection.
        Returns None if nothing was removed.
        """
        id_ = self._drawn_ids.pop(id(map_item), None)
        if id_ is not None:
            return self.selection.pop(SelectionType.DRAWN, id_key=id_)
        c = map_item.color() if isinstance(map_item, QgsVertexMarker) else map_item.fillColor()
        return self.selection.pop(SelectionType.DRAWN, colour=c.name())

    def clear_selection(self):
        """Clear entire current selection."""
        self._drawn_ids.clear()
        self.selection.clear()

    def clear_feature_selection(self):
        """Clear all selected features from the current selection."""
        self.selection.remove(SelectionType.SELECTION)

    def clear_drawn_selection(self):
        """Clear the drawn selection from the current selection."""
        self._drawn_ids.clear()
        self.selection.remove(SelectionType.DRAWN)

    def items_for_plotting(self,
                           outputs: list['TuflowViewerOutput'],
                           data_types: list[str],
                           items_on_plot: list[PlotSourceItem],
                           allow_map_output_feature_selection: bool,
                           flux: bool = False,
                           maximum: bool = False) -> list[PlotSourceItem]:
        w = self._widget
        resolver = PlotItemResolver(
            w.PLOT_TYPE, w.tv.registry.output, split_depth_averaging
        )
        resolved = resolver.resolve(
            self.selection, outputs, data_types, items_on_plot, allow_map_output_feature_selection, flux, maximum
        )
        w.branch_count = resolved.branch_count
        return resolved.items

    def get_result_combinations_for_plotting(self, items_on_plot: list[PlotSourceItem]) -> list[PlotSourceItem]:
        tb = self._widget.toolbar
        outputs = [output for result_name in tb.selected_result_names()
                   for output in self._widget.tv.registry.outputs(result_name)]
        extract = self._widget.extract_from_map_outputs()
        items = self.items_for_plotting(outputs, tb.selected_data_types(), items_on_plot, extract)
        # flux is plotted for the selected lines whenever a flux data type is checked, regardless of the flux tool
        if tb.flux_capable and tb.selected_flux_data_types():
            items.extend(self.items_for_plotting(
                outputs, tb.selected_flux_data_types(), items_on_plot, extract, True
            ))
        if tb.maximum_capable and tb.selected_maximum_data_types():
            items.extend(self.items_for_plotting(
                outputs, tb.selected_maximum_data_types(), items_on_plot, extract, False, True
            ))
        return items

    def resync_feature_selection(self):
        """Updates the selection from the current layer's selected features, e.g. after the flux tool is toggled off
        because the selection tool ignores features that are not lines while the flux tool is on."""
        w = self._widget
        lyr = w.qgis.current_layer
        if w.toolbar.selection_active() and lyr is not None:
            self.update_feature_selection(lyr, lyr.selectedFeatureIds())

    def get_current_combinations_on_plot(self) -> list[PlotSourceItem]:
        return self.items_on_plot([x for x in self._widget.plot_graph.items() if isinstance(x, TuflowViewerCurve)])

    def remove_items_from_plot(self, items: list[PlotSourceItem], retained_colours: set[str] = ()):
        w = self._widget
        for item in items:
            plot_item = self.item_2_curve(item, w.plot_graph)
            if w._time_updated:
                plot_item.setVisible(False)
                continue
            if plot_item is None:
                continue
            w._colours.release_shifted(item.colour, plot_item.hover_colour, plot_item.getViewBox())
            geom_type = None
            if w.PLOT_TYPE == PlotType.TIMESERIES:
                geom_type = 'line' if item.data_type in tuple(FluxDataType) else 'marker'
            if plot_item.sel_type == SelectionType.SELECTION and item.colour is not None and item.colour not in retained_colours:
                w.release_colour(plot_item.hover_colour, SelectionType.SELECTION, geom_type)
            if w._geom_type == 'line' and w.PLOT_TYPE != PlotType.TIMESERIES:
                w.map_feedback.cursor_tracker.remove_tracker(plot_item)
            plot_item.getViewBox().removeItem(plot_item)

    def release_plot_colours(self):
        """Gives the colours of the selected items on the plot back to the plot window, e.g. when the plot is closed."""
        w = self._widget
        released = set()
        for item in w.plot_graph.items():
            if not isinstance(item, TuflowViewerCurve) or item.sel_type != SelectionType.SELECTION:
                continue
            if item.hover_colour is None or item.hover_colour in released:
                continue
            released.add(item.hover_colour)
            w.release_colour(item.hover_colour, SelectionType.SELECTION)

    def items_on_plot(self, plot_items: list[TuflowViewerCurve]) -> list[PlotSourceItem]:
        return [plot_item.src_item for plot_item in plot_items]

    def item_2_curve(self, item: PlotSourceItem, plot_graph: 'CustomPlotWidget') -> HoverableCurveItem | None:
        plot_item = [x for x in plot_graph.items() if isinstance(x, TuflowViewerCurve) and x.src_item.id == item.id]
        if item.data_type in ['pipes', 'pits']:
            plot_item = [x for x in plot_item if x.channel_ids == item.channel_ids]
        if len(plot_item) > 1:
            plot_item_ = [x for x in plot_item if x.geom == item.geom]
            if plot_item_:
                plot_item = plot_item_
        if plot_item:
            return plot_item[0]
        return None
