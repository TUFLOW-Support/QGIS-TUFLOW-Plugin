"""Selection of features / drawn items that a plot widget plots.

A ``Selection`` is an ordered collection of immutable ``SelectionItem``s (unique by ``SelectionItem.id``).
How a feature of a viewer layer is turned into a plot location is defined by
``TuflowViewerOutput.selection_location``.
"""
from __future__ import annotations

import json
import typing
from dataclasses import dataclass
from uuid import uuid4

from qgis.core import QgsFeature, QgsGeometry, Qgis, QgsVectorLayer, QgsVariantUtils
from qgis.gui import QgsVertexMarker, QgsMapCanvasItem

from .enums import Domain, FeatureGeometry, SelectionType

import logging
logger = logging.getLogger('tuflow_viewer')

if typing.TYPE_CHECKING:
    from .fmts.tvoutput import TuflowViewerOutput

SELECTION_ID_PREFIX = 'TUFLOW-VIEWER::'


if Qgis.QGIS_VERSION_INT < 33000:
    from qgis.core import QgsWkbTypes
    QGIS_POINT_GEOMETRY = QgsWkbTypes.GeometryType.PointGeometry
    QGIS_LINE_GEOMETRY = QgsWkbTypes.GeometryType.LineGeometry
    QGIS_POLYGON_GEOMETRY = QgsWkbTypes.GeometryType.PolygonGeometry
else:
    QGIS_POINT_GEOMETRY = Qgis.GeometryType.Point
    QGIS_LINE_GEOMETRY = Qgis.GeometryType.Line
    QGIS_POLYGON_GEOMETRY = Qgis.GeometryType.Polygon


_GEOMETRY_TYPES = {
    QGIS_LINE_GEOMETRY: FeatureGeometry.LINE,
    QGIS_POINT_GEOMETRY: FeatureGeometry.POINT,
    QGIS_POLYGON_GEOMETRY: FeatureGeometry.POLYGON,
}



@dataclass(frozen=True)
class SelectionItem:
    id: str  # unique across layers/outputs
    geom: list
    domain: str
    domain_geom: str
    chan_type: str
    is_tv_layer: bool
    sel_type: str
    colour: str | None
    lyrid: str | None
    location: str | None = None  # ID of the plotted location in the output; None means use ``id``
    output_id: str | None = None  # ID of the viewer output the layer belonged to when selected

    @property
    def plot_location(self) -> str:
        return self.id if self.location is None else self.location


def geom_extract(geom: QgsGeometry) -> list:
    if geom.type() == QGIS_POINT_GEOMETRY:
        p = geom.asMultiPoint()[0] if geom.isMultipart() else geom.asPoint()
        return [p.x(), p.y()]
    elif geom.type() == QGIS_LINE_GEOMETRY:
        return [[p.x(), p.y()] for p in geom.asMultiPolyline()[0]] if geom.isMultipart() else [[p.x(), p.y()] for p in geom.asPolyline()]
    elif geom.type() == QGIS_POLYGON_GEOMETRY:
        return [[p.x(), p.y()] for x in geom.asMultiPolygon()[0] for p in x] if geom.isMultipart() else [[p.x(), p.y()] for x in geom.asPolygon() for p in x]
    return []


def _viewer_output(lyr: QgsVectorLayer | None, output_by_id) -> 'tuple[TuflowViewerOutput | None, bool]':
    """Returns the viewer output that the layer belongs to (if any) and whether it is a viewer layer."""
    if lyr is None or lyr.customProperty('tuflow_viewer') is None:  # noqa
        return None, False
    try:
        d = json.JSONDecoder().decode(lyr.customProperty('tuflow_viewer'))
        return output_by_id(d['id']), True
    except json.JSONDecodeError:  # older projects store the output ID only
        output = output_by_id(lyr.customProperty('tuflow_viewer'))
        return output, output is not None


