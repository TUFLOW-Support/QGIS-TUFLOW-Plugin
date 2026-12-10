import unittest

from tuflow.tuflow_viewer_v2.tests.stubs import qgis_stubs  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.enums import SelectionType
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.overwrite_matcher import find_overwrite_index


class Item:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def fuzzy_match(self, other):
        return other.combo == self.combo


def item(id_='a', geom='g', combo='c', colour='#111', data_type='level', branch=0, branch_count=1,
         sel_type=SelectionType.SELECTION, is_vector=False):
    return Item(id=id_, geom=geom, combo=combo, colour=colour, data_type=data_type, branch=branch,
                branch_count=branch_count, sel_type=sel_type, is_vector=is_vector)


class TestFindOverwriteIndex(unittest.TestCase):
    def test_no_candidates(self):
        self.assertIsNone(find_overwrite_index(item(), [], {}))

    def test_exact_id_and_geom_preferred(self):
        cands = [item('x', combo='c'), item('a', 'g', combo='z')]
        self.assertEqual(1, find_overwrite_index(item('a', 'g', 'c'), cands, {}))

    def test_exact_requires_geom_unless_disabled(self):
        cands = [item('a', 'other', combo='z')]
        src = item('a', 'g', 'c')
        self.assertEqual(0, find_overwrite_index(src, cands, {}))  # falls through to "any"
        cands = [item('x', combo='q'), item('a', 'other', combo='z')]
        self.assertEqual(1, find_overwrite_index(src, cands, {}, match_geom=False))

    def test_exact_can_be_disabled(self):
        cands = [item('x', combo='c'), item('a', combo='z')]
        self.assertEqual(0, find_overwrite_index(item('a', combo='c'), cands, {}, match_exact=False))

    def test_fuzzy_ignores_skipped(self):
        cands = [item('x', combo='c', data_type='pipes'), item('y', combo='c')]
        idx = find_overwrite_index(item('a', combo='c'), cands, {}, skip=lambda x: x.data_type == 'pipes')
        self.assertEqual(1, idx)

    def test_fallback_skips_skipped_items(self):
        cands = [item('x', combo='q', is_vector=True), item('y', combo='r')]
        self.assertEqual(1, find_overwrite_index(item('a', combo='c'), cands, {}, skip=lambda x: x.is_vector))

    def test_fallback_none_when_all_skipped(self):
        cands = [item('x', combo='q', is_vector=True)]
        self.assertIsNone(find_overwrite_index(item('a', combo='c'), cands, {}, skip=lambda x: x.is_vector))

    def test_fallback_keeps_colour_for_same_geometry(self):
        retained = {item('r', 'g1'): '#222'}
        cands = [item('x', combo='q', colour='#111'), item('y', combo='r', colour='#222')]
        self.assertEqual(1, find_overwrite_index(item('a', 'g1', 'c'), cands, retained))

    def test_fallback_avoids_used_colours_for_new_geometry(self):
        retained = {item('r', 'g1'): '#111'}
        cands = [item('x', combo='q', colour='#111'), item('y', combo='r', colour='#222')]
        self.assertEqual(1, find_overwrite_index(item('a', 'g2', 'c'), cands, retained))

    def test_fallback_index_refers_to_candidates_not_filtered_list(self):
        retained = {item('r', 'g1'): '#999'}
        cands = [item('x', combo='q', colour='#999'), item('y', combo='r', colour='#222'), item('z', combo='s', colour='#333')]
        self.assertEqual(1, find_overwrite_index(item('a', 'g2', 'c'), cands, retained))

    def test_drawn_with_nothing_retained_uses_unused_colours(self):
        cands = [item('x', combo='q', colour='#111')]
        self.assertEqual(0, find_overwrite_index(item('a', combo='c', sel_type=SelectionType.DRAWN), cands, {}))

    def test_colour_retention_can_be_disabled(self):
        retained = {item('r', 'g1'): '#111'}
        cands = [item('x', combo='q', colour='#111')]
        self.assertEqual(0, find_overwrite_index(item('a', 'g2', 'c'), cands, retained, retain_colour_by_geom=False))

    def test_branch_aware_picks_by_branch(self):
        cands = [item('a', 'g', 'c', branch=1, branch_count=2, colour='#1'),
                 item('a', 'g', 'c', branch=0, branch_count=2, colour='#1')]
        self.assertEqual(0, find_overwrite_index(item('a', 'g', 'c', branch=1, branch_count=2, colour='#1'), cands, {},
                                                 branch_aware=True))
        self.assertEqual(1, find_overwrite_index(item('a', 'g', 'c', branch=0, branch_count=2, colour='#1'), cands, {},
                                                 branch_aware=True))

    def test_branch_aware_requires_same_colour_for_later_branches(self):
        cands = [item('a', 'g', 'c', branch=0, branch_count=2, colour='#1'),
                 item('a', 'g', 'c', branch=1, branch_count=2, colour='#2')]
        src = item('a', 'g', 'c', branch=1, branch_count=2, colour='#9')
        self.assertIsNone(find_overwrite_index(src, cands, {}, branch_aware=True))


if __name__ == '__main__':
    unittest.main()
