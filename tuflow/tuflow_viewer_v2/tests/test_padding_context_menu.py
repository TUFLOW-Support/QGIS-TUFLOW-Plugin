import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from unittest import TestCase
from unittest.mock import patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from qgis.PyQt.QtCore import Qt, QPoint
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication, QMenu, QWidget

from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.custom_plot_widget import CustomPlotWidget


class FakeTVPlotWidget(QWidget):
    """Stands in for the TVPlotWidget that owns the plot graph."""

    def create_context_menu(self, vb, menu):
        self.menu_created_for = vb


class TestPaddingContextMenu(TestCase):

    def setUp(self):
        self.parent_widget = FakeTVPlotWidget()
        self.plot = CustomPlotWidget(self.parent_widget)
        self.plot.resize(400, 300)
        self.plot.show()
        self.plot.getPlotItem().layout.setContentsMargins(0, 0, 100, 0)  # padding on the right
        QApplication.processEvents()
        self.vb = self.plot.getPlotItem().getViewBox()

    def tearDown(self):
        self.plot.close()
        self.parent_widget.close()

    def _right_click(self, pos):
        with patch.object(QMenu, 'popup') as popup:  # the whole menu path runs, only the popup is suppressed
            QTest.mouseClick(self.plot.viewport(), Qt.MouseButton.RightButton, pos=pos)
        return popup

    def test_right_click_in_padding_opens_the_full_context_menu(self):
        popup = self._right_click(QPoint(380, 150))
        popup.assert_called_once()
        self.assertIs(self.vb, self.parent_widget.menu_created_for)

    def test_right_click_in_plot_opens_one_menu(self):
        popup = self._right_click(QPoint(150, 150))
        self.assertEqual(1, popup.call_count)