class Selection:
    """Ordered collection of unique ``SelectionItem``s, optionally created from features of a vector layer."""

    _GEOMETRY_TYPES = _GEOMETRY_TYPES

    def __init__(self, lyr: QgsVectorLayer | None = None, feats: typing.Iterable[QgsFeature] = (),
                 output_by_id: typing.Callable[[str], 'TuflowViewerOutput | None'] = lambda _: None):
        self._output_by_id = output_by_id
        self._items: dict[str, SelectionItem] = {}
        if lyr is not None:
            for item in self._items_from_features(lyr, feats):
                self._items[item.id] = item

    @classmethod
    def from_items(cls, items: typing.Iterable[SelectionItem]) -> 'Selection':
        sel = cls()
        for item in items:
            sel._items[item.id] = item
        return sel

    @staticmethod
    def _create_id_from_map_output_selection(feat: QgsFeature, lyr: QgsVectorLayer) -> str:
        """Layer name plus the first non-empty ID, Label or Name field (case-insensitive), else the fid."""
        fields = {x.name().lower(): x.name() for x in feat.fields()}
        for key in ('id', 'label', 'name'):
            field = fields.get(key)
            if field:
                val = feat[field]
                if val is not None and not QgsVariantUtils.isNull(val) and str(val).strip() != '':
                    return f'{lyr.name()}-{val}'
        return f'{lyr.name()}-{feat.id()}'

    def _items_from_features(self, lyr: QgsVectorLayer, feats: typing.Iterable[QgsFeature]) -> list[SelectionItem]:
        lyrid = lyr.id() if lyr.isValid() else ''
        output, is_tv_layer = _viewer_output(lyr, self._output_by_id)
        domain_geom = self._GEOMETRY_TYPES.get(lyr.geometryType())
        if domain_geom is None:
            logger.debug(f'Selection: unsupported geometry type in layer {lyr.name()}')
            return []
        items = []
        for f in feats:
            chan_type = ''
            if output is None:
                location, domain = self._create_id_from_map_output_selection(f, lyr), Domain.MAP_OUTPUT
            else:
                found = output.selection_location(f, lyr.name())
                if found is not None:
                    location, domain, chan_type = found
                else:  # map outputs
                    location, domain = f'{lyrid}-{f.id()}', Domain.MAP_OUTPUT
            id_ = f'{SELECTION_ID_PREFIX}{location}::{lyrid}-{f.id()}'  # unique even if outputs reuse feature IDs
            items.append(SelectionItem(id_, geom_extract(f.geometry()), domain, domain_geom, chan_type, is_tv_layer,
                                       SelectionType.SELECTION, None, lyr.id(), location,
                                       output.id if output is not None else None))
        return items

    @staticmethod
    def geom_extract(geom: QgsGeometry) -> list:
        return geom_extract(geom)

    @property
    def ids(self) -> list[str]:
        return list(self._items)

    def __iter__(self) -> typing.Iterator[SelectionItem]:
        return iter(list(self._items.values()))

    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self):
        return len(self._items) > 0

    def __add__(self, other):
        if isinstance(other, Selection):
            return Selection.from_items([*self, *other])
        if isinstance(other, SelectionItem):
            return Selection.from_items([*self, other])
        raise TypeError(f'Cannot add {type(other)} to Selection')

    def add(self, other: 'Selection | SelectionItem'):
        """Add in place."""
        if isinstance(other, SelectionItem):
            self._items[other.id] = other
        elif isinstance(other, Selection):
            self._items.update(other._items)
        else:
            raise TypeError(f'Cannot add {type(other)} to Selection')

    def clear(self):
        self._items.clear()

    def _matching(self, sel_type: str = None, colour: str = None, lyrid: str = None, id_key: str = None) -> list[SelectionItem]:
        """Items matching all the given criteria, most recently added first."""
        return [
            item for item in reversed(self._items.values())
            if (not id_key or item.id == id_key) and
            (not sel_type or item.sel_type == sel_type) and
            (not colour or item.colour == colour) and
            (not lyrid or item.lyrid == lyrid)
        ]

    def get(self, sel_type: str = None, colour: str = None, lyrid: str = None, id_key: str = None) -> str | None:
        """ID of the most recently added matching item."""
        items = self._matching(sel_type, colour, lyrid, id_key)
        return items[0].id if items else None

    def pop(self, sel_type: str = None, colour: str = None, lyrid: str = None, id_key: str = None) -> SelectionItem | None:
        """Remove and return the most recently added matching item."""
        items = self._matching(sel_type, colour, lyrid, id_key)
        if not items:
            return None
        return self._items.pop(items[0].id)

    def remove(self, sel_type: str = None, colour: str = None, lyrid: str = None, id_key: str = None) -> list[SelectionItem]:
        """Remove and return all matching items."""
        items = self._matching(sel_type, colour, lyrid, id_key)
        for item in items:
            del self._items[item.id]
        return items


class DrawnSelection(Selection):
    """A single item drawn on the map canvas using the plot's draw tool."""

    def __init__(self, map_item: QgsMapCanvasItem, *args, **kwargs):
        super().__init__()
        self.map_item = map_item
        if isinstance(map_item, QgsVertexMarker):
            color = map_item.color()
            geom = geom_extract(QgsGeometry.fromPointXY(map_item.center()))
            domain_geom = FeatureGeometry.POINT
        else:
            color = map_item.fillColor()
            geom = geom_extract(map_item.asGeometry())
            domain_geom = FeatureGeometry.LINE
        self.add(SelectionItem(f'{uuid4()}-{color.name()}', geom, Domain.TWO_D, domain_geom, '', False,
                               SelectionType.DRAWN, color.name(), None))
