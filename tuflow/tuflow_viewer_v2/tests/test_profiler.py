from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.tvdeveloper_tools import Profiler


class TestProfiler(TuflowViewerTestCase):

    def test_singleton(self):
        profiler1 = Profiler()
        profiler2 = Profiler()

        self.assertIs(profiler1, profiler2)
