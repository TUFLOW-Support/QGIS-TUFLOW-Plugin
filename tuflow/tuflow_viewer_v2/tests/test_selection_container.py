from qgis.core import QgsVectorLayer, QgsGeometry
from qgis.gui import QgsVertexMarker
from qgis.PyQt.QtGui import QColor

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.selection import Selection, DrawnSelection, SelectionItem
from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
from tuflow.tuflow_viewer_v2.fmts.time_series_mixin import TimeSeriesMixin
from tuflow.tuflow_viewer_v2.fmts.tfxs import TuflowCrossSections


class Output(TimeSeriesMixin):
    id = 'out1'


class CrossSectionOutput(TuflowCrossSections):
    id = 'out1'



class TestSelectionContainer(TuflowViewerTestCase):

    def test_add_iter(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1])
        self.assertTrue(bool(sel))
        item1 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test1::{lyr.id()}-{f1.id()}',
            geom=Selection.geom_extract(f1.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test1'
        )
        test_item = [item for item in sel][0]
        self.assertEqual(item1, test_item)

        sel += Selection(lyr, [f2])
        self.assertTrue(bool(sel))
        item2 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test2::{lyr.id()}-{f2.id()}',
            geom=Selection.geom_extract(f2.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test2'
        )
        self.assertEqual([item1, item2], [item for item in sel])

    def test_map_output_location_id_field_priority(self):
        from qgis.core import QgsFeature, QgsPointXY
        lyr = QgsVectorLayer('Point?field=NAME:string&field=label:string&field=Id:int', 'pts', 'memory')
        rows = [('n1', 'l1', 0), ('n2', 'l2', None), ('n3', '', None), ('', '', None)]
        feats = []
        for i, (name, label, id_) in enumerate(rows):
            f = QgsFeature(lyr.fields())
            f.setAttributes([name, label, id_])
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(i, i)))
            feats.append(f)
        lyr.dataProvider().addFeatures(feats)
        feats = list(lyr.getFeatures())

        locations = [item.location for item in Selection(lyr, feats)]
        self.assertEqual(['pts-0', 'pts-l2', 'pts-n3', f'pts-{feats[3].id()}'], locations)

    def test_clear(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1, f2])
        self.assertTrue(bool(sel))
        sel.clear()
        self.assertFalse(bool(sel))

    def test_pop(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1, f2])
        item = sel.pop()
        item2 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test2::{lyr.id()}-{f2.id()}',
            geom=Selection.geom_extract(f2.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test2'
        )
        self.assertEqual(item2, item)

    def test_pop_by_lyrid(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1, f2])
        item = sel.pop(lyrid=lyr.id())
        item2 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test2::{lyr.id()}-{f2.id()}',
            geom=Selection.geom_extract(f2.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test2'
        )
        self.assertEqual(item2, item)

    def test_pop_by_selection_type(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1, f2])
        item = sel.pop(sel_type='selection')
        item2 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test2::{lyr.id()}-{f2.id()}',
            geom=Selection.geom_extract(f2.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test2'
        )
        self.assertEqual(item2, item)

    def test_pop_by_id(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        sel = Selection(lyr, [f1, f2])
        item = sel.pop(id_key=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test1::{lyr.id()}-{f1.id()}')
        item1 = SelectionItem(
            id=f'TUFLOW-VIEWER::LINE_FROM_ORIGIN-test1::{lyr.id()}-{f1.id()}',
            geom=Selection.geom_extract(f1.geometry()),
            domain='mapoutput',
            domain_geom='line',
            chan_type='',
            is_tv_layer=False,
            sel_type='selection',
            colour=None,
            lyrid=lyr.id(),
            location='LINE_FROM_ORIGIN-test1'
        )
        self.assertEqual(item1, item)

    def test_drawn_selection_pop(self):
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        feats = list(lyr.getFeatures())
        f1, f2 = feats

        marker = QgsVertexMarker(QGIS.iface.mapCanvas())
        marker.setColor(QColor('#000000'))
        sel = DrawnSelection(map_item=marker)
        item = list(sel)[0]
        sel += Selection(lyr, [f1, f2])

        drawn_item = sel.pop(sel_type='drawn')
        self.assertEqual(item, drawn_item)

    def test_geom_extract(self):
        point = QgsGeometry.fromWkt('POINT(1 2)')
        multi_point = QgsGeometry.fromWkt('MULTIPOINT((1 2),(3 4))')
        line = QgsGeometry.fromWkt('LINESTRING(1 2,3 4)')
        multi_line = QgsGeometry.fromWkt('MULTILINESTRING((1 2,3 4),(5 6,7 8))')
        polygon = QgsGeometry.fromWkt('POLYGON((1 2,3 4,5 6,1 2))')
        multi_polygon = QgsGeometry.fromWkt('MULTIPOLYGON(((1 2,3 4,5 6,1 2)),((7 8,9 10,11 12,7 8)))')

        self.assertEqual([1., 2.], Selection.geom_extract(point))
        self.assertEqual([1., 2.], Selection.geom_extract(multi_point))
        self.assertEqual([[1., 2.], [3., 4.]], Selection.geom_extract(line))
        self.assertEqual([[1., 2.], [3., 4.]], Selection.geom_extract(multi_line))
        self.assertEqual([[1., 2.], [3., 4.], [5., 6.], [1., 2.]], Selection.geom_extract(polygon))
        self.assertEqual([[1., 2.], [3., 4.], [5., 6.], [1., 2.]], Selection.geom_extract(multi_polygon))

    def test_plot_layer(self):
        plot_gpkg = get_dataset_path('EG15_001_PLOT.gpkg', 'result')
        plot_lyr = QgsVectorLayer(f'{plot_gpkg}|layername=EG15_001_PLOT_L', 'EG15_001_PLOT_L', 'ogr')
        plot_lyr.setCustomProperty('tuflow_viewer', '00001')
        get_viewer_instance().registry.outputs_by_id['00001'] = Output()
        feats = list(plot_lyr.getFeatures())

        sel = Selection(plot_lyr, feats[:2], get_viewer_instance().registry.output)
        item = sel.pop()

        self.assertTrue(item.is_tv_layer)
        self.assertEqual('channel', item.domain)

    def test_plot_layer_swmm(self):
        plot_gpkg = get_dataset_path('TS02_5m_001_swmm_ts.gpkg', 'result')
        plot_lyr = QgsVectorLayer(f'{plot_gpkg}|layername=TS02_5m_001_swmm_ts_L', 'TS02_5m_001_swmm_ts_L', 'ogr')
        plot_lyr.setCustomProperty('tuflow_viewer', '00001')
        get_viewer_instance().registry.outputs_by_id['00001'] = Output()
        feats = list(plot_lyr.getFeatures())

        sel = Selection(plot_lyr, feats[:2], get_viewer_instance().registry.output)
        item = sel.pop()

        self.assertTrue(item.is_tv_layer)
        self.assertEqual('channel', item.domain)

    def test_tuflow_cross_section(self):
        p = get_dataset_path('1d_xs_EG14_003_L.shp', 'result')
        lyr = QgsVectorLayer(str(p), '1d_xs_EG14_003_L', 'ogr')

        lyr.setCustomProperty('tuflow_viewer', '00001')
        output = CrossSectionOutput.__new__(CrossSectionOutput)
        get_viewer_instance().registry.outputs_by_id['00001'] = output

        feat = list(lyr.getFeatures('"Column_1" = \'1d_xs_M14_ds1\''))[0]
        sel = Selection(lyr, [feat], get_viewer_instance().registry.output)
        item = sel.pop()
        self.assertEqual(r'..\csv\xsdb.csv:1d_xs_M14_ds1', item.id.split('::', 2)[1])

        p = get_dataset_path('1d_xs_EG14_001_L.shp', 'result')
        lyr = QgsVectorLayer(str(p), '1d_xs_EG14_001_L', 'ogr')
        lyr.setCustomProperty('tuflow_viewer', '00001')

        feat = [x for x in lyr.getFeatures() if x['Source'] == '..\\csv\\1d_xs_M14_ds1.csv'][0]
        sel = Selection(lyr, [feat], get_viewer_instance().registry.output)
        item = sel.pop()
        self.assertEqual(r'..\csv\1d_xs_M14_ds1.csv:1d_xs_M14_ds1', item.id.split('::', 2)[1])


class TestSelectionIntegrity(TuflowViewerTestCase):
    """Behaviour of the Selection collection."""

    def setUp(self):
        super().setUp()
        p = get_dataset_path('LINE_FROM_ORIGIN.gpkg', 'vector layer')
        self.lyr = QgsVectorLayer(str(p), 'LINE_FROM_ORIGIN', 'ogr')
        self.f1, self.f2 = list(self.lyr.getFeatures())

    def test_pop_removes_item(self):
        sel = Selection(self.lyr, [self.f1, self.f2])
        self.assertEqual(2, len(sel))
        sel.pop()
        self.assertEqual(1, len(sel))
        sel.pop()
        self.assertFalse(sel)
        self.assertEqual([], sel.ids)

    def test_add_same_selection_twice_does_not_duplicate_ids(self):
        sel = Selection(self.lyr, [self.f1]) + Selection(self.lyr, [self.f1, self.f2])
        self.assertEqual(2, len(sel.ids))
        self.assertEqual(2, len(list(sel)))

    def test_add_selection_item_keeps_existing_items(self):
        sel = Selection(self.lyr, [self.f1])
        item = list(Selection(self.lyr, [self.f2]))[0]
        sel = sel + item
        self.assertEqual(2, len(sel))

    def test_remove_returns_all_matching(self):
        sel = Selection(self.lyr, [self.f1, self.f2])
        removed = sel.remove(lyrid=self.lyr.id())
        self.assertEqual(2, len(removed))
        self.assertFalse(sel)

    def test_add_in_place(self):
        sel = Selection()
        sel.add(Selection(self.lyr, [self.f1]))
        sel.add(list(Selection(self.lyr, [self.f2]))[0])
        self.assertEqual(2, len(sel))

    def test_location_without_prefix_parsing(self):
        item = list(Selection(self.lyr, [self.f1]))[0]
        self.assertEqual('LINE_FROM_ORIGIN-test1', item.plot_location)  # not a viewer layer: layer name + label
        self.assertTrue(item.id.startswith('TUFLOW-VIEWER::'))

    def test_drawn_items_of_same_colour_removed_by_identity(self):
        from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_manager import PlotManager
        from qgis.core import QgsPointXY
        from qgis.utils import iface
        from unittest.mock import MagicMock
        widget = MagicMock()
        widget._geom_type = 'marker'
        manager = PlotManager(widget)
        markers = []
        for x in (1., 2.):
            m = QgsVertexMarker(iface.mapCanvas())
            m.setCenter(QgsPointXY(x, 0.))
            m.setColor(QColor('#ff0000'))
            markers.append(m)
            manager.add_drawn_item(m)
        removed = manager.remove_drawn_item(markers[0])
        self.assertEqual([1., 0.], removed.geom)
        remaining = list(manager.selection)
        self.assertEqual(1, len(remaining))
        self.assertEqual([2., 0.], remaining[0].geom)
        manager.teardown()
