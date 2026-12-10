from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.pt.pytuflow import TimeSeries
from tuflow.tuflow_viewer_v2.enums import PlotType, Domain
from tuflow.tuflow_viewer_v2.selection import Selection, SelectionItem
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_manager import PlotManager

P = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget'


def output(id_):
    out = MagicMock(spec=TimeSeries)
    out.id = id_
    out.LAYER_TYPE = 'Plot'
    out.SUPPORTS_NODE_LONG_SECTION = False
    out.data_types.side_effect = lambda key='': {'timeseries/point': ['level']}.get(key, [])
    return out


def sel(output_id='out1', loc='N1'):
    return SelectionItem(f'TUFLOW-VIEWER::{loc}::l1-1', [0., 0.], Domain.NODE, 'point', '', True, 'selection', None,
                         'l1', loc, output_id)


class TestItemsForPlotting(TestCase):

    def setUp(self):
        self.widget = MagicMock()
        self.widget.PLOT_TYPE = PlotType.TIMESERIES
        self.registry = {'out1': output('out1')}
        self.viewer = MagicMock()
        self.viewer.registry.output.side_effect = self.registry.get
        for target in (f'{P}.plot_manager.QgsProject', ):
            p = patch(target)
            p.start()
            self.addCleanup(p.stop)
        self.widget.tv = self.viewer
        self.manager = PlotManager(self.widget)

    def test_selection_produces_items_and_updates_branch_count(self):
        self.manager.selection.add(Selection.from_items([sel()]))
        items = self.manager.items_for_plotting([self.registry['out1']], ['level'], [], True)
        self.assertEqual(['curve/out1/node/level/N1/0'], [x.id for x in items])
        self.assertEqual(1, self.widget.branch_count)

    def test_empty_selection_gives_nothing(self):
        self.assertEqual([], self.manager.items_for_plotting([self.registry['out1']], ['level'], [], True))

    def test_removed_output_is_not_plotted(self):
        self.manager.selection.add(Selection.from_items([sel('gone')]))
        self.assertEqual([], self.manager.items_for_plotting([self.registry['out1']], ['level'], [], True))
