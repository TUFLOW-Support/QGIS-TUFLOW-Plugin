from __future__ import annotations

import logging

import numpy as np

from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QPolygonF
from qgis.PyQt.QtWidgets import QAction

from .base_plot_widget import TVPlotWidget
from ...enums import PlotType
from .plot_data.section import SectionPlotData
from .section_dem import SectionDem
from .overwrite_matcher import find_overwrite_index
from ...plotting.plotsourceitem import PlotSourceItem
from .pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from .pyqtgraph_subclass.hoverable_scatter_plot import HoverableScatterPlot
from .pyqtgraph_subclass.polygon import Polygons
from .pyqtgraph_subclass.pit_curve_item import PitCurveItem
from ...tvdeveloper_tools import Profiler
from .qgis_hooks import qgis_current_time, qgis_time_range_end, get_plot_layer

from tuflow.pyqtgraph import mkPen, mkBrush
from tuflow.pt.pytuflow import misc


logger = logging.getLogger('tuflow_viewer')


class SectionPlotWidget(TVPlotWidget):
    PLOT_TYPE = PlotType.SECTION

    def __init__(self, parent=None):
        self._geom_type = 'line'
        super().__init__(parent)
        self.plot_data = SectionPlotData(self)
        self.pits_action = QAction('Display pits as points', self)
        self.pits_action.setCheckable(True)
        self.pits_action.toggled.connect(lambda _: self._replot_pits())
        self.context_menu.add_action_after(self.pits_action, 'Customise...', callback=lambda x: self.dem.available())
        self.dem = SectionDem(self, self.context_menu)
        self.long_geom_action = QAction('Use 1D long plot geometry', self)
        self.long_geom_action.setCheckable(True)
        self.long_geom_action.setVisible(False)
        self.long_geom_action.toggled.connect(self._on_long_geom_toggled)
        self.toolbar.selection_action_menu.insertAction(self.toolbar.clear_selection_action, self.long_geom_action)
        if self.tv:
            self.tv.outputs_changed.connect(self._update_long_geom_action)
            self.tv.outputs_removed.connect(self._update_long_geom_action)
        self._update_long_geom_action()
        self.toolbar.branch_selection_changed.connect(self.update_branch_visibility)
        self._geom_cache = {}  # for long plots, saves having to do the same expensive feature queries multiple times

    def close(self):
        super().close()
        self.plot_data.teardown()
        self.dem.teardown()
        if self.tv:
            for signal in (self.tv.outputs_changed, self.tv.outputs_removed):
                try:
                    signal.disconnect(self._update_long_geom_action)
                except (TypeError, RuntimeError) as e:
                    logger.debug(f'[SectionPlotWidget.close - disconnect] Error occurred: {e}')

    def extract_from_map_outputs(self) -> bool:
        # following the 1D long plot geometry replaces the need to extract along the selected feature
        return self.long_geom_action.isChecked() or super().extract_from_map_outputs()

    def _update_long_geom_action(self, *_):
        """The option only applies to results that have a 1D long plot."""
        try:
            self.long_geom_action.setVisible(self.dem.available())
        except RuntimeError as e:  # widget deleted
            logger.debug(f'[SectionPlotWidget._update_long_geom_action] Error occurred: {e}')

    def _on_long_geom_toggled(self, _):
        self._time_updated = True  # re-extracts everything in place
        self.update_plot()

    def plot_data_types(self, output_names: list[str]) -> list[str]:
        return [x for x in self.tv.registry.data_types(output_names, 'section') if x != 'node flow regime']

    def plot_data_types_3d(self, output_names: list[str]) -> list[str]:
        return [x for x in self.tv.registry.data_types(output_names, 'section/3d') if x != 'node flow regime']

    def qgis_time_changed(self):
        super().qgis_time_changed()
        self.update_plot()

    def _update_plot(self, for_adding: list[PlotSourceItem], for_overwrite: list[PlotSourceItem]):
        profiler = Profiler()
        profiler('Section Plot Total Time')

        colours_retained = {}
        time = qgis_current_time()
        # map output items are extracted last so that the 1D long plots they can follow are on the plot already
        for_adding = sorted(for_adding, key=lambda x: bool(x.output.is_surface))
        new_geoms = []  # long plot geometries added in this update; the plot may still hold stale ones
        for src_item in for_adding:
            self.active_tool_label.pump()
            if self.long_geom_action.isChecked() and src_item.output.is_surface:
                geoms = new_geoms or self.dem.geometries()
                if geoms:
                    src_item.geom = geoms[0]
            for src_item_filled in self.plot_data.populate(src_item, time):
                self.active_tool_label.pump()
                if not src_item_filled.ready_for_plotting:
                    continue

                self.branch_count = max(self.branch_count, src_item_filled.branch_count)

                # long plot geometry
                if src_item_filled.channel_ids:
                    key = f'{src_item_filled.output_id}/{src_item_filled.loc}'
                    if key not in self._geom_cache:
                        profiler('Section - long_plot_geom()')
                        geom = self.long_plot_geom(src_item_filled.output.id, src_item_filled.channel_ids)
                        self._geom_cache[key] = geom
                        profiler('Section - long_plot_geom()')
                    src_item_filled.geom = self._geom_cache[key]
                    if src_item_filled.geom and src_item_filled.geom not in new_geoms:
                        new_geoms.append(src_item_filled.geom)

                if src_item_filled.is_pipes:
                    profiler('Section - Plot Pipes')
                    self.plot_pipes(src_item_filled)
                    profiler('Section - Plot Pipes')
                    continue

                if src_item_filled.is_pits:
                    profiler('Section - Plot Pits')
                    self.plot_pits(src_item_filled)
                    profiler('Section - Plot Pits')
                    continue

                if self._overwrite_existing_plot_item(src_item_filled, for_overwrite, colours_retained):
                    src_item.colour = src_item_filled.colour
                    continue

                profiler('Section - Add New Plot Item')
                c = src_item.colour if src_item.colour else self.next_colour(src_item_filled.sel_type)  # use same colour for different branches (use item here not item_)
                src_item.colour = c
                src_item_filled.colour = c
                c = self._colours.shift_colour(c, self.plot_graph.getViewBox())  # shift colour if it is already in use on the same plot
                plot_item = HoverableCurveItem(
                    x=src_item_filled.xdata,
                    y=src_item_filled.ydata,
                    name=src_item_filled.label,
                    pen=mkPen(c, width=2),
                    src_item=src_item_filled,
                    connect='finite'
                )
                self.plot_graph.addItem(plot_item)
                if src_item_filled.feedback_context != 'static':
                    self.map_feedback.cursor_tracker.add_tracker(plot_item, src_item_filled.geom)
                plot_item.sigHoverEvent.connect(self._on_hover)

                if src_item_filled.branch_count > 1 and not self.toolbar.branch_selector.is_checked(src_item_filled.branch):
                    plot_item.setVisible(False)
                    self.map_feedback.cursor_tracker.set_visible(plot_item, False)

                profiler('Section - Add New Plot Item')

        self.plot_manager.remove_items_from_plot(for_overwrite, colours_retained)
        self.toolbar.branch_selector.set_count(self.branch_count)
        self.toolbar.branch_selector_action.setVisible(bool(self.branch_count > 1))
        self.dem.refresh()

        profiler('Section Plot Total Time')
        profiler.report()

    def _overwrite_existing_plot_item(self, src_item: PlotSourceItem, for_overwrite: list[PlotSourceItem], colours_retained: dict) -> bool:
        if not for_overwrite:
            return False

        idx = find_overwrite_index(src_item, for_overwrite, colours_retained,
                                   skip=lambda x: x.data_type in ['pipes', 'pits'], branch_aware=True)
        if idx is None:
            return False

        profiler = Profiler()
        profiler('Section - Overwrite Plot Item')

        item_for_overwrite = for_overwrite.pop(idx)
        plot_item = self.plot_manager.item_2_curve(item_for_overwrite, self.plot_graph)
        colours_retained[src_item] = item_for_overwrite.colour
        src_item.colour = item_for_overwrite.colour
        plot_item.setData(x=src_item.xdata, y=src_item.ydata, name=src_item.label)
        plot_item.src_item = src_item
        plot_item.update_channel_curve_data()

        if src_item.feedback_context == 'static' and plot_item in self.map_feedback.cursor_tracker:
            self.map_feedback.cursor_tracker.remove_tracker(plot_item)
        elif src_item.feedback_context != 'static' and plot_item not in self.map_feedback.cursor_tracker:
            self.map_feedback.cursor_tracker.add_tracker(plot_item, src_item.geom)
        elif src_item.feedback_context != 'static':
            self.map_feedback.cursor_tracker.set_geometry(plot_item, src_item.geom)

        if src_item.branch_count > 1 and not self.toolbar.branch_selector.is_checked(src_item.branch):
            plot_item.setVisible(False)
            if src_item.feedback_context != 'static':
                self.map_feedback.cursor_tracker.set_visible(plot_item, False)
        else:
            plot_item.setVisible(True)

        profiler('Section - Overwrite Plot Item')
        return True

    def long_plot_geom(self, output_id: str, ids: list[str]):
        if get_plot_layer(self.tv, output_id, 'Line') is None:
            return []
        output = self.tv.registry.output(output_id)
        profiler = Profiler()
        profiler('Section - QGIS feature query')
        filter_ = '"ID" in ({0})'.format(','.join(f"'{id_}'" for id_ in set(ids)))
        if output.DRIVER_NAME == 'GPKG Time Series':
            start = '{0:%Y}-{0:%m}-{0:%d}T{0:%H}:{0:%M}:{0:%S}.{0:%f}'.format(qgis_current_time())
            end = '{0:%Y}-{0:%m}-{0:%d}T{0:%H}:{0:%M}:{0:%S}.{0:%f}'.format(qgis_time_range_end())
            filter_ = '{0} AND "Datetime" >= \'{1}\' AND "Datetime" < \'{2}\''.format(filter_, start, end)
        feats = list(get_plot_layer(self.tv, output_id, 'Line').getFeatures(filter_))
        profiler('Section - QGIS feature query')
        geom = []
        prev_id = None
        for id_ in ids:
            if id_ == prev_id:
                continue
            prev_id = id_
            for feat in feats:
                if feat['ID'] == id_:
                    geom1 = feat.geometry()
                    if geom1.isMultipart():
                        geom1 = geom1.asMultiPolyline()[0]
                    else:
                        geom1 = geom1.asPolyline()
                    geom.extend([(x.x(), x.y()) for x in geom1 if not np.isnan(x.x())])
                    break
        return self.dedupe_vertices(geom)

    @staticmethod
    def dedupe_vertices(geom: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Removes repeated vertices, e.g. where one channel ends and the next starts at the same point, which would
        otherwise split the line used to extract from map outputs into separate segments."""
        out = []
        for pt in geom:
            if not out or not (np.isclose(pt[0], out[-1][0], rtol=0., atol=1e-9) and np.isclose(pt[1], out[-1][1], rtol=0., atol=1e-9)):
                out.append(pt)
        return out

    def plot_pipes(self, src_item: PlotSourceItem):
        # create polygons
        polygons = [
            QPolygonF([
                QPointF(x_, src_item.ydata[i*2,0]),
                QPointF(src_item.xdata[i*2+1], src_item.ydata[i*2+1,0]),
                QPointF(src_item.xdata[i*2+1], src_item.ydata[i*2+1,1]),
                QPointF(x_, src_item.ydata[i*2,1])
            ]) for i, x_ in enumerate(src_item.xdata[::2])
        ]
        # pack polygons with channel and node ids, removing any with NaN vertex values
        polygons = [
            [
                x,
                src_item.channel_ids[i*2],
                src_item.node_ids[i*2],
                src_item.node_ids[i*2+1]
            ] for i, x in enumerate(polygons) if not any([np.isnan(y.y()) for y in x])
        ]

        # unpack now that invalid polygons have been removed
        node_ids = misc.flatten([x[2:] for x in polygons])
        channel_ids = [x[1] for x in polygons]
        polygons = [x[0] for x in polygons]
        if not polygons:
            logger.info('No valid pipes found in section... skipping')
            return

        # add curve to plot
        pipes = Polygons(polygons, channel_ids, node_ids, src_item)
        self.plot_graph.addItem(pipes)
        pipes.setZValue(-100)  # ensure polygons are behind lines/points

        # setup interactivity
        self.map_feedback.cursor_tracker.add_tracker(pipes, src_item.geom)
        pipes.sigHoverEvent.connect(self._on_hover)
        if src_item.branch_count > 1 and not self.toolbar.branch_selector.is_checked(src_item.branch):
            pipes.setVisible(False)
            self.map_feedback.cursor_tracker.set_visible(pipes, False)

    def plot_pits(self, src_item: PlotSourceItem):
        """Pits are vertical lines from the pipe invert to the pit level, or points at the pit level."""
        ydata = np.asarray(src_item.ydata, dtype=float)
        if ydata.ndim == 2:
            inverts, levels = ydata[:, 0], ydata[:, 1]
        else:
            inverts, levels = np.full(ydata.shape, np.nan), ydata
        if self.pits_action.isChecked():
            plot_item = HoverableScatterPlot(
                x=src_item.xdata,
                y=levels,
                src_item=src_item,
                pen=mkPen(color=(0, 0, 0), width=1),
                brush=mkBrush('r'),
                symbol='o',
                size=7,
                feedback_context='node feature'
            )
            self.plot_graph.addItem(plot_item)
        else:
            x = np.asarray(src_item.xdata, dtype=float)
            valid = np.isfinite(x) & np.isfinite(inverts) & np.isfinite(levels)
            if not valid.any():
                return
            node_ids = list(src_item.node_ids) if len(src_item.node_ids) == len(x) else [''] * len(x)
            plot_item = PitCurveItem(x[valid], inverts[valid], levels[valid],
                                     [n for n, v in zip(node_ids, valid) if v], src_item)
            self.plot_graph.addItem(plot_item)
        plot_item.sigHoverEvent.connect(self._on_hover)
        if src_item.branch_count > 1 and not self.toolbar.branch_selector.is_checked(src_item.branch):
            plot_item.setVisible(False)

    def _replot_pits(self):
        """Redraws the pits on the plot, e.g. when switching between polygons and points."""
        pits = [x for x in self.plot_graph.items() if isinstance(x, TuflowViewerCurve) and x.src_item.is_pits]
        src_items = [x.src_item for x in pits if x.isVisible()]
        for item in pits:
            item.getViewBox().removeItem(item)
        for src_item in src_items:
            self.plot_pits(src_item)
        self.legend.refresh()
        self.legend.redraw()

    def update_branch_visibility(self):
        branch_selection = self.toolbar.selected_branches()
        for src_item in self.plot_manager.get_current_combinations_on_plot():
            if src_item.branch_count < 2:
                continue
            plot_item = self.plot_manager.item_2_curve(src_item, self.plot_graph)
            if not plot_item:
                continue
            vis = src_item.branch in branch_selection
            plot_item.setVisible(vis)
            self.map_feedback.cursor_tracker.set_visible(plot_item, vis)
        self.dem.refresh()
