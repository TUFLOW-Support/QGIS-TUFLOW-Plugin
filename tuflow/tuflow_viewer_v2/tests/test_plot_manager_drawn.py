from unittest import TestCase
from unittest.mock import MagicMock, patch

from qgis.core import QgsPointXY
from qgis.gui import QgsVertexMarker
from qgis.PyQt.QtGui import QColor

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.enums import SelectionType
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_manager import PlotManager


def marker(canvas, colour):
    m = QgsVertexMarker(canvas)
    m.setCenter(QgsPointXY(1, 2))
    m.setColor(QColor(colour))
    return m


class TestPlotManagerDrawn(TestCase):

    def setUp(self):
        self.widget = MagicMock()
        self.widget._geom_type = 'marker'
        with patch('tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_manager.QgsProject'):
            self.manager = PlotManager(self.widget)
        self.canvas = QGIS.iface.mapCanvas()

    def test_add_and_remove_by_identity_with_same_colour(self):
        a, b = marker(self.canvas, '#ff0000'), marker(self.canvas, '#ff0000')
        self.manager.add_drawn_item(a)
        self.manager.add_drawn_item(b)
        self.assertEqual(2, len(self.manager.selection))
        removed = self.manager.remove_drawn_item(a)
        self.assertIsNotNone(removed)
        self.assertEqual(1, len(self.manager.selection))
        self.assertNotIn(removed.id, self.manager.selection.ids)

    def test_remove_unknown_item_returns_none(self):
        self.assertIsNone(self.manager.remove_drawn_item(marker(self.canvas, '#00ff00')))

    def test_clear_drawn_keeps_feature_selection(self):
        self.manager.add_drawn_item(marker(self.canvas, '#ff0000'))
        self.manager.clear_drawn_selection()
        self.assertEqual(0, len(self.manager.selection))

    def test_clear_selection_forgets_drawn_ids(self):
        a = marker(self.canvas, '#ff0000')
        self.manager.add_drawn_item(a)
        self.manager.clear_selection()
        self.assertEqual(0, len(self.manager.selection))
        self.assertIsNone(self.manager.remove_drawn_item(a))

    def test_drawn_selection_type(self):
        self.manager.add_drawn_item(marker(self.canvas, '#ff0000'))
        self.assertEqual(SelectionType.DRAWN, list(self.manager.selection)[0].sel_type)
