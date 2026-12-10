import json
from datetime import datetime, timezone

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from qgis.core import QgsVectorLayer

from tuflow.tuflow_viewer_v2.fmts import (XMDF, TPC, GPKG1D, GPKG2D, GPKGRL, NCMesh, NCGrid, TuflowCrossSections,
                                          BCTablesCheck, HydTablesCheck, DAT, FMTS, DATCrossSections,
                                          CATCHJson, FVBCTide)
from tuflow.pt.pytuflow import TuflowPath
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_layer_to_qgis, add_layers_to_qgis, TuflowViewerTestCase, add_result_to_viewer


class TestTableAndCrossSectionFmts(TuflowViewerTestCase):


    def test_tuflow_cross_sections(self):
        p = get_dataset_path('1d_xs_EG14_003_L.shp', 'result')

        self.assertTrue(TuflowCrossSections.format_compatible(p))

        lyr = QgsVectorLayer(str(p), '1d_xs_EG14_003_L', 'ogr')
        res = TuflowCrossSections(p, [lyr])
        self.assertEqual('1d_xs_EG14_003_L', res.name)
        self.assertFalse(res._loaded)  # result is lazy loaded, so this should be False at this stage

        res._complete_load()  # loads everything
        self.assertTrue(res._loaded)

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'TuflowCrossSections',
                'id': res.id,
                'fpath': str(p),
                'name': '1d_xs_EG14_003_L',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = TuflowCrossSections.from_json(json_str)
            self.assertFalse(res2._loaded)
            self.assertEqual(1, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_2d_bc_tables_check(self):
        p = get_dataset_path('EG15_001_bcc_check_R.shp', 'result')
        p1 = get_dataset_path('EG15_001_2d_bc_tables_check.csv', 'result')

        self.assertTrue(BCTablesCheck.format_compatible(p))

        layer = QgsVectorLayer(str(p), 'EG15_001_bcc_check_R', 'ogr')
        res = BCTablesCheck(p, [layer])
        self.assertEqual('EG15_001_2d_bc_tables_check', res.name)
        self.assertFalse(res._loaded)

        res._complete_load()
        self.assertTrue(res._loaded)

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'BCTablesCheck',
                'id': res.id,
                'fpath': str(p1),
                'name': 'EG15_001_2d_bc_tables_check',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = BCTablesCheck.from_json(json_str)
            self.assertFalse(res2._loaded)
            self.assertEqual(1, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_2d_bc_tables_check_gpkg_check2d_name(self):
        p = get_dataset_path('M03_5m_001_Check2D.gpkg', 'result')
        p1 = get_dataset_path('M03_5m_001_2d_bc_tables_check.csv', 'result')

        uri = f'{p}|layername=M03_5m_001_bcc_check_R'
        tf_p = TuflowPath(uri)
        csv = BCTablesCheck.bc_tables_csv_from_gis_file(tf_p)

        self.assertEqual(str(p1.resolve()), str(csv.resolve()))

    def test_2d_bc_tables_check_sa(self):
        p = get_dataset_path('EG15_001_sac_check_R.shp', 'result')
        p1 = get_dataset_path('EG15_001_2d_bc_tables_check.csv', 'result')

        self.assertTrue(BCTablesCheck.format_compatible(p))

        layer = QgsVectorLayer(str(p), 'EG15_001_sac_check_R', 'ogr')
        res = BCTablesCheck(p, [layer])
        self.assertEqual('EG15_001_2d_bc_tables_check', res.name)
        self.assertFalse(res._loaded)

        res._complete_load()
        self.assertTrue(res._loaded)

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'BCTablesCheck',
                'id': res.id,
                'fpath': str(p1),
                'name': 'EG15_001_2d_bc_tables_check',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = BCTablesCheck.from_json(json_str)
            self.assertFalse(res2._loaded)
            self.assertEqual(1, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_1d_bc_tables_check(self):
        p = get_dataset_path('EG14_001_1d_bc_check_P.shp', 'result')
        p1 = get_dataset_path('EG14_001_1d_bc_tables_check.csv', 'result')

        self.assertTrue(BCTablesCheck.format_compatible(p))
        self.assertFalse(HydTablesCheck.format_compatible(p))

        layer = QgsVectorLayer(str(p), 'EG14_001_1d_bc_check_P', 'ogr')
        res = BCTablesCheck(p, [layer])
        self.assertEqual('EG14_001_1d_bc_tables_check', res.name)
        self.assertFalse(res._loaded)

        res._complete_load()
        self.assertTrue(res._loaded)

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'BCTablesCheck',
                'id': res.id,
                'fpath': str(p1),
                'name': 'EG14_001_1d_bc_tables_check',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = BCTablesCheck.from_json(json_str)
            self.assertFalse(res2._loaded)
            self.assertEqual(1, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_hyd_tables_check(self):
        p = get_dataset_path('EG14_001_hydprop_check_L.shp', 'result')
        p1 = get_dataset_path('EG14_001_1d_ta_tables_check.csv', 'result')

        self.assertTrue(HydTablesCheck.format_compatible(p))
        self.assertFalse(BCTablesCheck.format_compatible(p))

        layer = QgsVectorLayer(str(p), 'EG14_001_hydprop_check_L', 'ogr')
        res = HydTablesCheck(p, [layer])
        self.assertEqual('EG14_001_1d_ta_tables_check', res.name)
        self.assertFalse(res._loaded)

        res._complete_load()
        self.assertTrue(res._loaded)

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'HydTablesCheck',
                'id': res.id,
                'fpath': str(p1),
                'name': 'EG14_001_1d_ta_tables_check',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = HydTablesCheck.from_json(json_str)
            self.assertFalse(res2._loaded)
            self.assertEqual(1, len(res.map_layers()))
            for lyr in res.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_dat_cross_sections(self):
        p = get_dataset_path('River_Sections_w_Junctions.dat', 'result')

        self.assertTrue(DATCrossSections.format_compatible(p))
        self.assertFalse(DAT.format_compatible(p))

        res = DATCrossSections(p)
        self.assertTrue(res._loaded)
        self.assertEqual(9, len(res.cross_sections))
        self.assertTrue(res.map_layers()[0].isValid())

    def test_dat_cross_sections_via_fm_ts(self):
        pgxy = get_dataset_path('FMT_M01_001.gxy', 'result')
        pdat = get_dataset_path('FMT_M01_001.dat', 'result')
        pzzn = get_dataset_path('FMT_M01_001.zzn', 'result')

        res = FMTS(pzzn, pdat, pgxy)

        xs = DATCrossSections(res.dat.fpath, res.dat, res.gxy)
        self.assertTrue(xs._loaded)
        self.assertEqual(51, len(xs.cross_sections))

        self.assertTrue(xs.map_layers()[0].isValid())

        # all cross-section geometry should be valid
        for f in xs.map_layers()[0].getFeatures():
            self.assertFalse(f.geometry().isEmpty())

    def test_fv_bc_tide(self):
        from tuflow.tuflow_viewer_v2.tvctx_handler import is_fv_bc_tide_nc

        ncp = get_dataset_path('Cudgen_Tide.nc', 'result')
        gisp = get_dataset_path('2d_ns_Cudgen_004_OceanBoundary_L.shp', 'result')

        ns_lyr = QgsVectorLayer(str(gisp), '2d_ns_Cudgen_004_OceanBoundary_L', 'ogr')
        self.assertTrue(ns_lyr.isValid())

        self.assertTrue(is_fv_bc_tide_nc(ns_lyr))
        self.assertTrue(FVBCTide.format_compatible(ncp))

        res = FVBCTide(ncp, gisp, use_local_time=False, layers=[ns_lyr])
        self.assertTrue(res._loaded)
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())
            if lyr.name().endswith('_pts'):
                self.assertTrue(lyr.featureCount() > 0)
