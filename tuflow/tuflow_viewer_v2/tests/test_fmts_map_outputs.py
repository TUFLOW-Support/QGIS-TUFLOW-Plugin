import json
from datetime import datetime, timezone

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from qgis.core import QgsVectorLayer

from tuflow.tuflow_viewer_v2.fmts import (XMDF, TPC, GPKG1D, GPKG2D, GPKGRL, NCMesh, NCGrid, TuflowCrossSections,
                                          BCTablesCheck, HydTablesCheck, DAT, FMTS, DATCrossSections,
                                          CATCHJson, FVBCTide)
from tuflow.pt.pytuflow import TuflowPath
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_layer_to_qgis, add_layers_to_qgis, TuflowViewerTestCase, add_result_to_viewer


class TestMapOutputFmts(TuflowViewerTestCase):


    def test_xmdf(self):
        p = get_dataset_path('run.xmdf', 'result')
        dat_sup = get_dataset_path('small_model_001.ALL.sup', 'result')

        self.assertTrue(XMDF.format_compatible(p))
        self.assertFalse(XMDF.format_compatible(dat_sup))

        res = XMDF(p)

        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'XMDF',
                'id': res.id,
                'fpath': str(p),
                'name': 'run',
                '2dm': str(p.with_suffix('.2dm')),
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layer_to_qgis(res.map_layers()[0]):  # loading from json requires the layer to be in the project
            res2 = XMDF.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res2.map_layers()[0].isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_xmdf_time_shifted(self):
        from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
        p = get_dataset_path('xmdf_time_shifted/EG00_001.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):
            get_viewer_instance().temporal.recalculate(get_viewer_instance().registry.outputs_by_id)
            self.assertEqual(datetime(1990, 1, 1, tzinfo=timezone.utc), res.reference_time)

    def test_xmdf_user_reference_time_survives_project_reload(self):
        from datetime import timedelta
        from qgis.PyQt.QtCore import QDateTime, QDate, QTime, QTimeZone
        from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
        res = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(res):
            new = res.reference_time + timedelta(hours=5)
            layer = res.map_layers()[0]
            layer.setReferenceTime(
                QDateTime(QDate(new.year, new.month, new.day), QTime(new.hour, new.minute, new.second), QTimeZone(0)))
            res._metadata_changed()  # the user edited the reference time in the layer properties
            self.assertEqual(new, res.reference_time)

            # simulate reloading the workspace: a new output is created from the layers that are saved in the project
            json_str = res.to_json()
            outputs = get_viewer_instance().registry.outputs_by_id
            outputs.pop(res.id)
            res.close()
            res2 = XMDF.from_json(json_str)
            self.addCleanup(res2.close)
            self.assertEqual([layer], res2.map_layers())
            self.assertEqual(new, res2.reference_time)
            self.assertEqual(new, layer.temporalProperties().referenceTime().toPyDateTime().replace(tzinfo=timezone.utc))

            outputs[res2.id] = res2
            get_viewer_instance().temporal.recalculate(outputs)
            self.assertEqual(new, res2.reference_time)  # the workspace must not reset it
            outputs.pop(res2.id)

    def test_2dm(self):
        p = get_dataset_path('run.2dm', 'result')
        self.assertTrue(XMDF.format_compatible(p))

        res = XMDF(p)

        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'XMDF',
                'id': res.id,
                'fpath': str(p),
                'name': 'run',
                '2dm': str(p.with_suffix('.2dm')),
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layer_to_qgis(res.map_layers()[0]):  # loading from json requires the layer to be in the project
            res2 = XMDF.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res2.map_layers()[0].isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_nc_mesh(self):
        p = get_dataset_path('fv_res.nc', 'result')
        xmdf = get_dataset_path('run.xmdf', 'result')
        ncgrid = get_dataset_path('small_model_001.nc', 'result')

        self.assertTrue(NCMesh.format_compatible(p))
        self.assertFalse(NCMesh.format_compatible(xmdf))
        self.assertFalse(NCMesh.format_compatible(ncgrid))

        res = NCMesh(p)

        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'NCMesh',
                'id': res.id,
                'fpath': str(p),
                'name': 'fv_res',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layer_to_qgis(res.map_layers()[0]):  # loading from json requires the layer to be in the project
            res2 = NCMesh.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res2.map_layers()[0].isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_nc_grid(self):
        p = get_dataset_path('small_model_001.nc', 'result')

        self.assertTrue(NCGrid.format_compatible(p))

        res = NCGrid(p, layer_names=['water_level'])
        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'NCGrid',
                'id': res.id,
                'fpath': str(p),
                'name': 'small_model_001_nc',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layer_to_qgis(res.map_layers()[0]):  # loading from json requires the layer to be in the project
            res2 = NCGrid.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res2.map_layers()[0].isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_dat(self):
        p = get_dataset_path('small_model_001_h.dat', 'result')
        sup = get_dataset_path('small_model_001.ALL.sup', 'result')

        self.assertTrue(DAT.format_compatible(p))
        self.assertTrue(DAT.format_compatible(sup))

        res = DAT(p)
        res_sup = DAT(sup)

        self.assertTrue(res._loaded)
        self.assertTrue(res.map_layers()[0].isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'DAT',
                'id': res.id,
                'fpath': str(p),
                'name': 'small_model_001',
                '2dm': str(res.twodm),
                'dats': [str(p)],
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layer_to_qgis(res.map_layers()[0]):  # loading from json requires the layer to be in the project
            res2 = DAT.from_json(json_str)
            self.assertTrue(res2._loaded)
            self.assertTrue(res2.map_layers()[0].isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_catch_json(self):
        p = get_dataset_path('res.tuflow.json', 'result')

        self.assertTrue(CATCHJson.format_compatible(p))

        res = CATCHJson(p)
        self.assertEqual(3, len(res.map_layers()))
        for lyr in res.map_layers():
            self.assertTrue(lyr.isValid())

        json_str = res.to_json()
        json_exp = json.dumps(
            {
                'class': 'CATCHJson',
                'id': res.id,
                'fpath': str(p),
                'name': 'res',
                'alias': 'res',
                'lyrids': [x.id() for x in res.map_layers()],
                'duplicated': [],
                'copied_files': {},
            }
        )
        self.assertEqual(json_exp, json_str)

        with add_layers_to_qgis(res.map_layers()):  # loading from json requires the layer to be in the project
            res2 = CATCHJson.from_json(json_str)
            for lyr in res2.map_layers():
                self.assertTrue(lyr.isValid())
            self.assertTrue(res.id, res2.id)
            self.assertEqual(res.map_layers(), res2.map_layers())

    def test_nc_mesh_variable_bed_level(self):
        p1 = get_dataset_path('FMA2_SED_001.nc', 'result')
        res = NCMesh(p1)
        data_types = res.data_types('timeseries')
        self.assertIn('dynamic bed level', data_types)
        self.assertEqual(10, len(data_types))
        self.assertNotIn('', data_types)
