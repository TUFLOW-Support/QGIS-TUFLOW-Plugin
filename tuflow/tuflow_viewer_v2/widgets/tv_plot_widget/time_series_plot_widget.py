from __future__ import annotations

import numpy as np
import typing
try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd
from datetime import datetime, timezone, timedelta

from .pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from .pyqtgraph_subclass.text_curve_item import TextCurveItem

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QPen
from tuflow.pt.pytuflow import TimeSeries

from .base_plot_widget import TVPlotWidget
from ...enums import PlotType, FluxDataType
from .plot_data.time_series import TimeSeriesPlotData
from ...plotting.plotsourceitem import PlotSourceItem
from ...tvdeveloper_tools import Profiler


from ...temporal_controller_widget import temporal_controller
from .qgis_hooks import qgis_current_time

from tuflow.pyqtgraph import mkPen, PlotCurveItem, InfiniteLine, DateAxisItem, AxisItem, ViewBox, mkBrush
from tuflow.compatibility_routines import is_qt6

if is_qt6:
    from qgis.PyQt.QtGui import QAction
else:
    from qgis.PyQt.QtWidgets import QAction

if typing.TYPE_CHECKING:
    from ...fmts.tvoutput import TuflowViewerOutput

import logging
logger = logging.getLogger('tuflow_viewer')


_MAXIMUM_RESULT_POINT_SIZE = 7.


