from __future__ import annotations

from pathlib import Path
from typing import Sequence, TYPE_CHECKING
import logging

from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry, QgsExpression, QgsFeatureRequest

from .fmts import TimeSeriesMixin
from .tvoutput import FeatureLocation
from ..enums import Domain

from tuflow.pt.pytuflow import LP2D as LP2DBase, TuflowPath

if TYPE_CHECKING:
    from tuflow.pt.pytuflow._outputs.helpers.lp2d_provider import LP2DProvider


logger = logging.getLogger('tuflow_viewer')


CLOSE_ON_REMOVE_PROPERTY = 'tuflow_viewer_close_on_remove'


class LPLineFeatureData:

    def __init__(self, geom: QgsGeometry, origin_label: str, type_: str, comment: str):
        self.geom = geom
        self.origin_label = origin_label
        self.type = type_
        self.comment = comment
        

def lp_line_data(line_feature: QgsFeature) -> LPLineFeatureData:
    geom = line_feature.geometry()
    try:
        origin_label = str(line_feature['Label'])
    except KeyError:
        origin_label = ''
        logger.debug('GIS layer does have "Label" field')
    try:
        type_ = str(line_feature['Type'])
    except KeyError:
        type_ = ''
        logger.debug('GIS layer does not have "Type" field')
    try:
        comment = str(line_feature['Comment'])
    except KeyError:
        comment = ''
        logger.debug('GIS layer does not have "Comment" field')
    return LPLineFeatureData(geom, origin_label, type_, comment)


