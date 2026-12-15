from __future__ import annotations

import typing
from datetime import datetime, timezone

try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd

from ....plotting.plotsourceitem import PlotSourceItem
from .. import axis_names

if typing.TYPE_CHECKING:
    from ..base_plot_widget import TVPlotWidget


def split_depth_averaging(data_type: str) -> tuple[str, str | None]:
    """Split depth averaging from data type if present."""
    avg_method = None
    if ':' in data_type:
        data_type, _, avg_method = data_type.split(':', 2)
    return data_type, avg_method


def _axis_units(src_item: PlotSourceItem, name, datetime_axis: bool = False) -> str:
    """Units for an axis of the item, e.g. 'm' or 'm3/s', or an empty string if unknown."""
    if isinstance(name, (list, tuple)):
        name = name[-1] if name else ''
    if not name:
        return ''
    imperial = 'us' in str(getattr(src_item.output, 'units', '')).lower()
    return axis_names.units(name, imperial, datetime_axis)


def plot_tooltip(src_item: PlotSourceItem, location_id: str, position: tuple[float, float], *args, **kwargs) -> str:
    """Generate the tooltip for a plot item."""
    string = src_item.output.name if src_item.output else ''
    if location_id:
        string = f'{string}\n{location_id}'
    elif src_item.use_label_in_tooltip:
        string = f'{string}\n{src_item.label}'
    if position:
        if isinstance(position[0], float) and kwargs.get('is_datetime', False):
            dt = datetime.fromtimestamp(position[0], tz=timezone.utc)
            pos0 = '{0:%Y}-{0:%m}-{0:%d} {0:%H}:{0:%M}:{0:%S}'.format(dt)
        else:
            pos0 = f'{position[0]:.3g}'
        pos1 = f'{position[1]:.3g}' if isinstance(position[1], float) else position[1]
        string_ = f'{src_item.data_type_pretty(src_item.xaxis_name)}: {pos0}'
        string = f'{string}\n{string_}' if string else string_
        x_units = src_item.xaxis_units or _axis_units(src_item, src_item.xaxis_name, kwargs.get('is_datetime', False))
        if x_units:
            string = f'{string} {x_units}'
        string = f'{string}\n{src_item.data_type_pretty(src_item.yaxis_name)}: {pos1}'
        y_units = src_item.units or (_axis_units(src_item, src_item.yaxis_name) if isinstance(position[1], float) else '')
        if y_units:
            string = f'{string} {y_units}'
    else:
        string_ = f'{src_item.data_type_pretty(src_item.yaxis_name)}'
        string = f'{string}\n{string_}' if string else string_
    return string


class PlotData:
    """Fills ``PlotSourceItem``s with data from an output for one plot type (strategy used by a plot widget)."""

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget

    def teardown(self):
        pass

    @staticmethod
    def split_depth_averaging(data_type: str) -> tuple[str, str | None]:
        return split_depth_averaging(data_type)

    def _label(self, data_type: str | list[str]):
        return data_type if isinstance(data_type, str) else data_type[-1]

    def _units(self, data_type: str | list[str]) -> str:
        return ''

    def extract(self, output, method: str, *args, **kwargs):
        """Calls `output.<method>(*args, **kwargs)`, reporting progress to the active tool label if the output
        supports a pytuflow progress callback (currently only the python-driver XMDF and NetCDF mesh outputs).
        Falls back to an indeterminate bar otherwise."""
        func = getattr(output, method)
        label = self._widget.active_tool_label
        if not getattr(output, 'SUPPORTS_PROGRESS', False):
            return func(*args, **kwargs)
        try:
            return func(*args, callback=label.set_progress, **kwargs)
        except NotImplementedError:  # driver does not support progress callbacks
            return func(*args, **kwargs)
        finally:
            label.clear_progress()

    tooltip = staticmethod(plot_tooltip)

    def populate(self, src_item: PlotSourceItem, *args, **kwargs) -> typing.Generator[PlotSourceItem, None, None]:
        raise NotImplementedError
