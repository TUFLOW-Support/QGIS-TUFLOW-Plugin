from qgis.PyQt.QtCore import Qt
from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase, add_result_to_viewer, get_dataset_path
from tuflow.tuflow_viewer_v2.fmts import XMDF
from tuflow.tuflow_viewer_v2.tvctx_handler import TuflowViewerContextMenuProvider, has_cacheable_output
from tuflow.tuflow_viewer_v2.widgets.load_cache_dialog import (LoadCacheDialog, cache_backend, mark_cached, cached_data_types, cacheable_data_types,
                                                              CHECKED)


class TestLoadCache(TuflowViewerTestCase):

    def test_dialog_warning_and_selection(self):
        dlg = LoadCacheDialog(['depth', 'water level'], 'QGIS')
        self.assertFalse(dlg.warning_label.isHidden())
        self.assertEqual([], dlg.selected())
        dlg.list_widget.item(1).setCheckState(CHECKED)
        self.assertEqual(['water level'], dlg.selected())
        dlg2 = LoadCacheDialog(['depth'], 'NetCDF4')
        self.assertTrue(dlg2.warning_label.isHidden())

    def test_cached_items_disabled(self):
        dlg = LoadCacheDialog(['depth', 'water level'], 'NetCDF4', cached={'depth'})
        item = dlg.list_widget.item(0)
        self.assertEqual('depth (already cached)', item.text())
        self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsEnabled)
        self.assertEqual([], dlg.selected())

    def test_mark_cached(self):
        class O: pass
        o = O()
        mark_cached(o, ['depth'])
        mark_cached(o, ['velocity'])
        self.assertEqual({'depth', 'velocity'}, cached_data_types(o))

    def test_xmdf_load_into_memory(self):
        output = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(output):
            self.assertIsNotNone(cache_backend(output))
            types = cacheable_data_types(output)
            self.assertIn('depth', types)
            self.assertFalse([x for x in types if x.startswith(('max', 'tmax'))])
            output.load_into_memory(['depth'])
            self.assertTrue(output._driver.cache.contains('loaded_in_memory', 'depth'))

    def test_menu_action(self):
        output = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(output):
            layer = output.map_layers()[0]
            self.assertTrue(has_cacheable_output(layer))
            menu = TuflowViewerContextMenuProvider()
            menu.create_menu(layer)
            self.assertIn(menu.load_cache_action, menu.actions())
