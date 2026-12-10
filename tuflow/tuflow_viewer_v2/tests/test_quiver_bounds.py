from unittest import TestCase
from unittest.mock import MagicMock

import numpy as np

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.quiver import Quiver


class TestQuiverBounds(TestCase):

    def test_bounding_rect_uses_x_and_y_extents(self):
        pos = np.array([[100., 5.], [300., 15.], [200., 10.]])
        src_item = MagicMock()
        src_item.data_type = 'vector velocity'
        quiver = Quiver(pos, np.zeros((3, 2)), src_item)
        rect = quiver.boundingRect()
        self.assertEqual((100., 5., 200., 10.), (rect.left(), rect.top(), rect.width(), rect.height()))
