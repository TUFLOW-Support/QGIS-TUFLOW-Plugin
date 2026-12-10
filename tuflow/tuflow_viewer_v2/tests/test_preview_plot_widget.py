from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.gui.browser.db_preview_widget import PreviewPlotWidget


class TestPreviewPlotWidget(TuflowViewerTestCase):

    def test_creates_with_hidden_toolbar(self):
        w = PreviewPlotWidget()
        self.addCleanup(w.close)
        self.assertTrue(w.toolbar.isHidden())
        self.assertTrue(w.plot_linker.isHidden())

    def test_drawn_item_actions_hidden_in_context_menu(self):
        from qgis.PyQt.QtWidgets import QMenu
        w = PreviewPlotWidget()
        self.addCleanup(w.close)
        menu = w.create_context_menu(w.plot_graph.getViewBox(), QMenu())
        for action in menu.actions():
            if action.text() == 'Clear':
                self.assertFalse(action.isVisible())
            if action.text() in ('Copy...', 'Export...') and action.menu():
                for a in action.menu().actions():
                    if 'drawn items' in a.text():
                        self.assertFalse(a.isVisible())
