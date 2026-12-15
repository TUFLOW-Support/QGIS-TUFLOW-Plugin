from __future__ import annotations

from pathlib import Path
import contextlib
from unittest import TestCase


def ensure_viewer_instance():
    """Creates the plugin's TuflowViewer if it doesn't exist yet (production code creates it explicitly in
    the plugin's initGui).
    """
    from qgis.utils import iface
    from tuflow.tuflow_viewer_v2.tvinstance import create_viewer, get_viewer_instance
    return get_viewer_instance() or create_viewer(iface)


class TuflowViewerTestCase(TestCase):

    def setUp(self):
        viewer = ensure_viewer_instance()
        self.old_copy_on_load_setting = viewer.settings.copy_results_on_load
        viewer.settings.copy_results_on_load = False

    def tearDown(self):
        ensure_viewer_instance().settings.copy_results_on_load = self.old_copy_on_load_setting


def get_dataset_path(name: str, dataset_type: str) -> Path | None:
    dir_ = Path(__file__).parent / 'data'
    if dataset_type == 'vector layer':
        return dir_ / 'vector_layers' / name
    if dataset_type == 'result':
        return (dir_ / 'results').glob(f'**/{name}').__next__()


@contextlib.contextmanager
def add_layer_to_qgis(layer):
    """Context manager to ensure that any layer added to QGIS is removed after use as to
    not interfere with other tests.
    """
    from qgis.core import QgsProject
    project = QgsProject.instance()
    project.addMapLayer(layer)
    try:
        yield layer
    finally:
        project.removeMapLayer(layer.id())


@contextlib.contextmanager
def add_layers_to_qgis(layers):
    """Context manager to ensure that any layer added to QGIS is removed after use as to
    not interfere with other tests.
    """
    from qgis.core import QgsProject
    project = QgsProject.instance()
    project.addMapLayers(layers)
    try:
        yield layers
    finally:
        project.removeMapLayers([x.id() for x in layers])


@contextlib.contextmanager
def add_result_to_viewer(result):
    from qgis.core import QgsProject
    from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
    layers = [x.id() for x in result.map_layers()]
    try:
        get_viewer_instance().loader.load_output(result)
        yield result
    finally:
        from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
        QGIS.iface.setActiveLayer(None)
        QgsProject.instance().removeMapLayers(layers)


@contextlib.contextmanager
def add_results_to_viewer(results):
    from qgis.core import QgsProject
    from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
    layers = [x.id() for result in results for x in result.map_layers()]
    try:
        for result in results:
            get_viewer_instance().loader.load_output(result)
        yield results
    finally:
        from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
        QGIS.iface.setActiveLayer(None)
        QgsProject.instance().removeMapLayers(layers)
