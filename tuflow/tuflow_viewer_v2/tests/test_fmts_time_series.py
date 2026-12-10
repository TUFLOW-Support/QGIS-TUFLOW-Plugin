import json
from datetime import datetime, timezone

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from qgis.core import QgsVectorLayer

from tuflow.tuflow_viewer_v2.fmts import (XMDF, TPC, GPKG1D, GPKG2D, GPKGRL, NCMesh, NCGrid, TuflowCrossSections,
                                          BCTablesCheck, HydTablesCheck, DAT, FMTS, DATCrossSections,
                                          CATCHJson, FVBCTide)
from tuflow.pt.pytuflow import TuflowPath
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_layer_to_qgis, add_layers_to_qgis, TuflowViewerTestCase, add_result_to_viewer


class TestTimeSeriesFmts(TuflowViewerTestCase):


    def test_tpc(self):
        p = get_dataset_path('EG15_001.tpc', 'result')

        self.assertTrue(TPC.format_compatible(p))

        res = TPC(p)

        self.assertTrue(res._loaded)
        self.assertEqual(2, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'TPC',
                'id': res.id,
                'fpath': str(p),
                'name': 'EG15_001',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = TPC.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res._loaded)
            self.assertEqual(2, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_gpkg_1d_keeps_reference_time_from_result(self):
        res = GPKG1D(get_dataset_path('TS02_5m_001_swmm_ts.gpkg', 'result'))
        self.assertTrue(res.has_reference_time)
        self.assertEqual(datetime(2020, 1, 1, tzinfo=timezone.utc), res.reference_time)
        self.assertEqual(res.reference_time, res.start_time)

    def test_gpkg_1d_temporal_controller_uses_reference_time(self):
        from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
        res = GPKG1D(get_dataset_path('TS02_5m_001_swmm_ts.gpkg', 'result'))
        with add_result_to_viewer(res):
            temporal = get_viewer_instance().temporal
            self.assertEqual(datetime(2020, 1, 1, tzinfo=timezone.utc), res.reference_time)
            self.assertEqual(res.start_time, temporal.start_time)
            self.assertGreater(temporal.start_time, datetime(2000, 1, 1, tzinfo=timezone.utc))

    def test_gpkg_swmm(self):
        p = get_dataset_path('TS02_5m_001_swmm_ts.gpkg', 'result')

        self.assertTrue(GPKG1D.format_compatible(p))

        res = GPKG1D(p)

        self.assertTrue(res._loaded)
        self.assertEqual(2, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'GPKG1D',
                'id': res.id,
                'fpath': str(p),
                'name': 'TS02_5m_001',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = GPKG1D.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res._loaded)
            self.assertEqual(2, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_gpkg_1d(self):
        p = get_dataset_path('EG15_001_TS_1D.gpkg', 'result')

        self.assertTrue(GPKG1D.format_compatible(p))

        res = GPKG1D(p)

        self.assertTrue(res._loaded)
        self.assertEqual(2, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'GPKG1D',
                'id': res.id,
                'fpath': str(p),
                'name': 'EG15_001',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = GPKG1D.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res._loaded)
            self.assertEqual(2, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_gpkg_2d(self):
        p = get_dataset_path('EG15_001_TS_2D.gpkg', 'result')

        self.assertTrue(GPKG2D.format_compatible(p))

        res = GPKG2D(p)

        self.assertTrue(res._loaded)
        self.assertEqual(3, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'GPKG2D',
                'id': res.id,
                'fpath': str(p),
                'name': 'EG15_001',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = GPKG2D.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res._loaded)
            self.assertEqual(3, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_gpkg_rl(self):
        p = get_dataset_path('EG15_001_TS_RL.gpkg', 'result')

        self.assertTrue(GPKGRL.format_compatible(p))

        res = GPKGRL(p)

        self.assertTrue(res._loaded)
        self.assertEqual(3, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'GPKGRL',
                'id': res.id,
                'fpath': str(p),
                'name': 'EG15_001',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = GPKGRL.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res._loaded)
            self.assertEqual(3, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_fm_ts(self):
        pgxy = get_dataset_path('FMT_M01_001.gxy','result')
        pdat = get_dataset_path('FMT_M01_001.dat', 'result')
        pzzn = get_dataset_path('FMT_M01_001.zzn', 'result')

        self.assertTrue(FMTS.format_compatible(pgxy))

        res = FMTS(pzzn, pdat, pgxy)
        self.assertTrue(res._loaded)

    def test_fm_ts_only_gxy(self):
        pgxy = get_dataset_path('FMT_M01_001.gxy', 'result')

        res = FMTS('', dat='', gxy=pgxy, bypass_dialog=True)
        self.assertTrue(res._loaded)
