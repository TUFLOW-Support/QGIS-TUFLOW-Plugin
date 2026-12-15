from __future__ import annotations

import logging

from . import axis_names
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from ...enums import PlotType

logger = logging.getLogger('tuflow_viewer')


class AxisLabels:
    """Keeps the axis labels in sync with the result types on the plot.

    Each label lists the short names of the result types plotted against that axis, followed by the units if
    they are the same for all of them, e.g. 'h, d (m)'. Call `refresh()` whenever curves are added, removed or
    moved between axes.
    """

    def __init__(self, widget):
        self._widget = widget
        self.overrides: dict[str, str] = {}  # user defined labels by axis name, replace the generated text

    def refresh(self):
        w = self._widget
        style = w.axis_style.label_style()
        for name, text in self.auto_labels().items():
            text = self.overrides.get(name) or text
            axis = w.plot_graph.getAxis(name)
            if axis is None:
                continue
            if text:
                axis.setLabel(text, **style)
                axis.showLabel(True)
            else:
                axis.showLabel(False)

    def auto_labels(self) -> dict[str, str]:
        """The generated label for each axis, ignoring any user defined text."""
        w = self._widget
        primary, secondary = [], []
        for item in w.plot_graph.items():
            if not isinstance(item, TuflowViewerCurve) or item.src_item is None:
                continue
            vb = item.getViewBox()
            (secondary if getattr(vb, 'axis_name', 'primary') == 'secondary' else primary).append(item)

        labels = {
            'bottom': self._label(primary, 'x'),
            'left': self._label(primary, 'y'),
            'right': '',
            'top': '',
        }
        if w.secondary_vb is not None and w.SECONDARY_AXIS_POS in labels:
            labels[w.SECONDARY_AXIS_POS] = self._label(secondary, 'x' if w.SECONDARY_AXIS_POS in ('top', 'bottom') else 'y')
        return labels

    def _label(self, curves: list[TuflowViewerCurve], direction: str) -> str:
        builder = axis_names.AxisLabelBuilder()
        datetime_axis = self._datetime_axis()
        for curve in curves:
            name = self._axis_name(curve, direction)
            if not name:
                continue
            imperial = self.is_imperial(curve)
            builder.add(axis_names.short_name(name), axis_names.units(name, imperial, datetime_axis))
        return builder.build()

    def _axis_name(self, curve: TuflowViewerCurve, direction: str) -> str:
        src_item = curve.src_item
        name = src_item.xaxis_name if direction == 'x' else src_item.yaxis_name
        if self._widget.PLOT_TYPE == PlotType.CURTAIN and direction == 'y':
            name = 'elevation'  # the plotted data is shown as colour
        if isinstance(name, (list, tuple)):
            name = name[-1] if name else ''
        return name or ''

    def _datetime_axis(self) -> bool:
        as_datetime = getattr(self._widget, 'as_datetime', None)
        return bool(as_datetime is not None and as_datetime.isChecked())

    @staticmethod
    def is_imperial(curve: TuflowViewerCurve) -> bool:
        output = curve.src_item.output
        return 'us' in str(getattr(output, 'units', '')).lower()
