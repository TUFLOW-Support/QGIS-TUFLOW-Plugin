import logging
from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2 import tuflow_viewer as tv_module
from tuflow.tuflow_viewer_v2.tuflow_viewer import TuflowViewer


def make_viewer():
    viewer = MagicMock()  # unbound methods are run against a mock so no QObject needs creating
    viewer._unloaded = False
    viewer._logger = logging.getLogger('tuflow_viewer')
    viewer.services = MagicMock()
    viewer.loader = MagicMock()
    viewer.plot_windows = MagicMock()
    viewer.integration = MagicMock()
    viewer.iface = MagicMock()
    viewer._action_plot_window = MagicMock()
    viewer._run_unload_step = lambda *a: TuflowViewer._run_unload_step(viewer, *a)
    return viewer


class TestViewerUnload(TestCase):

    def test_project_signals_disconnected_even_if_closing_windows_fails(self):
        viewer = make_viewer()
        viewer.plot_windows.close_all.side_effect = ValueError('boom')
        project = MagicMock()
        with patch.object(tv_module.QgsProject, 'instance', return_value=project):
            TuflowViewer.unload(viewer)
        project.layersAdded.disconnect.assert_called_once_with(viewer.loader.on_layers_added)
        project.layersWillBeRemoved.disconnect.assert_called_once_with(viewer.loader.on_layers_will_be_removed)
        project.readProject.disconnect.assert_called_once()
        project.projectSaved.disconnect.assert_called_once()
        viewer.integration.unload.assert_called_once()

    def test_remaining_steps_run_after_a_disconnect_failure(self):
        viewer = make_viewer()
        project = MagicMock()
        project.layersAdded.disconnect.side_effect = TypeError('not connected')
        with patch.object(tv_module.QgsProject, 'instance', return_value=project):
            TuflowViewer.unload(viewer)
        project.projectSaved.disconnect.assert_called_once()
        viewer.plot_windows.close_all.assert_called_once()

    def test_unload_twice_is_a_noop(self):
        viewer = make_viewer()
        with patch.object(tv_module.QgsProject, 'instance', return_value=MagicMock()):
            TuflowViewer.unload(viewer)
            TuflowViewer.unload(viewer)
        viewer.plot_windows.close_all.assert_called_once()