class LP2D(LP2DBase, TimeSeriesMixin):
    DRIVER_NAME = '2D Long Profile'
    LAYER_TYPE = 'LP2D'
    AUTO_LOAD_METHOD = 'ContextMenu'

    def selection_location(self, feature: QgsFeature, layer_name: str) -> FeatureLocation:
        return (feature['Label'] if isinstance(feature['Label'], str) else ''), Domain.LP_2D, ''

    def __init__(self,
                 fpath: str | Path | Sequence[str | Path],
                 gis_fpath: str | Path = None,
                 layers: list[QgsVectorLayer] = (),
                 pt_layer: dict = None,
                 ):
        from qgis.utils import iface
        parent = iface.mainWindow() if iface else None
        self._loaded = False
        gis_fpath = TuflowPath(gis_fpath)

        try:
            super().__init__(fpath, gis_fpath)
        except Exception as e:
            logger.error('Error loading CSV: Check the file is a correct 2d_lp result and is not empty.')
            return

        self._init_viewer_output_mixin(self.name)

        self.layer = layers[0]
        if not pt_layer or pt_layer.get('layer') is None:
            self.pt_layer = self._create_chainage_point_layer(self.layer)
        else:
            self.pt_layer = pt_layer['layer']
            self._set_close_on_remove(self.pt_layer)
            self._sync_points(self.pt_layer, self.layer, self.labels)

        self._map_layers = [self.layer, self.pt_layer] if self.pt_layer is not None else [self.layer]

        self.init_temporal_properties()
        self._init_styling(self._map_layers, {})

        self._loaded = True

    def close(self):
        self._teardown_viewer_output_mixin()
        self.layer = None

    def add_csv(self, fpath: str | Path | Sequence[str | Path]):
        super().add_csv(fpath)
        if self.pt_layer is not None:
            self._sync_points(self.pt_layer, self.layer, self.labels)

    def ids(self, filter_by: str | None = None) -> list[str]:
        if filter_by is None:
            return super().ids()
        filter_by = str(filter_by)
        filter_ = filter_by.split('/')
        filter_by_adj = []
        for f in filter_:
            if f == 'lp2d':
                continue
            filter_by_adj.append(f)
        filter_by_adj = '/'.join(filter_by_adj) if filter_by_adj else None
        return super().ids(filter_by_adj)

    def data_types(self, filter_by: str | None = None) -> list[str]:
        if filter_by is None:
            return super().data_types()
        filter_by = str(filter_by)
        filter_ = filter_by.split('/')
        if 'section' in filter_ and 'point' in filter_:
            return []
        if 'timeseries' in filter_ and 'line' in filter_:
            return []
        filter_by_adj = []
        if '3d' in filter_:
            return []
        for f in filter_:
            if f == 'lp2d':
                continue
            filter_by_adj.append(f)
        filter_by_adj = '/'.join(filter_by_adj) if filter_by_adj else None
        return super().data_types(filter_by_adj)

    def _find_provider(self, label: str) -> 'LP2DProvider| None':
        results = self._lp.get(label)
        if not results:
            return
        return list(results.values())[0]

    @staticmethod
    def _find_line_feature(line_layer: QgsVectorLayer, label: str) -> QgsFeature | None:
        # compare with "=" on lower case rather than ILIKE so "_" and "%" in labels are not treated as wildcards
        expr = f'lower("Label") = {QgsExpression.quotedString(label.lower())}'
        request = QgsFeatureRequest().setFilterExpression(expr)
        return next(line_layer.getFeatures(request), None)

    def _sync_points(self, pt_layer: QgsVectorLayer, line_layer: QgsVectorLayer, labels: Sequence[str]) -> int:
        """Adds any chainage points that are in the results for the given line labels but not yet on the point layer.
        Returns the number of points added.
        """
        existing = {}
        for f in pt_layer.getFeatures():
            existing.setdefault(str(f['Origin_Label']).lower(), set()).add(f['Label'])

        point_features = []
        for label in labels:
            provider = self._find_provider(label)
            if provider is None:
                continue
            line_feature = self._find_line_feature(line_layer, label)
            if line_feature is None:
                logger.error(f'Could not find any matching labels between the GIS 2d_lp layer and the result CSV files: {label}')
                continue
            line_data = lp_line_data(line_feature)
            exist_labels = existing.get(line_data.origin_label.lower(), set())
            # the same line can have different chainages between results e.g. HPC vs Quadtree
            for ch, pnt_label in zip(provider.provider.ch, provider.pnt_labels):
                if pnt_label in exist_labels:
                    continue
                try:
                    ch = float(ch)
                except (ValueError, TypeError):
                    logger.error(f'Could not convert chainage ({ch}) to float value')
                    continue
                f = QgsFeature(pt_layer.fields())
                f.setGeometry(line_data.geom.interpolate(ch))
                f.setAttributes([line_data.type, str(pnt_label), line_data.comment, ch, line_data.origin_label, self.name])
                point_features.append(f)

        if not point_features:
            return 0

        success, _ = pt_layer.dataProvider().addFeatures(point_features)
        if not success:
            error = pt_layer.dataProvider().lastError()
            logger.error(f'Error creating point features in {pt_layer.name()}: {error}')
            return 0
        pt_layer.updateExtents()
        return len(point_features)

    def _create_chainage_point_layer(self, line_layer: QgsVectorLayer) -> QgsVectorLayer | None:
        # create memory vector layer for point
        uri = f'point?crs={line_layer.crs().authid()}&field=Type:string&field=Label:string&field=Comment:string&field=Chainage:real&field=Origin_Label:string&field=Origin_Result:string'
        pt_layer = QgsVectorLayer(uri, f'{line_layer.name()}_pts', 'memory')
        if not pt_layer.isValid():
            logger.error('Unexpected error creating point layer. Error: layer is invalid.')
            return

        labels = []
        for feat in line_layer.getFeatures():
            try:
                label = feat['Label']
            except KeyError:
                logger.error('Could not find "Label" field in 2d_lp GIS layer')
                return
            labels.append(str(label))

        if not self._sync_points(pt_layer, line_layer, [x for x in self.labels if x.lower() in {y.lower() for y in labels}]):
            logger.error('Could not find any matching labels between the GIS 2d_lp layer and the result CSV files.')
            return
        self._set_close_on_remove(pt_layer)
        return pt_layer

    @staticmethod
    def _set_close_on_remove(pt_layer: QgsVectorLayer):
        """Closes the results when the point layer is removed from the project."""
        pt_layer.setCustomProperty(CLOSE_ON_REMOVE_PROPERTY, True)
