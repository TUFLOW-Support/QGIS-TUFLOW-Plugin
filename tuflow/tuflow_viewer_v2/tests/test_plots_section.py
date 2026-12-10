import sys
from datetime import datetime

import numpy as np
try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtGui import QColor
from qgis.core import QgsPointXY, QgsGeometry, QgsVectorLayer
from qgis.gui import QgsVertexMarker, QgsRubberBand

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_result_to_viewer, add_results_to_viewer, TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.fmts import (XMDF, TPC, BCTablesCheck, NCMesh, DAT, FMTS, DATCrossSections, CATCHJson,
                                          NCGrid, GPKG1D, GPKG2D, TuflowCrossSections)
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.time_series_plot_widget import TimeSeriesPlotWidget
from tuflow.tuflow_viewer_v2.widgets.plot_window import PlotWindow
from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.pit_curve_item import PitCurveItem
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.hoverable_scatter_plot import HoverableScatterPlot

from tuflow.tuflow_viewer_v2.temporal_controller_widget import temporal_controller

from tuflow.tuflow_viewer_v2.tests._custom_log_handler import custom_log_handler


class TestSectionPlots(TuflowViewerTestCase):
    """General tests for plot widgets. Not unit tests, but just some general full integration tests to check
    that the plots are behaving as expected.
    """


    def test_section_plot_map_output(self):
        p = get_dataset_path('run.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(10, len(plot.toolbar.data_types()))
            self.assertEqual(res.data_types('section'), plot.toolbar.data_types())

            # result names
            self.assertEqual(['run'], plot.toolbar.result_names())

            # fake a drawn line to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'max water level'][0]
            wl_action.setChecked(True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#000000'))
            line.setFillColor(QColor('#000000'))
            points = [[0.5, 0.5], [1.5, 1.5]]
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in points])
            line.setToGeometry(geom)
            plot.draw_tool_updated(line, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1'],
                             [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve properties
            curve = curves[0]
            src_item = curve.src_item
            self.assertEqual('max water level', src_item.data_type)
            self.assertEqual('#000000', src_item.colour)
            self.assertEqual(points, src_item.geom)
            self.assertEqual('drawn', src_item.sel_type)

            # check the curve data
            data = res.section(points, 'max water level', 0.).to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curve.getData())
            close = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(close.all())

            # clear the drawn item
            plot.clear_drawn_items()
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(0, len(curves))

    def test_section_plot_map_output_nc_mesh(self):
        p = get_dataset_path('fv_res.nc', 'result')
        res = NCMesh(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(3, len(plot.toolbar.data_types()))
            self.assertEqual(res.data_types('section'), plot.toolbar.data_types())

            # result names
            self.assertEqual(['fv_res'], plot.toolbar.result_names())

            # fake a drawn line to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0]
            wl_action.setChecked(True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#000000'))
            line.setFillColor(QColor('#000000'))
            points = [[4.5, 4.5], [0.5, 2.5]]
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in points])
            line.setToGeometry(geom)
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 0, 0, 0))
            plot.draw_tool_updated(line, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1'],
                             [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve properties
            curve = curves[0]
            src_item = curve.src_item
            self.assertEqual('water level', src_item.data_type)
            self.assertEqual('#000000', src_item.colour)
            self.assertEqual(points, src_item.geom)
            self.assertEqual('drawn', src_item.sel_type)

            # check the curve data
            data = res.section(points, 'water level', 0.).to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curve.getData())
            close = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(close.all())

            # clear the drawn item
            plot.clear_drawn_items()
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(0, len(curves))

    def test_section_plot_time_series(self):
        # load TPC
        p = get_dataset_path('EG15_001.tpc', 'result')
        res = TPC(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(6, len(plot.toolbar.data_types()))
            dtypes = [x for x in res.data_types('section') if x != 'node flow regime']
            self.assertEqual(dtypes, plot.toolbar.data_types())

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['bed level', 'pipes', 'pits', 'water level']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'Pipe10\''))[0]
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(4, len(curves))

            # pits are vertical lines from the pipe invert to the pit level by default, and points on request
            self.assertTrue(plot.dem.available())
            pit_curve = [x for x in curves if x.src_item.data_type == 'pits'][0]
            self.assertIsInstance(pit_curve, PitCurveItem)
            bed = res.section('pipe10', ['bed level', 'pits'], 1).iloc[:, -2:].to_numpy(dtype=np.float64)
            bed = bed[np.isfinite(bed).all(axis=1)]
            self.assertGreater(len(bed), 0)
            xs, ys = pit_curve.getData()
            ys = ys.reshape(-1, 3)[:, :2]
            self.assertEqual(len(bed), len(ys))
            self.assertTrue(np.allclose(ys, bed))
            self.assertEqual(PitCurveItem.COLOUR, pit_curve.opts['pen'].color().name())
            plot.pits_action.setChecked(True)
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(4, len(curves))
            self.assertEqual(1, len([x for x in curves if x.src_item.data_type == 'pits']))
            self.assertIsInstance([x for x in curves if x.src_item.data_type == 'pits'][0], HoverableScatterPlot)

            # check the curve data
            bed_curve = [x for x in curves if x.src_item.data_type == 'bed level'][0]
            pit_curve = [x for x in curves if x.src_item.data_type == 'pits'][0]
            pipe_curve = [x for x in curves if x.src_item.data_type == 'pipes'][0]
            wl_curve = [x for x in curves if x.src_item.data_type == 'water level'][0]
            data = res.section('pipe10', ['bed level', 'pipes', 'pits', 'water level'], 1).iloc[:,3:].to_numpy(dtype=np.float64)
            plot_data = np.column_stack(bed_curve.getData())
            plot_data = np.append(plot_data, np.column_stack(pipe_curve.getDataClean())[:,1:], axis=1)
            plot_data = np.append(plot_data, np.column_stack(pit_curve.getData())[:,1:], axis=1)
            plot_data = np.append(plot_data, np.column_stack(wl_curve.getData())[:,1:], axis=1)
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertEqual(plot_data.shape, data.shape)
            self.assertTrue(isclose.all())

            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 2, 0, 0))  # this triggers replotting
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(4, len(curves))
            wl_curve = [x for x in curves if x.src_item.data_type == 'water level'][0]
            plot_data = np.column_stack(wl_curve.getData())
            data = res.section('pipe10', ['water level'], 2).iloc[:, 3:].to_numpy(dtype=np.float64)
            self.assertEqual(plot_data.shape, data.shape)
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(isclose.all())

            # make a new selection and make sure it's updated properly
            ch = list(lyr.getFeatures('"ID" IN (\'Pipe10\', \'Pipe11\')'))
            lyr.selectByIds([x.id() for x in ch])
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            for curve in curves:
                if curve.src_item.data_type == 'water level':
                    self.assertEqual('Pipe10', curve.channel_curves[0].channel_id)

    def test_section_plot_pipes_but_no_pipes_available(self):
        # load TPC
        p = get_dataset_path('EG14_001.tpc', 'result')
        res = TPC(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(6, len(plot.toolbar.data_types()))
            dtypes = [x for x in res.data_types('section') if x != 'node flow regime']
            self.assertEqual(dtypes, plot.toolbar.data_types())

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['bed level', 'pipes']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'ds2\''))[0]
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_gpkg1d_long_plot(self):
        p = get_dataset_path('EG15_001_TS_1D.gpkg', 'result')
        res = GPKG1D(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['pits']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'TS_1D_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" IN (\'Pipe10\', \'Pipe11\') AND format_date("Datetime", \'yyyy-MM-dd HH:mm:ss\') = \'2000-01-01 00:00:00\''))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([x.id() for x in ch])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_gpkg1d_long_name_with_special_characters(self):
        p = get_dataset_path('TS03_HPC_5m_001_HPC_2nd_OWN_GPU_NEW_GPU_2026.4.0-Dev+2026-10-PC_w64_SP_01p+1hr_swmm_ts.gpkg', 'result')
        res = GPKG1D(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['flow']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'swmm_ts_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'FC01.1_R\' AND format_date("Datetime", \'yyyy-MM-dd HH:mm:ss\') = \'2020-01-01 00:00:00\''))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([x.id() for x in ch])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_xmdf_multiple_results_multiple_lines(self):
        p1 = get_dataset_path('EG00_001.xmdf', 'result')
        p2 = get_dataset_path('EG00_001b.xmdf', 'result')
        res1 = XMDF(p1)
        res2 = XMDF(p2, twodm=res1.twodm)
        with add_results_to_viewer([res1, res2]):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # fake a drawn line to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'bed level'][0]
            wl_action.setChecked(True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#5388c9'))
            line.setFillColor(QColor('#5388c9'))
            points = [[293191.1, 6177916.9], [293361.9, 6177941.7]]
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in points])
            line.setToGeometry(geom)
            plot.draw_tool_updated(line, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1'],
                             [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(2, len(curves))
            colours = [curve.src_item.colour for curve in curves]
            self.assertEqual(['#5388c9', '#5388c9'], colours)
            pen_colours = [x.opts['pen'].color().name() for x in curves]
            self.assertEqual(sorted(['#5388c9', '#68aafb']), sorted(pen_colours))

            line2 = QgsRubberBand(QGIS.iface.mapCanvas())
            line2.setColor(QColor('#ffffff'))
            line2.setFillColor(QColor('#ffffff'))
            points2 = [[293230.8, 6178242.4], [293369.7, 6178215.9]]
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in points2])
            line2.setToGeometry(geom)
            plot.draw_tool_updated(line2, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1', 'Item 2'],
                             [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(4, len(curves))

            line1_items = [x for x in curves if x.src_item.geom == points]
            line2_items = [x for x in curves if x.src_item.geom == points2]
            line1_colours = [x.src_item.colour for x in line1_items]
            line2_colours = [x.src_item.colour for x in line2_items]
            self.assertEqual(['#5388c9', '#5388c9'], line1_colours)
            self.assertEqual(['#ffffff', '#ffffff'], line2_colours)
            pen_colours = [x.opts['pen'].color().name() for x in line1_items]
            self.assertEqual(sorted(['#5388c9', '#68aafb']), sorted(pen_colours))

            # deselect the first line in the menu
            actions = [x for x in plot.toolbar.draw_action_menu.actions() if x.text() == 'Item 1']
            actions[0].setChecked(False)

            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(2, len(curves))
            colours = [curve.src_item.colour for curve in curves]
            self.assertEqual(['#ffffff', '#ffffff'], colours)

            actions[0].setChecked(True)
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            line1_items = [x for x in curves if x.src_item.geom == points]
            pen_colours = [x.opts['pen'].color().name() for x in line1_items]
            self.assertEqual(sorted(['#5388c9', '#68aafb']), sorted(pen_colours))

            actions[0].setChecked(False)
            actions[0].setChecked(True)
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            line1_items = [x for x in curves if x.src_item.geom == points]
            pen_colours = [x.opts['pen'].color().name() for x in line1_items]
            self.assertEqual(sorted(['#5388c9', '#68aafb']), sorted(pen_colours))

    def test_fm_section(self):
        pzzn = get_dataset_path('FMT_M01_001.zzn', 'result')
        pdat = get_dataset_path('FMT_M01_001.dat', 'result')
        pgxy = get_dataset_path('FMT_M01_001.gxy', 'result')

        res = FMTS(pzzn, pdat, pgxy)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['bed level', 'water level']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'PLOT_P' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'FC01.08\''))[0]
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(2, len(curves))

    def test_fm_section_without_dat(self):
        pzzn = get_dataset_path('FMT_M01_001.zzn', 'result')
        pgxy = get_dataset_path('FMT_M01_001.gxy', 'result')

        res = FMTS(pzzn, None, pgxy, bypass_dialog=True)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['max water level']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'PLOT_P' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'FC01.08\''))[0]
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))
            self.assertTrue(curves[0].getData()[0].max() > 0)
