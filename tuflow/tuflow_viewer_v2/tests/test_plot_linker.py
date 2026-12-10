from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_linker import PlotLinker


def make_widget(active=True):
    w = MagicMock()
    w.plot_linker.active = active
    return w


class TestPlotLinker(TestCase):

    def setUp(self):
        patcher = patch('tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_linker.get_viewer_instance',
                        return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_init_activates_icon_and_connects_click(self):
        w = make_widget()
        PlotLinker(w)
        w.plot_linker.setActive.assert_called_once_with(True)
        w.plot_linker.clicked.connect.assert_called_once()

    def test_link_to_other_plot_sets_x_link(self):
        w, other = make_widget(), make_widget()
        PlotLinker(w).link_to(other)
        w.plot_graph.getViewBox().setXLink.assert_called_once_with(other.plot_graph)

    def test_link_ignored_when_disabled(self):
        w, other = make_widget(active=False), make_widget()
        PlotLinker(w).link_to(other)
        w.plot_graph.getViewBox().setXLink.assert_not_called()

    def test_link_to_self_makes_origin(self):
        w = make_widget()
        linker = PlotLinker(w)
        linker.link_to(w)
        self.assertTrue(linker.is_origin)

    def test_unlink_origin_hands_over_to_new_origin(self):
        w = make_widget()
        linker = PlotLinker(w)
        linker.is_origin = True
        linker.unlink()
        self.assertFalse(linker.is_origin)
        w.plot_window.set_origin_plot.assert_called_once_with(w.plot_window.find_new_origin_plot.return_value)

    def test_click_emits_toggled_signal(self):
        w = make_widget()
        linker = PlotLinker(w)
        linker._on_clicked(False)
        w.plot_link_toggled.emit.assert_called_once_with(w, False)
