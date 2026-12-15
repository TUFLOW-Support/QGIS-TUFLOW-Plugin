from __future__ import annotations

import numpy as np

from tuflow.pyqtgraph import mkPen

from .hoverable_curve_item import HoverableCurveItem


class PitCurveItem(HoverableCurveItem):
    """Pits as vertical lines from the pipe invert up to the pit level. The line width is in pixels, not data units."""

    COLOUR = '#606060'

    def __init__(self, x, inverts, levels, node_ids, src_item, *args, **kwargs):
        x, inverts, levels = (np.asarray(v, dtype=float) for v in (x, inverts, levels))
        n = len(x)
        xdata = np.column_stack([x, x, np.full(n, np.nan)]).ravel()
        ydata = np.column_stack([inverts, levels, np.full(n, np.nan)]).ravel()
        kwargs.setdefault('pen', mkPen(self.COLOUR, width=3))
        kwargs.setdefault('name', src_item.label)
        super().__init__(src_item, *args, x=xdata, y=ydata, connect='finite', **kwargs)
        self.data_type = 'pits'
        self.feedback_context = 'node feature'
        self.node_ids = np.array([nid for nid in node_ids for _ in range(3)], dtype=object)

    def create_channel_curves(self):
        pass

    def update_channel_curve_data(self):
        pass