class TimeSeriesPlotWidget(TVPlotWidget):
    PLOT_TYPE = PlotType.TIMESERIES

    def __init__(self, parent=None):
        self._flux_mode = False
        super(TimeSeriesPlotWidget, self).__init__(parent)
        self.plot_data = TimeSeriesPlotData(self)

        # the draw tool draws flux lines as well as markers
        self.drawing.add_geom_type('line')
        self.toolbar.flux_tool_toggled.connect(self._on_flux_toggled)

        # context menu
        self.add_context_menu_group(group_name='time_series', insert_before=['Plot Options'])

        # current time
        self._show_current_time = QAction('Show current time', self)
        self._show_current_time.setCheckable(True)
        self._show_current_time.toggled.connect(self._update_display_time)
        self.add_context_menu_action(
            self._show_current_time,
            position=0,
            group_name='time_series',
            callback=lambda x: True
        )

        # use datetime
        self.as_datetime = QAction('Use datetime', self)
        self.as_datetime.setCheckable(True)
        self.as_datetime.toggled.connect(self._datetime_toggled)
        self.add_context_menu_action(
            self.as_datetime,
            position=1,
            group_name='time_series',
            callback=lambda x: True
        )

        self._cur_time_item = None
        self._time_being_dragged = False

    @property
    def _geom_type(self) -> str:
        """Markers are drawn to plot time series, and lines are drawn to plot flux."""
        return 'line' if self._flux_mode else 'marker'

    def uses_geom_type(self, geom_type: str) -> bool:
        return geom_type in ('marker', 'line')

    def _on_flux_toggled(self, enabled: bool):
        # the flux tool only changes the draw/selection tools. What is plotted depends on the flux data types.
        self._flux_mode = enabled
        self.drawing.on_geom_type_changed()
        if not enabled:
            self.plot_manager.resync_feature_selection()
            self.update_plot()

    def close(self):
        try:
            self.toolbar.flux_tool_toggled.disconnect(self._on_flux_toggled)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[TimeSeriesPlotWidget.close - flux_tool_toggled.disconnect] Error occurred: {e}')
        super().close()
        self.plot_data.teardown()

    def plot_data_types(self, output_names: list[str]) -> list[str]:
        return self.tv.registry.data_types(output_names, 'timeseries')

    def plot_maximum_data_types(self, output_names: list[str]) -> list[str]:
        data_types = []
        for name in output_names:
            for output in self.tv.registry.outputs(name):
                if not isinstance(output, TimeSeries):
                    continue
                data_types.extend(x for x in output.data_types('timeseries') if x not in data_types)
        return data_types

    def plot_data_types_3d(self, output_names: list[str]) -> list[str]:
        return self.tv.registry.data_types(output_names, 'timeseries/3d')

    def qgis_time_changed(self):
        super().qgis_time_changed()
        if hasattr(self, '_show_current_time'):  # may only be partially loaded
            self._update_display_time(self._show_current_time.isChecked())

    def update_reference_time(self, output: 'TuflowViewerOutput', old_reference_time: datetime):
        """Shift the datetime x-data of the output's curves after its reference time has changed."""
        if not self.as_datetime.isChecked():
            return
        shift = (output.reference_time - old_reference_time).total_seconds()
        if not shift:
            return
        for item in self.plot_graph.items():
            if not isinstance(item, TuflowViewerCurve) or item.output_id != output.id:
                continue
            if not item.xData.size:
                continue
            xdata = [float(x) + shift for x in item.xData]
            item.src_item.xdata = xdata
            item.setData(x=xdata, y=item.yData, is_datetime=True)
        self._update_display_time(self._show_current_time.isChecked())
        self.plot_graph.getViewBox().autoRange()
        if self.secondary_vb and self.secondary_vb.isVisible():
            self.secondary_vb.autoRange()

    def plot_flow_regime(self, src_item: 'PlotSourceItem') -> TextCurveItem:
        parent_curve = None
        existing_curve = None
        for curve in self.plot_graph.items():
            if not isinstance(curve, TuflowViewerCurve):
                continue
            if curve.src_item.id == src_item.id:
                existing_curve = curve
        parent_src_item = existing_curve.parent_src_item if existing_curve else None
        for curve in self.plot_graph.items():
            if not isinstance(curve, TuflowViewerCurve):
                continue
            if curve.src_item.output_id != src_item.output_id:
                continue
            if parent_src_item == curve.src_item:
                parent_curve = curve
                break
            if src_item.data_type == 'channel flow regime' and curve.src_item.data_type == 'flow':
                parent_curve = curve
            elif src_item.data_type == 'channel flow regime' and curve.src_item.data_type == 'velocity' and parent_curve is None:
                parent_curve = curve
            elif src_item.data_type == 'node flow regime' and curve.src_item.data_type == 'water level':
                parent_curve = curve

        if existing_curve:
            existing_curve.set_parent_src_item(parent_curve.src_item if parent_curve else None)
            return existing_curve

        if parent_curve:
            ydata = parent_curve.yData
        else:
            ydata = np.zeros((len(src_item.xdata),), dtype='f8')

        # remove nan and any additional flags
        letters = pd.Series(src_item.ydata)
        letters[(letters.astype(str) == 'nan') | (letters.astype(str) == '')] = ' '
        letters = letters.str[0]

        c = (120, 120, 120)
        plot_item = TextCurveItem(
            x=src_item.xdata,
            y=ydata,
            letters=letters.to_numpy(),
            name=src_item.label,
            pen=mkPen((0, 0, 0), width=0.5),
            brush=mkBrush(c),
            src_item=src_item,
            size=10,
            parent_curve=parent_curve,
        )
        plot_item.setZValue(1000)
        self.plot_graph.addItem(plot_item)
        plot_item.sigHoverEvent.connect(self._on_hover)
        return plot_item

    def update_flow_regime_curve(self, new_regime_curve: list[TextCurveItem]):
        for curve in self.plot_graph.items():
            if curve in new_regime_curve or not isinstance(curve, TuflowViewerCurve):
                continue
            if 'flow regime' in curve.src_item.data_type:
                self.plot_flow_regime(curve.src_item)

    @staticmethod
    def _restyle_for_maximum(plot_item: HoverableCurveItem, is_maximum: bool):
        """Switches an overwritten curve between maximum (point only) and normal (line) styling."""
        pen = QPen(plot_item.opts['pen'])
        pen.setStyle(Qt.PenStyle.NoPen if is_maximum else Qt.PenStyle.SolidLine)
        plot_item.setPen(pen)
        if is_maximum:
            colour = QColor(pen.color())
            plot_item.set_markers(True, size=_MAXIMUM_RESULT_POINT_SIZE, fill=colour, outline=colour)
        else:
            plot_item.set_markers(False)

    def _update_plot(self, for_adding: list['PlotSourceItem'], for_overwrite: list['PlotSourceItem']):
        profiler = Profiler()
        profiler('Time Series Plot Total Time')

        # re-order so that flow regime data types are at the end
        key = {x: i + 1000 if 'flow regime' in x.data_type else i for i, x in enumerate(for_adding)}
        for_adding = sorted(for_adding, key=lambda x: key[x])
        new_regime_curves = []
        old_regime_curves = []

        # remove flow regime from 'for overwrite'
        for curve in self.plot_graph.items():
            if not isinstance(curve, TuflowViewerCurve):
                continue
            if curve.src_item.data_type in ['channel flow regime', 'node flow regime']:
                if curve.src_item in for_overwrite:
                    for_overwrite.remove(curve.src_item)
                    old_regime_curves.append(curve)

        time_fmt = 'absolute' if self.as_datetime.isChecked() else 'relative'
        for src_item in for_adding:
            self.active_tool_label.pump()
            for src_item_filled in self.plot_data.populate(src_item, time_fmt):
                self.active_tool_label.pump()

                if src_item_filled.is_flow_regime:
                    profiler('Time Series - Plot Flow Regime')
                    plot_item = self.plot_flow_regime(src_item_filled)
                    if plot_item in old_regime_curves:
                        old_regime_curves.remove(plot_item)
                    new_regime_curves.append(plot_item)
                    profiler('Time Series - Plot Flow Regime')
                    continue

                if for_overwrite:
                    profiler('Time Series - Overwrite Plot Item')
                    # prefer replacing a curve of the same kind (maximum vs. normal), otherwise take the first available
                    idx = next((i for i, x in enumerate(for_overwrite) if x.is_maximum == src_item_filled.is_maximum), 0)
                    item_for_overwrite = for_overwrite.pop(idx)
                    plot_item = self.plot_manager.item_2_curve(item_for_overwrite, self.plot_graph)
                    plot_item.setData(x=src_item_filled.xdata, y=src_item_filled.ydata, name=src_item_filled.label)
                    src_item_filled.colour = item_for_overwrite.colour
                    if item_for_overwrite.is_maximum != src_item_filled.is_maximum:
                        self._restyle_for_maximum(plot_item, src_item_filled.is_maximum)
                    plot_item.src_item = src_item_filled
                    profiler('Time Series - Overwrite Plot Item')
                else:
                    profiler('Time Series - Add New Plot Item')
                    c = src_item_filled.colour if src_item_filled.colour else self.next_colour(src_item_filled.sel_type, 'line' if src_item_filled.data_type in tuple(FluxDataType) else None)
                    src_item_filled.colour = c
                    c = self._colours.shift_colour(c, self.plot_graph.getViewBox())  # shift colour if it is already in use on the same plot
                    plot_item = HoverableCurveItem(
                        x=src_item_filled.xdata,
                        y=src_item_filled.ydata,
                        name=src_item_filled.label,
                        pen=mkPen(c, width=2, style=Qt.PenStyle.NoPen if src_item_filled.is_maximum else Qt.PenStyle.SolidLine),  # a single point has no line
                        src_item=src_item_filled,
                        connect='finite',
                    )
                    if src_item_filled.is_maximum:
                        plot_item.set_markers(True, size=_MAXIMUM_RESULT_POINT_SIZE, fill=QColor(c), outline=QColor(c))
                    self.plot_graph.addItem(plot_item)
                    plot_item.sigHoverEvent.connect(self._on_hover)
                    profiler('Time Series - Add New Plot Item')

        # add back in any flow regime curves that were unused
        for_overwrite.extend([x.src_item for x in old_regime_curves])

        self.plot_manager.remove_items_from_plot(for_overwrite)

        self.update_flow_regime_curve(new_regime_curves)

        profiler('Time Series Plot Total Time')
        profiler.report()

    def _current_plot_time(self) -> datetime | float | None:
        dt = qgis_current_time()
        if dt is None:
            return None
        if self.as_datetime.isChecked():
            return dt.timestamp()
        output = self._current_plot_output()
        if output is None:
            return None
        return (dt - output.reference_time).total_seconds() / 3600.

    def _get_cur_time_item(self) -> InfiniteLine:
        cur_time = self._current_plot_time()
        if self._cur_time_item is None:
            for item in self.plot_graph.items():
                if isinstance(item, InfiniteLine):
                    self._cur_time_item = item
                    break
            if self._cur_time_item is None:
                self._cur_time_item = InfiniteLine(cur_time, pen=mkPen('r', width=2), movable=True, hoverPen=mkPen('y', width=3))
                self.plot_graph.addItem(self._cur_time_item)
                self._cur_time_item.sigDragged.connect(self._on_cur_time_dragged)
                self._cur_time_item.sigPositionChangeFinished.connect(self._on_cur_time_dragged_finished)
        return self._cur_time_item

    def _update_display_time(self, checked: bool):
        if self._time_being_dragged:
            return
        cur_time = self._current_plot_time()
        if cur_time is None:
            return
        self._cur_time_item = self._get_cur_time_item()
        if self._cur_time_item is not None:
            self._cur_time_item.setValue(cur_time)
            self._cur_time_item.setVisible(checked)

    def _on_cur_time_dragged(self):
        if not self._time_being_dragged:
            self._time_being_dragged = True
            cur_time_item = self._get_cur_time_item()
            cur_time_item.setPen(mkPen('y', width=3))
        self._update_qgis_time()

    def _on_cur_time_dragged_finished(self):
        cur_time_item = self._get_cur_time_item()
        cur_time_item.setPen(mkPen('r', width=2))
        self._update_qgis_time()
        self._time_being_dragged = False
        self._update_display_time(True)

    def _update_qgis_time(self):
        self._cur_time_item = self._get_cur_time_item()
        if self._cur_time_item is None:
            return
        cur_time = self._cur_time_item.value()
        if self.as_datetime.isChecked():
            cur_time = datetime.fromtimestamp(self._cur_time_item.value(), tz=timezone.utc)
        else:
            output = self._current_plot_output()
            if not output:
                return
            try:
                cur_time = output.reference_time + pd.Timedelta(hours=cur_time)
            except (TypeError, ValueError, AttributeError) as e:
                logger.debug(f'Error occurred: {e}')
        temporal_controller.setCurrentTime(cur_time)

    def _datetime_toggled(self, checked: bool):
        # update x axis
        if checked:
            axis = DateAxisItem(utcOffset=0, pen=self.plot_graph.getAxis('bottom').pen())
        else:
            axis = AxisItem(orientation='bottom', pen=self.plot_graph.getAxis('bottom').pen())
        self.plot_graph.setAxisItems({'bottom': axis})
        self.plot_graph.plotItem.updateGrid()
        self.axis_style.apply()  # the new axis item has default fonts
        self.axis_labels.refresh()

        for item in self.plot_graph.items():
            if not isinstance(item, TuflowViewerCurve):
                continue
            xdata = item.xData
            if not xdata.size:
                continue
            output = self.tv.registry.output(item.output_id)
            if not output:
                continue
            if checked:
                xdata = [(output.reference_time + timedelta(hours=float(x))).timestamp() for x in xdata]
            else:
                xdata = [(datetime.fromtimestamp(x, tz=timezone.utc) - output.reference_time).total_seconds() / 3600. for x in xdata]
            item.src_item.xdata = xdata
            item.setData(x=xdata, y=item.yData, is_datetime=checked)

        # update the current time item
        self._update_display_time(self._show_current_time.isChecked())

        # update view
        self.plot_graph.getViewBox().autoRange()
        if self.secondary_vb and self.secondary_vb.isVisible():
            self.secondary_vb.autoRange()

        # loop through other linked views
        if self.linker.enabled:
            for w in self.plot_window.find_plot_widgets(self):
                if w is self:
                    continue
                if w.linker.enabled:
                    w.as_datetime.setChecked(checked)
