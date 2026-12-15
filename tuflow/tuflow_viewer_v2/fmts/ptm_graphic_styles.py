"""Hard coded styles for particles drawn as graphics, replicating QGIS_Styles/particles/*.qml.
All the markers are 2 mm circles. A symbol is (fill colour, outline colour, outline width in mm) with RGB colours."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

WHITE = (255, 255, 255)
OTHER_FILL = (157, 222, 225)
OTHER_OUTLINE = (81, 156, 206)


@dataclass
class ParticleStyle:
    name: str
    symbols: list  # of (fill, outline, outline width)
    attribute: str | None = None  # None for a single symbol
    breaks: list = field(default_factory=list)  # graduated: upper bounds of each class, lower bound first
    values: list = field(default_factory=list)  # categorized: the value of each class
    other: int | None = None  # symbol used by categorized values that aren't in `values`; None hides them
    label: str = ''
    labels: list = field(default_factory=list)  # legend label of each symbol, ranges are labelled by their bounds
    unit: str = ''  # appended to the range labels

    def classify(self, data: dict, active: np.ndarray) -> np.ndarray:
        """The symbol index of each active particle (-1 if it isn't drawn)."""
        n = len(active)
        if self.attribute is None or self.attribute not in data:
            return np.zeros(n, dtype=int)
        v = np.asarray(data[self.attribute])[active]
        if self.breaks:
            idx = np.searchsorted(self.breaks[1:], v, side='left')
            idx[(v < self.breaks[0]) | (v > self.breaks[-1])] = -1
            return idx
        idx = np.full(n, -1 if self.other is None else self.other, dtype=int)
        for i, value in enumerate(self.values):
            idx[v == value] = i
        return idx


def marker_symbol(symbol: tuple):
    from qgis.core import QgsMarkerSymbol
    fill, outline, width = symbol
    return QgsMarkerSymbol.createSimple({'name': 'circle', 'size': '2', 'color': ','.join(map(str, fill)) + ',255',
                                         'outline_color': ','.join(map(str, outline)) + ',255',
                                         'outline_width': str(width)})


def create_renderer(style: ParticleStyle):
    """A QGIS renderer of the style, so the vector layer's legend shows the classes. It doesn't need any data."""
    from qgis.core import (QgsCategorizedSymbolRenderer, QgsGraduatedSymbolRenderer, QgsRendererCategory,
                           QgsRendererRange, QgsSingleSymbolRenderer)
    if style.attribute is None:
        return QgsSingleSymbolRenderer(marker_symbol(style.symbols[0]))
    if style.breaks:
        ranges = []
        for i, (lo, hi) in enumerate(zip(style.breaks[:-1], style.breaks[1:])):
            ranges.append(QgsRendererRange(lo, hi, marker_symbol(style.symbols[i]), f'{lo:g} - {hi:g}{style.unit}'))
        return QgsGraduatedSymbolRenderer(style.attribute, ranges)
    categories = [QgsRendererCategory(v, marker_symbol(style.symbols[i]), style.labels[i])
                  for i, v in enumerate(style.values)]
    if style.other is not None:
        categories.append(QgsRendererCategory('', marker_symbol(style.symbols[style.other]), 'Other'))
    return QgsCategorizedSymbolRenderer(style.attribute, categories)


def _symbols(colours: list, outline_widths: list | float = 0.2, outline=WHITE) -> list:
    widths = outline_widths if isinstance(outline_widths, list) else [outline_widths] * len(colours)
    return [(c, outline, w) for c, w in zip(colours, widths)]


STYLES = {s.name: s for s in [
    ParticleStyle('default', [((166, 206, 227), WHITE, 0.2)], label='Default'),
    ParticleStyle('age', _symbols([(0, 63, 92), (88, 80, 141), (188, 80, 144), (255, 99, 97), (255, 166, 0)]),
                  attribute='age', breaks=[0, 1, 2, 3, 5, 100], label='Age', unit=' hrs'),
    ParticleStyle('depth', _symbols([(193, 231, 255), (148, 190, 217), (105, 150, 179), (61, 112, 143), (0, 74, 106)]),
                  attribute='depth', breaks=[0, 1, 2, 3, 5, 100], label='Depth'),
    ParticleStyle('group_id', _symbols([(195, 28, 224), (190, 207, 80), (92, 208, 72), (152, 125, 183),
                                        (231, 113, 72), (183, 72, 75)], [0.2, 0, 0.2, 0, 0, 0]),
                  attribute='groupID', values=[1, 2, 3, 4, 5], other=5, label='Group ID',
                  labels=[f'Group Name {i}' for i in range(1, 6)]),
    # mass.qml classifies on 'age' (which looks like a copy and paste error), the mass is used here
    ParticleStyle('mass', _symbols([(231, 248, 213), (172, 245, 168), (0, 150, 200), (0, 21, 254), (0, 0, 0)], 0),
                  attribute='mass', breaks=[0, 0.5, 1, 2, 3, 5], label='Mass'),
    ParticleStyle('stat', [((21, 81, 221), WHITE, 0.2), ((234, 220, 19), WHITE, 0.2), ((138, 102, 45), WHITE, 0),
                           ((0, 0, 0), WHITE, 0.4)],
                  attribute='stat', values=[1, 2, 3], other=3, label='Status',
                  labels=['Suspended', 'Dry', 'Sediment']),
]}
