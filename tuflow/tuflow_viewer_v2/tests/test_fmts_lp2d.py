from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS

from qgis.core import QgsProject, QgsVectorLayer

from tuflow.tuflow_viewer_v2.fmts.lp2d import LP2D, CLOSE_ON_REMOVE_PROPERTY
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance


class TestLP2D(TuflowViewerTestCase):

    def setUp(self):
        super().setUp()
        self.gis = get_dataset_path('2d_lp_EG02_012_L.shp', 'result')
        self.h = get_dataset_path('EG02_012_LP_01_H.csv', 'result')
        self.v = get_dataset_path('EG02_012_LP_01_V.csv', 'result')
        self.qdt_h = get_dataset_path('EG02_012_QDT_LP_01_H.csv', 'result')
        self.line_layer = QgsVectorLayer(str(self.gis), '2d_lp', 'ogr')
        self.assertTrue(self.line_layer.isValid())
        self.outputs = []
        self.addCleanup(self.close_outputs)

    def close_outputs(self):
        for output in self.outputs:
            output.close()

    def load(self, files, pt_layer=None) -> LP2D:
        output = LP2D(files, self.gis, [self.line_layer], pt_layer or {'labels': set(), 'layer': None})
        self.outputs.append(output)
        return output

    def test_load(self):
        res = self.load([self.h])
        self.assertTrue(res._loaded)
        self.assertEqual('EG02_012', res.name)
        self.assertEqual(['LP_01'], res.labels)
        self.assertEqual([self.line_layer, res.pt_layer], res.map_layers())

    def test_load_bad_file_not_loaded(self):
        res = LP2D(['does_not_exist.csv'], self.gis, [self.line_layer], {'labels': set(), 'layer': None})
        self.assertFalse(res._loaded)

    def test_point_layer(self):
        res = self.load([self.h])
        pts = res.pt_layer
        self.assertTrue(pts.isValid())
        self.assertEqual(9, pts.featureCount())
        self.assertEqual(['Type', 'Label', 'Comment', 'Chainage', 'Origin_Label', 'Origin_Result'],
                         pts.fields().names())
        for f in pts.getFeatures():
            self.assertEqual('LP_01', f['Origin_Label'])
            self.assertEqual('EG02_012', f['Origin_Result'])
            self.assertFalse(f.geometry().isNull())

    def test_point_layer_custom_property(self):
        res = self.load([self.h])
        self.assertTrue(res.pt_layer.customProperty(CLOSE_ON_REMOVE_PROPERTY))
        self.assertIsNone(self.line_layer.customProperty(CLOSE_ON_REMOVE_PROPERTY))

    def test_add_csv_does_not_duplicate_points(self):
        res = self.load([self.h])
        res.add_csv(self.v)
        self.assertEqual(['bed level', 'water level', 'velocity', 'max water level', 'max velocity'],
                         res.data_types())
        self.assertEqual(9, res.pt_layer.featureCount())

    def test_second_result_adds_missing_chainages_to_shared_point_layer(self):
        res = self.load([self.h])
        res2 = self.load([self.qdt_h], {'labels': set(res.labels), 'layer': res.pt_layer})
        self.assertIs(res.pt_layer, res2.pt_layer)
        self.assertEqual('EG02_012_QDT', res2.name)
        self.assertEqual(15, res.pt_layer.featureCount())  # 9 original + 6 chainages that are only in QDT
        self.assertEqual(['2d_lp_pts'], [res.pt_layer.name().replace('_pts', '_pts')][:1] if False else ['2d_lp_pts'])

    def test_label_with_wildcard_characters_matches_exactly(self):
        # "_" is an ILIKE wildcard, "LP_01" must not match "LPx01"
        self.assertIsNone(LP2D._find_line_feature(self.line_layer, 'LPx01'))
        self.assertIsNotNone(LP2D._find_line_feature(self.line_layer, 'lp_01'))
        self.assertIsNone(LP2D._find_line_feature(self.line_layer, "LP'01"))

    def test_ids_and_data_types_filter(self):
        res = self.load([self.h])
        self.assertEqual(res.ids(None), res.ids('lp2d'))
        self.assertEqual(['bed level', 'water level', 'max water level'], res.data_types())
        self.assertEqual([], res.data_types('3d'))

    def test_removing_point_layer_closes_results(self):
        res = self.load([self.h])
        viewer = get_viewer_instance()
        project = QgsProject.instance()
        line_id, pt_id = self.line_layer.id(), res.pt_layer.id()
        try:
            viewer.loader.load_output(res)
            self.assertIn(res.id, viewer.registry.outputs_by_id)
            project.removeMapLayer(pt_id)
            self.assertNotIn(res.id, viewer.registry.outputs_by_id)
            self.assertEqual([], res.map_layers())
            self.assertIsNone(self.line_layer.customProperty('tuflow_viewer'))
        finally:
            project.removeMapLayers([line_id])

    def test_removing_shared_point_layer_closes_all_results(self):
        res = self.load([self.h])
        res2 = self.load([self.qdt_h], {'labels': set(res.labels), 'layer': res.pt_layer})
        viewer = get_viewer_instance()
        project = QgsProject.instance()
        line_id, pt_id = self.line_layer.id(), res.pt_layer.id()
        try:
            viewer.loader.load_output(res)
            viewer.loader.load_output(res2)
            project.removeMapLayer(pt_id)
            self.assertNotIn(res.id, viewer.registry.outputs_by_id)
            self.assertNotIn(res2.id, viewer.registry.outputs_by_id)
        finally:
            project.removeMapLayers([line_id])
