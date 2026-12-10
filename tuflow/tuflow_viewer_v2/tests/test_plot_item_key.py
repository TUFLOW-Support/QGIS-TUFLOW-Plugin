from copy import deepcopy
from unittest import TestCase

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.plotting.plot_item_key import PlotItemKey
from tuflow.tuflow_viewer_v2.plotting.plotsourceitem import PlotSourceItem


def make_item(key):
    return PlotSourceItem(key, 'curve', 'out1', 'level', list(key.loc), 'node', [0., 0.], True, None, 'selection',
                          False, '')


class TestPlotItemKey(TestCase):

    def test_str(self):
        key = PlotItemKey.create('curve', 'out1', 'channel', 'bed level', ['C1', 'C2'])
        self.assertEqual('curve/out1/channel/bed level/C1&C2/0', str(key))

    def test_separators_in_location_are_escaped(self):
        a = PlotItemKey.create('curve', 'out1', 'node', 'level', 'a/b')
        b = PlotItemKey.create('curve', 'out1', 'node', 'level', ['a', 'b'])
        c = PlotItemKey.create('curve', 'out1', 'node', 'level', 'a&b')
        self.assertEqual(4, len({str(a), str(b), str(c), str(PlotItemKey.create('curve', 'out1', 'node', 'level', 'a%2Fb'))}))
        self.assertEqual('curve/out1/node/level/a%2Fb/0', str(a))

    def test_branch_changes_id_but_not_equality(self):
        item = make_item(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N1'))
        other = deepcopy(item)
        other.branch = 2
        self.assertEqual('curve/out1/node/level/N1/2', other.id)
        self.assertEqual(item, other)
        self.assertEqual(2, other.branch)
        self.assertEqual('curve/out1/node/level/N1/0', item.id)

    def test_branch_keeps_location(self):
        a = make_item(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N1'))
        b = make_item(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N2'))
        a.branch = b.branch = 0
        self.assertNotEqual(a, b)
        self.assertNotEqual(a.id, b.id)

    def test_fuzzy_match_ignores_location_and_case(self):
        a = make_item(PlotItemKey.create('curve', 'out1', 'node', 'Level', 'N1'))
        b = make_item(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N2'))
        c = make_item(PlotItemKey.create('curve', 'out1', 'node', 'flow', 'N2'))
        self.assertTrue(a.fuzzy_match(b))
        self.assertFalse(a.fuzzy_match(c))

    def test_vector_suffix(self):
        from dataclasses import replace
        item = make_item(PlotItemKey.create('curve', 'out1', 'node', 'level', 'N1'))
        vec = deepcopy(item)
        vec.key = replace(vec.key, suffix='.vector')
        self.assertTrue(vec.is_vector)
        self.assertFalse(item.is_vector)
        self.assertEqual(item, vec)
        self.assertTrue(vec.id.endswith('.vector'))
