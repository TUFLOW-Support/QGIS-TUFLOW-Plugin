import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
from osgeo import gdal

from unittest.mock import patch

from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QMenu
from qgis.core import QgsProject, QgsRasterLayer

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_result_to_viewer, TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.fmts import TPC
from tuflow.tuflow_viewer_v2.widgets.plot_window import PlotWindow
from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
from tuflow.tuflow_viewer_v2.temporal_controller_widget import temporal_controller
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.configure_dialog import ConfigureDialog
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.dem_curve_item import DemCurveItem
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.section_dem import BROWNS, DemDialog, raster_layers


def make_dem(directory: Path, name: str, bounds: tuple, offset: float) -> QgsRasterLayer:
    xmin, ymin, xmax, ymax = bounds
    n = 50
    ds = gdal.GetDriverByName('GTiff').Create(str(directory / f'{name}.tif'), n, n, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((xmin - 100, (xmax - xmin + 200) / n, 0, ymax + 100, 0, -(ymax - ymin + 200) / n))
    ds.GetRasterBand(1).WriteArray(np.full((n, n), offset, dtype=np.float32) + np.arange(n, dtype=np.float32))
    ds.FlushCache()
    ds = None
    layer = QgsRasterLayer(str(directory / f'{name}.tif'), name)
    QgsProject.instance().addMapLayer(layer, False)
    return layer


class FakeEvent:
    def __init__(self, vb):
        self.acceptedItem = vb

    def pos(self):
        return QPointF(10, 10)

    def scenePos(self):
        return QPointF(10, 10)

    def screenPos(self):
        return QPointF(10, 10)

    def button(self):
        return 2


def context_menu_texts(plot) -> list[str]:
    vb = plot.plot_graph.getViewBox()
    menus = []
    with patch.object(QMenu, 'popup', lambda self, *a: menus.append(self)):
        vb.raiseContextMenu(FakeEvent(vb))
    return [x.text() for x in menus[0].actions()]


class TestSectionDem(TuflowViewerTestCase):

    def test_dem_follows_long_plot(self):
        res = TPC(get_dataset_path('EG15_001.tpc', 'result'))
        with add_result_to_viewer(res), tempfile.TemporaryDirectory() as tmp:
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)
            self.assertTrue(plot.dem.available())
            texts = context_menu_texts(plot)
            self.assertEqual(texts.index('Customise...') + 1, texts.index('Add DEM to 1D long plot...'))
            self.assertEqual(texts.index('Add DEM to 1D long plot...') + 1, texts.index('Display pits as points'))

            plot.toggle_selection_tool(True)
            for action in plot.toolbar.data_types_menu.actions():
                action.setChecked(action.text() == 'bed level')
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            bounds = lyr.extent()
            dems = [make_dem(Path(tmp), name, (bounds.xMinimum(), bounds.yMinimum(), bounds.xMaximum(), bounds.yMaximum()), off)
                    for name, off in (('dem_a', 10.), ('dem_b', 20.))]
            try:
                self.assertEqual({'dem_a', 'dem_b'}, {x.name() for x in raster_layers()})

                # nothing is added without a long plot, but the choice is kept
                plot.dem.set_dems([x.id() for x in dems], False)
                self.assertEqual([], [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)])

                # adding a long plot adds the DEMs, in shades of brown
                ch = list(lyr.getFeatures('"ID" = \'Pipe10\''))[0]
                lyr.selectByIds([ch.id()])
                items = [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)]
                self.assertEqual(2, len(items))
                self.assertEqual({x.name() for x in dems}, {x.legend_text for x in items})
                self.assertTrue({x.opts['pen'].color().name() for x in items} <= set(BROWNS))
                self.assertEqual(2, len({x.opts['pen'].color().name() for x in items}))
                self.assertFalse(any(x.filled for x in items))
                self.assertTrue(np.isfinite(items[0].yData).any())

                # time steps don't rebuild them
                temporal_controller.setCurrentTime(datetime(1990, 1, 1, 2, 0, 0))
                self.assertEqual(set(map(id, items)),
                                 {id(x) for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)})

                # fill
                plot.dem.set_dems([x.id() for x in dems], True)
                items = [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)]
                self.assertEqual(2, len(items))
                self.assertTrue(all(x.filled for x in items))
                self.assertTrue(all(x.zValue() < -100 for x in items))

                # fill or line per DEM
                plot.dem.set_dems([x.id() for x in dems], {dems[0].id(): True, dems[1].id(): False})
                items = {x.layer_id: x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)}
                self.assertTrue(items[dems[0].id()].filled)
                self.assertFalse(items[dems[1].id()].filled)
                plot.dem.set_dems([x.id() for x in dems], True)
                items = [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)]

                # the customise dialog can style them
                dlg = ConfigureDialog(plot)
                self.assertEqual(2, len([x for x in dlg._curves if isinstance(x, DemCurveItem)]))
                idx = [i for i, x in enumerate(dlg._curves) if isinstance(x, DemCurveItem)][0]
                dlg.curve_combo.setCurrentIndex(idx)
                self.assertFalse(dlg._rows['fill'][1].isHidden())
                self.assertTrue(dlg.points_group.isHidden())
                dlg.colour_button.set_colour(QColor('#00ff00'))
                dlg.apply()
                self.assertEqual('#00ff00', dlg._curves[idx].opts['pen'].color().name())

                # clearing the selection removes them, but they come back with the next selection
                lyr.removeSelection()
                self.assertEqual([], [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)])
                lyr.selectByIds([ch.id()])
                self.assertEqual(2, len([x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)]))

                # unchecking removes them
                plot.dem.set_dems([], False)
                self.assertEqual([], [x for x in plot.plot_graph.items() if isinstance(x, DemCurveItem)])
            finally:
                QgsProject.instance().removeMapLayers([x.id() for x in dems])
                plot_window.close()

    def test_map_output_uses_long_plot_geometry(self):
        res = TPC(get_dataset_path('EG15_001.tpc', 'result'))
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)
            self.assertTrue(plot.long_geom_action.isVisible() or plot.long_geom_action.isVisibleTo(plot.toolbar.selection_action_menu))
            self.assertIn(plot.long_geom_action, plot.toolbar.selection_action_menu.actions())
            self.assertFalse(plot.long_geom_action.isChecked())

            plot.toggle_selection_tool(True)
            for action in plot.toolbar.data_types_menu.actions():
                action.setChecked(action.text() == 'bed level')
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([next(lyr.getFeatures('"ID" = \'Pipe10\'')).id()])
            long_geom = plot.dem.geometries()[0]

            class FakeOutput:
                is_surface = True

            class FakeItem:
                output = FakeOutput()
                geom = [(0., 0.), (1., 1.)]

            with patch.object(type(plot.plot_data), 'populate', lambda *a, **k: iter(())):
                plot.long_geom_action.setChecked(True)
                item = FakeItem()
                plot._update_plot([item], [])
                self.assertEqual(long_geom, item.geom)
                plot.long_geom_action.setChecked(False)
                item = FakeItem()
                plot._update_plot([item], [])
                self.assertEqual([(0., 0.), (1., 1.)], item.geom)

            # a newly selected channel's geometry is used, not the one of the curves it replaces
            plot.long_geom_action.setChecked(True)
            lyr.selectByIds([next(lyr.getFeatures('"ID" = \'Pipe11\'')).id()])
            new_geom = plot.dem.geometries()[0]
            self.assertNotEqual(long_geom, new_geom)
            with patch.object(type(plot.plot_data), 'populate', lambda *a, **k: iter(())):
                item = FakeItem()
                plot._update_plot([item], [])
                self.assertEqual(new_geom, item.geom)
            plot.long_geom_action.setChecked(False)
            self.assertFalse(plot.toolbar.selection_includes_map_outputs())
            self.assertFalse(plot.extract_from_map_outputs())
            plot.long_geom_action.setChecked(True)
            self.assertTrue(plot.extract_from_map_outputs())
            plot_window.close()

    def test_long_plot_geometry_has_no_repeated_vertices(self):
        from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.section_plot_widget import SectionPlotWidget
        geom = [(0., 0.), (1., 1.), (1., 1.), (2., 1.), (2., 1.), (3., 3.)]
        self.assertEqual([(0., 0.), (1., 1.), (2., 1.), (3., 3.)], SectionPlotWidget.dedupe_vertices(geom))
        res = TPC(get_dataset_path('EG15_001.tpc', 'result'))
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)
            geom = plot.long_plot_geom(res.id, ['Pipe10', 'Pipe11'])
            self.assertGreater(len(geom), 2)
            self.assertTrue(all(a != b for a, b in zip(geom, geom[1:])))
            plot_window.close()

    def test_action_hidden_without_1d_results(self):
        plot_window = PlotWindow(get_viewer_instance())
        plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
        plot = plot_window.tabWidget_view1.widget(0)
        self.assertFalse(plot.dem.available())
        self.assertNotIn('Add DEM to 1D long plot...', context_menu_texts(plot))
        self.assertNotIn('Display pits as points', context_menu_texts(plot))
        self.assertFalse(plot.long_geom_action.isVisible())
        plot_window.close()

    def test_dialog_lists_layers_and_reports_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            dem = make_dem(Path(tmp), 'dem_a', (0, 0, 10, 10), 1.)
            try:
                dlg = DemDialog([dem], [dem.id()], {dem.id(): True})
                self.assertEqual([dem.id()], dlg.selected_layer_ids())
                self.assertEqual({dem.id(): True}, dlg.fills())
                checkbox, combo = dlg.rows[dem.id()]
                combo.setCurrentText(DemDialog.LINE)
                self.assertEqual({dem.id(): False}, dlg.fills())
                checkbox.setChecked(False)
                self.assertEqual([], dlg.selected_layer_ids())
            finally:
                QgsProject.instance().removeMapLayers([dem.id()])
