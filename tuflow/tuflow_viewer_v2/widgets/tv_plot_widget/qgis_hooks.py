from __future__ import annotations

import typing
import logging

from qgis.core import QgsMapLayer, QgsFeature, QgsVectorLayer
from qgis.utils import iface

from tuflow.pt.pytuflow import INFO, TuflowPath

from ...temporal_state import TemporalState

if typing.TYPE_CHECKING:
    from .base_plot_widget import TVPlotWidget
    from ...tuflow_viewer import TuflowViewer


logger = logging.getLogger('tuflow_viewer')

qgis_current_time = TemporalState.qgis_current_time
qgis_time_range_end = TemporalState.qgis_time_range_end


class QgisHooks:
    """Tracks the QGIS current layer (and its selection) and the map canvas temporal range for a plot widget.

    - Re-emits the current layer's selection changes through the widget's `selection_changed` signal.
    - Calls the widget's `qgis_time_changed()` when the temporal range changes (plot types extend that method).
    """

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget
        self.current_layer: QgsMapLayer | None = None
        self.on_current_layer_changed(iface.activeLayer())
        iface.mapCanvas().currentLayerChanged.connect(self.on_current_layer_changed)
        iface.mapCanvas().temporalRangeChanged.connect(widget.qgis_time_changed)

    def teardown(self):
        try:
            iface.mapCanvas().currentLayerChanged.disconnect(self.on_current_layer_changed)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[QgisHooks.teardown - currentLayerChanged.disconnect] Error occurred: {e}')
        try:
            iface.mapCanvas().temporalRangeChanged.disconnect(self._widget.qgis_time_changed)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[QgisHooks.teardown - temporalRangeChanged.disconnect] Error occurred: {e}')
        if self.current_layer is not None:
            try:
                self.current_layer.selectionChanged.disconnect(self._on_selection_changed)
            except (TypeError, RuntimeError) as e:  # sometimes the layer is deleted before disconnecting (RuntimeError)
                logger.debug(f'[QgisHooks.teardown - selectionChanged.disconnect] Error occurred: {e}')
            self.current_layer = None

    def on_current_layer_changed(self, layer: QgsMapLayer | None):
        if self.current_layer is not None:
            try:
                self.current_layer.selectionChanged.disconnect(self._on_selection_changed)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[QgisHooks.on_current_layer_changed - selectionChanged.disconnect] Error occurred: {e}')
        if layer is None or layer.type() != QgsMapLayer.VectorLayer:
            self.current_layer = None
            return
        self.current_layer = layer
        self.current_layer.selectionChanged.connect(self._on_selection_changed)

    def _on_selection_changed(self, selected_ids: list[int], deselected_ids: list[int], clear_and_select: bool):
        self._widget.selection_changed.emit(selected_ids, deselected_ids, clear_and_select)


def get_plot_layer(tv: 'TuflowViewer', output_id: str, geom: str) -> QgsMapLayer | None:
    output = tv.registry.output(output_id)
    if not isinstance(output, INFO):
        return None
    for map_layer in output.map_layers():
        if map_layer.storageType() == 'Memory storage':
            name = map_layer.name()
        else:
            name = TuflowPath(map_layer.dataProvider().dataSourceUri()).lyrname
        if name.lower().endswith(f'_{geom.lower()[0]}'):
            return map_layer
    return None


def get_feature(lyr: QgsVectorLayer, feature_id: str) -> QgsFeature | None:
    expr = f'"ID" = \'{feature_id}\' AND "Type" NOT LIKE \'2D\' AND "Type" NOT LIKE \'RL\''
    feats = [f for f in lyr.getFeatures(expr)]
    return feats[0] if feats else None


def get_channel_feature(tv: 'TuflowViewer', output_id: str, channel_id: str) -> QgsFeature | None:
    lyr = get_plot_layer(tv, output_id, 'Line')
    return get_feature(lyr, channel_id) if lyr else None


def get_node_feature(tv: 'TuflowViewer', output_id: str, node_id: str) -> QgsFeature | None:
    lyr = get_plot_layer(tv, output_id, 'Point')
    return get_feature(lyr, node_id) if lyr else None
