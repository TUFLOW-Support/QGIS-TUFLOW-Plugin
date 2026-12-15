from __future__ import annotations

from qgis.PyQt.QtCore import QRectF
from qgis.PyQt.QtGui import QColor

from tuflow.pyqtgraph import PlotCurveItem, mkPen, mkBrush


class DemCurveItem(PlotCurveItem):
    """A DEM profile drawn behind the 1D long plot, either as a line or filled down to `fill_level`.

    Not a `TuflowViewerCurve` since it isn't a result and mustn't be treated as one when the plot is updated, but it
    has the attributes the legend and the customise dialog use.
    """

    FILL_ALPHA = 150
    FILL_LEVEL = -1e7  # effectively infinite so the fill always covers everything plotted
    Z_VALUE = -1000  # behind everything else on the plot

    def __init__(self, layer_id: str, name: str, colour: QColor, filled: bool, x, y, fill_level: float = None):
        super().__init__(x=x, y=y, name=name, connect='finite')
        self.layer_id = layer_id
        self.legend_text = name
        self.custom_label = None  # user defined legend text
        self.default_style = None
        self.selected = False
        self.setZValue(self.Z_VALUE)
        self.set_style(colour, filled, fill_level)

    @property
    def filled(self) -> bool:
        return self.opts['fillLevel'] is not None

    def dataBounds(self, ax, frac=1.0, orthoRange=None):
        """Bounds used for the automatic plot extents - these ignore the fill level."""
        level = self.opts['fillLevel']
        self.opts['fillLevel'] = None
        try:
            return super().dataBounds(ax, frac, orthoRange)
        finally:
            self.opts['fillLevel'] = level

    def boundingRect(self):
        rect = super().boundingRect()
        if self.filled and not rect.isNull() and rect.top() > self.FILL_LEVEL:
            rect = QRectF(rect.left(), self.FILL_LEVEL, rect.width(), rect.bottom() - self.FILL_LEVEL)
        return rect

    def set_style(self, colour: QColor, filled: bool, fill_level: float = None):
        colour = QColor(colour)
        self.setPen(mkPen(colour, width=2 if not filled else 1))
        if filled and fill_level is not None:
            fill = QColor(colour)
            fill.setAlpha(self.FILL_ALPHA)
            self.setBrush(mkBrush(fill))
            self.setFillLevel(fill_level)
        else:
            self.setBrush(None)
            self.setFillLevel(None)
