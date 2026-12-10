import unittest
from types import SimpleNamespace

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtWidgets import QApplication

from tuflow.pyqtgraph import PlotWidget
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem


class TestHoverSnap(unittest.TestCase):

    def test_points_within_snap_radius_are_found(self):
        app = QApplication.instance() or QApplication([])
        src_item = SimpleNamespace(output=None, output_id='', data_type='water level', loc='', geom=None, sel_type='',
                                   channel_ids=[], node_ids=[], feedback_context='', units='m', tooltip=None, range=None,
                                   xaxis_name='time', yaxis_name='water level')
        plot = PlotWidget()
        plot.resize(400, 300)
        curve = HoverableCurveItem(src_item, x=[0.0, 10.0], y=[0.0, 10.0])
        plot.addItem(curve)
        plot.show()
        app.processEvents()
        px = curve.hoverItem.pixelVectors()[0].length()
        near = QPointF(5 * px, 0)  # 5 pixels away: outside the 5 px marker, inside the snap radius
        far = QPointF(50 * px, 0)
        self.assertTrue(curve.hoverItem._maskAt(curve._snap_rect(near)).any())
        self.assertFalse(curve.hoverItem._maskAt(curve._snap_rect(far)).any())
        plot.close()


if __name__ == '__main__':
    unittest.main()
