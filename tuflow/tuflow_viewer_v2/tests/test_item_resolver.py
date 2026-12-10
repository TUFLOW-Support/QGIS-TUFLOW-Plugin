from unittest import TestCase
from unittest.mock import MagicMock

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.pt.pytuflow import TimeSeries, MapOutput
from tuflow.tuflow_viewer_v2.enums import PlotType, SelectionType, Domain
from tuflow.tuflow_viewer_v2.selection import SelectionItem
from tuflow.tuflow_viewer_v2.plotting.item_resolver import PlotItemResolver
from tuflow.tuflow_viewer_v2.plotting.plot_item_key import PlotItemKey
from tuflow.tuflow_viewer_v2.plotting.plotsourceitem import PlotSourceItem


def make_output(spec, id_, data_types, layer_type='Plot'):
    output = MagicMock(spec=spec)
    output.id = id_
    output.LAYER_TYPE = layer_type
    output.SUPPORTS_NODE_LONG_SECTION = False
    output.data_types.side_effect = lambda key='': data_types.get(key, [])
    return output


def make_selection(id_, domain=Domain.NODE, domain_geom='point', sel_type=SelectionType.SELECTION,
                   is_tv_layer=True, lyrid='lyr1', output_id='out1'):
    return SelectionItem(f'TUFLOW-VIEWER::{id_}::{lyrid}-1', [0., 0.], domain, domain_geom, '', is_tv_layer,
                         sel_type, None, lyrid, id_, output_id if is_tv_layer else None)


class TestPlotItemResolver(TestCase):

    def setUp(self):
        self.registry = {}

    def make_output(self, *args, **kwargs):
        output = make_output(*args, **kwargs)
        self.registry[output.id] = output
        return output

    def resolver(self, plot_type=PlotType.TIMESERIES):
        return PlotItemResolver(
            plot_type, self.registry.get, lambda dtype: (dtype, None)
        )

    def test_selection_produces_item_per_data_type(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level', 'flow']})
        res = self.resolver().resolve([make_selection('N1')], [output], ['level', 'flow', 'other'], [], True)
        self.assertEqual(['curve/out1/node/level/N1/0', 'curve/out1/node/flow/N1/0'], [x.id for x in res.items])
        self.assertEqual(1, res.branch_count)
        self.assertEqual('N1', res.items[0].loc)

    def test_drawn_selection_ignored_for_time_series_output(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level']})
        sel = make_selection('d1', Domain.TWO_D, sel_type=SelectionType.DRAWN, is_tv_layer=False, lyrid=None)
        self.assertEqual([], self.resolver().resolve([sel], [output], ['level'], [], True).items)

    def test_selection_from_other_layer_type_ignored(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level']}, layer_type='Plot')
        other = self.make_output(TimeSeries, 'out2', {}, layer_type='CrossSection')
        res = self.resolver().resolve([make_selection('N1', output_id='out2')], [output], ['level'], [], True)
        self.assertEqual([], res.items)

    def test_map_output_extracted_for_selection_from_plot_layer(self):
        output = self.make_output(MapOutput, 'map1', {'timeseries/line': ['bed level']}, layer_type='Surface')
        other = self.make_output(TimeSeries, 'out2', {}, layer_type='Plot')
        sel = make_selection('PO1', Domain.TWO_D, 'line', output_id='out2')
        self.assertEqual([], self.resolver().resolve([sel], [output], ['bed level'], [], False).items)
        res = self.resolver().resolve([sel], [output], ['bed level'], [], True)
        self.assertEqual(['PO1'], [x.loc for x in res.items])

    def test_selection_ignored_when_output_removed(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level']})
        del self.registry['out1']
        self.assertEqual([], self.resolver().resolve([make_selection('N1')], [output], ['level'], [], True).items)

    def test_map_output_feature_selection_respects_flag(self):
        output = self.make_output(MapOutput, 'map1', {'timeseries/point': ['water level']})
        sel = make_selection('f1', Domain.MAP_OUTPUT, lyrid='lyr1', output_id='map1')
        self.assertEqual([], self.resolver().resolve([sel], [output], ['water level'], [], False).items)
        self.assertEqual(1, len(self.resolver().resolve([sel], [output], ['water level'], [], True).items))

    def test_map_output_feature_selection_already_on_plot_is_retained(self):
        output = self.make_output(MapOutput, 'map1', {'timeseries/point': ['water level']})
        sel = make_selection('f1', Domain.MAP_OUTPUT, lyrid='lyr1', output_id='map1')
        on_plot = self.resolver().resolve([sel], [output], ['water level'], [], True).items
        res = self.resolver().resolve([sel], [output], ['water level'], on_plot, False)
        self.assertEqual([x.id for x in on_plot], [x.id for x in res.items])

    def test_duplicate_ids_are_removed(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level']})
        sels = [make_selection('N1'), make_selection('N1', lyrid='lyr2')]
        res = self.resolver().resolve(sels, [output], ['level'], [], True)
        self.assertEqual(1, len(res.items))

    def test_section_plot_combines_channels_into_one_item(self):
        output = self.make_output(TimeSeries, 'out1', {'section/line': ['bed level']})
        sels = [make_selection('C1', Domain.CHANNEL, 'line'), make_selection('C2', Domain.CHANNEL, 'line')]
        res = self.resolver(PlotType.SECTION).resolve(sels, [output], ['bed level'], [], True)
        self.assertEqual(1, len(res.items))
        self.assertEqual(['C1', 'C2'], res.items[0].loc)
        self.assertEqual('curve/out1/channel/bed level/C1&C2/0', res.items[0].id)

    def test_section_plot_warns_when_channels_on_different_layers(self):
        output = self.make_output(TimeSeries, 'out1', {'section/line': ['bed level']})
        sels = [make_selection('C1', Domain.CHANNEL, 'line'), make_selection('C2', Domain.CHANNEL, 'line', lyrid='lyr2')]
        with self.assertLogs('tuflow_viewer', 'WARNING'):
            self.resolver(PlotType.SECTION).resolve(sels, [output], ['bed level'], [], True)

    def test_non_section_plot_keeps_channels_separate(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/line': ['flow']})
        sels = [make_selection('C1', Domain.CHANNEL, 'line'), make_selection('C2', Domain.CHANNEL, 'line')]
        res = self.resolver().resolve(sels, [output], ['flow'], [], True)
        self.assertEqual(['C1', 'C2'], [x.loc for x in res.items])

    def test_branch_count_follows_items_already_on_plot(self):
        output = self.make_output(TimeSeries, 'out1', {'timeseries/point': ['level']})
        on_plot = PlotSourceItem(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N1'), 'curve', 'out1', 'level', 'N1', 'node', 'point',
                                 True, None, 'selection', False, '')
        on_plot.branch = 2
        res = self.resolver().resolve([make_selection('N1')], [output], ['level'], [on_plot], True)
        self.assertEqual(3, res.branch_count)

    def test_flux_feature_selection_respects_flag_but_drawn_lines_do_not(self):
        output = self.make_output(MapOutput, 'map1', {})
        output.SUPPORTS_FLUX = True
        feature = make_selection('f1', Domain.MAP_OUTPUT, 'line', lyrid='lyr1', output_id='map1')
        drawn = make_selection('d1', Domain.TWO_D, 'line', SelectionType.DRAWN, False, None, None)
        res = self.resolver().resolve([feature, drawn], [output], ['flux'], [], False, True)
        self.assertEqual(['d1'], [x.loc for x in res.items])
        res = self.resolver().resolve([feature, drawn], [output], ['flux'], [], True, True)
        self.assertEqual(['f1', 'd1'], [x.loc for x in res.items])
