from __future__ import annotations

import typing

import numpy as np

from qgis.PyQt.QtCore import QFile

from .base import PlotData, plot_tooltip, split_depth_averaging
from ....enums import FluxDataType
from ....plotting.plotsourceitem import PlotSourceItem
from ....tvdeveloper_tools import Profiler

import tuflow.resources.tuflow
from tuflow.pt.pytuflow import TimeSeries

import logging
logger = logging.getLogger('tuflow_viewer')


class TimeSeriesPlotData(PlotData):

    @staticmethod
    def flow_regime_tooltip(src_item: PlotSourceItem, parent_src_item: PlotSourceItem, position: tuple[float, float], flow_regime: str, *args, **kwargs) -> str:
        if parent_src_item:
            string = plot_tooltip(parent_src_item, '', position, *args, **kwargs)
            string = f'{string}\n{src_item.data_type_pretty(src_item.yaxis_name)}: {flow_regime}'
        else:
            position = (position[0], flow_regime) if position else position
            string = plot_tooltip(src_item, '', position , *args, **kwargs)
        if (src_item.data_type == 'channel flow regime' and
                (src_item.chan_type.startswith('C') or src_item.chan_type.startswith('R')) and
                QFile(f':/tuflow-plugin/tuflow_viewer_v2/flow_regime/culvert_flow_regime_{flow_regime.upper()}.png').exists()):
            string += f'\n<img src=":/tuflow-plugin/tuflow_viewer_v2/flow_regime/culvert_flow_regime_{flow_regime.upper()}.png" width="200">'
            string = string.replace('\n', '<br>')
        return string

    def populate_flux(self, src_item: PlotSourceItem, time_fmt: str) -> typing.Generator[PlotSourceItem, None, None]:
        """Extract the flux (or flux integral) across the line of the source item using `pytuflow.flux()`."""
        output = src_item.output
        line = [(x[0], x[1]) for x in src_item.geom]
        if not getattr(output, 'SUPPORTS_FLUX', False) or len(line) < 2:
            return

        src_item.feedback_context = 'static'
        src_item.xaxis_name = 'time'
        src_item.yaxis_name = src_item.data_type
        src_item.tooltip = self.tooltip
        src_item.use_label_in_tooltip = True

        profiler = Profiler()
        profiler(f'pytuflow::{src_item.data_type}()')
        try:
            if src_item.data_type == FluxDataType.FLUX_INTEGRAL:
                if getattr(output, 'SUPPORTS_PROGRESS', False):  # flux_integral() has no callback; replicate it
                    df = self.extract(output, 'flux', {'line': line}, time_fmt=time_fmt, use_unit_flow=True).cumsum()
                    df.columns = df.columns.str.replace('/flux', '/flux integral', regex=False)
                else:
                    df = output.flux_integral({'line': line}, time_fmt=time_fmt, use_unit_flow=True)
            else:
                df = self.extract(output, 'flux', {'line': line}, time_fmt=time_fmt, use_unit_flow=True)
        except (ValueError, IndexError, KeyError, NotImplementedError) as e:
            logger.info(f'pytuflow failed to extract {src_item.data_type}: {e}')
            return
        finally:
            profiler(f'pytuflow::{src_item.data_type}()')

        if df.empty:
            return
        src_item.label = df.columns[0].split('/', 1)[-1]  # e.g. 'flux (q)'
        src_item.xdata = np.array([x.timestamp() for x in df.index]) if time_fmt == 'absolute' else df.index.to_numpy()
        src_item.ydata = df.iloc[:, 0].to_numpy()
        src_item.ready_for_plotting = True
        yield src_item

    def populate_maximum(self, src_item: PlotSourceItem, time_fmt: str) -> typing.Generator[PlotSourceItem, None, None]:
        """A single point at the time and value of the maximum, extracted using `pytuflow.maximum()`."""
        output = src_item.output
        data_type = src_item.data_type
        if not isinstance(output, TimeSeries) or data_type not in output.data_types('timeseries'):
            return
        if not self._location_exists(src_item, output):
            return

        src_item.feedback_context = 'static'
        src_item.xaxis_name = 'time'
        src_item.yaxis_name = data_type
        src_item.units = self._units(data_type)
        src_item.tooltip = self.tooltip
        src_item.label = f'max {self._label(data_type)}'

        profiler = Profiler()
        profiler('pytuflow::maximum()')
        try:
            df = output.maximum(f'{src_item.loc}/{src_item.domain}', data_type, time_fmt=time_fmt)
        except (ValueError, IndexError, KeyError, NotImplementedError) as e:
            logger.info(f'pytuflow failed to extract the maximum: {e}')
            return
        finally:
            profiler('pytuflow::maximum()')

        if df.empty or df.shape[1] < 2:
            return
        tmax, vmax = df.iloc[0, 1], df.iloc[0, 0]
        if tmax is None or vmax is None or tmax != tmax or vmax != vmax:  # no result
            return
        src_item.xdata = np.array([tmax.timestamp() if time_fmt == 'absolute' else tmax], dtype=float)
        src_item.ydata = np.array([vmax], dtype=float)
        src_item.ready_for_plotting = True
        yield src_item

    @staticmethod
    def _location_exists(src_item: PlotSourceItem, output) -> bool:
        if output.DRIVER_NAME == 'Flood Modeller':
            loc = output._id_to_uid(src_item.loc)
            return loc in output.ids(src_item.domain)
        return src_item.loc in output.ids(src_item.domain)

    def populate(self, src_item: PlotSourceItem, time_fmt: str, *args, **kwargs) -> typing.Generator[PlotSourceItem, None, None]:
        if src_item.data_type in [str(x) for x in FluxDataType]:
            yield from self.populate_flux(src_item, time_fmt)
            return
        if src_item.is_maximum:
            yield from self.populate_maximum(src_item, time_fmt)
            return
        output = src_item.output
        data_type, avg_method = split_depth_averaging(src_item.data_type)
        if data_type not in output.data_types('timeseries'):
            return

        src_item.is_flow_regime = 'flow regime' in data_type

        src_item.averaging_method = avg_method
        src_item.data_type = data_type
        if src_item.output.is_surface:
            location = src_item.geom
        else:
            location = f'{src_item.loc}/{src_item.domain}'
            if not self._location_exists(src_item, output):
                return

        src_item.feedback_context = 'static'
        src_item.xaxis_name = 'time'
        src_item.yaxis_name = data_type
        src_item.units = self._units(data_type)
        src_item.ready_for_plotting = True
        src_item.tooltip = self.tooltip if not src_item.is_flow_regime else self.flow_regime_tooltip
        src_item.label = self._label(data_type)

        profiler = Profiler()
        profiler('pytuflow::time_series()')
        try:
            df = self.extract(output, 'time_series', location, data_type, time_fmt=time_fmt, averaging_method=avg_method)
        except (ValueError, IndexError) as e:
            logger.info(f'pytuflow failed to plot time series: {e}')
            return
        finally:
            profiler('pytuflow::time_series()')

        for xdata, ydata, extra in output.time_series_plot(df, data_type, src_item):
            src_item = extra['src_item'] if 'src_item' in extra else src_item
            src_item.xdata = np.array([x.timestamp() for x in xdata]) if time_fmt == 'absolute' else xdata
            src_item.ydata = ydata
            src_item.ready_for_plotting = True
            yield src_item
