import json
from datetime import datetime, timezone
from unittest.mock import patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from tuflow.tuflow_viewer_v2.fmts.ptm_nc import PTM
from tuflow.tuflow_viewer_v2.tests._utils import (get_dataset_path, add_layer_to_qgis, add_result_to_viewer,
                                                  TuflowViewerTestCase)
from tuflow.tuflow_viewer_v2.tvctx_handler import TuflowViewerContextMenuProvider, is_ptm_layer


class TestPTM(TuflowViewerTestCase):

    def setUp(self):
        super().setUp()
        self.path = get_dataset_path('PT_000_ptm.nc', 'result')
        self.res = PTM(self.path)
        self.addCleanup(self.res.close)

    def show_time(self, idx: int):
        with patch.object(type(self.res.services.temporal), 'qgis_current_time',
                          return_value=self.res.times('absolute')[idx]):
            self.res._time_changed()

    def test_format_compatible(self):
        self.assertTrue(PTM.format_compatible(self.path))
        self.assertFalse(PTM.format_compatible(get_dataset_path('run.xmdf', 'result')))

    def test_times_and_reference_time(self):
        self.assertEqual(datetime(1990, 1, 1, tzinfo=timezone.utc), self.res.reference_time)
        self.assertTrue(self.res.has_reference_time)
        times = self.res.times('absolute')
        self.assertEqual(192, len(times))
        self.assertEqual(datetime(2011, 5, 1, tzinfo=timezone.utc), times[0])
        self.assertEqual(186960., self.res.times()[0])
        self.assertEqual(times[0], self.res.start_time)
        self.assertEqual(times[-1], self.res.end_time)
        with self.assertRaises(Exception):
            self.res.times('bad')

    def test_layer_fields(self):
        lyr = self.res.map_layers()[0]
        self.assertTrue(lyr.isValid())
        self.assertEqual(['id', 'stat', 'groupID', 'uvw_x', 'uvw_y', 'uvw_z', 'depth', 'water_depth',
                          'uvw_water_x', 'uvw_water_y', 'uvw_water_z'], [f.name() for f in lyr.fields()])

    def test_read_data_at_time(self):
        data = self.res.read_data_at_time(10)
        self.assertEqual(72, len(data['x']))
        self.assertEqual(72, len(data['stat']))
        self.assertIn('uvw_z', data)
        self.assertIsNone(self.res.read_data_at_time(-1))
        self.assertIsNone(self.res.read_data_at_time(192))

    def test_only_active_particles_are_shown(self):
        lyr = self.res.map_layers()[0]
        self.show_time(0)
        self.assertEqual(0, lyr.featureCount())  # all particles are inactive (stat < 0) at the first time
        self.show_time(10)
        self.assertEqual(72, lyr.featureCount())
        feat = next(lyr.getFeatures())
        self.assertEqual(0, feat['id'])
        self.assertEqual(1, feat['stat'])
        self.assertTrue(feat.geometry().constGet().is3D())

    def test_json_round_trip_reuses_layer(self):
        lyr = self.res.map_layers()[0]
        d = json.loads(self.res.to_json())
        self.assertEqual('PTM', d['class'])
        with add_layer_to_qgis(lyr):
            res2 = PTM.from_json(self.res.to_json())
            self.addCleanup(res2.close)
            self.assertEqual([lyr], res2.map_layers())
            self.assertEqual(self.res.id, res2.id)

    def test_close_is_repeatable(self):
        self.res.close()
        self.res.close()
        self.assertIsNone(self.res.nc)

    def test_load_into_memory(self):
        expected = self.res.read_data_at_time(10)
        names = self.res.get_all_variable_names()
        self.res.load_into_memory()
        self.assertTrue(self.res.is_cached)
        self.assertIsNone(self.res.nc)  # file is released
        actual = self.res.read_data_at_time(10)
        self.assertEqual(expected.keys(), actual.keys())
        for key in expected:
            self.assertTrue((expected[key] == actual[key]).all(), key)
        self.assertEqual(names, self.res.get_all_variable_names())
        self.show_time(10)
        self.assertEqual(72, self.res.map_layers()[0].featureCount())
        self.res.load_into_memory()  # already loaded
        self.res.close()
        self.assertFalse(self.res.is_cached)

    def test_context_menu_action(self):
        with add_result_to_viewer(self.res):
            layer = self.res.map_layers()[0]
            self.assertTrue(is_ptm_layer(layer))
            menu = TuflowViewerContextMenuProvider()
            menu.create_menu(layer)
            self.assertIn(menu.load_cache_ptm_action, menu.actions())
            self.assertTrue(menu.load_cache_ptm_action.isEnabled())
            with patch('qgis.utils.iface') as iface:
                iface.activeLayer.return_value = layer
                menu.load_and_cache_ptm_results()
            self.assertTrue(self.res.is_cached)
            menu.create_menu(layer)
            self.assertFalse(menu.load_cache_ptm_action.isEnabled())
