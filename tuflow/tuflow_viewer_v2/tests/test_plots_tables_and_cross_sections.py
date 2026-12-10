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

from tuflow.tuflow_viewer_v2.temporal_controller_widget import temporal_controller

from tuflow.tuflow_viewer_v2.tests._custom_log_handler import custom_log_handler


class TestTablesAndCrossSectionPlots(TuflowViewerTestCase):
    """General tests for plot widgets. Not unit tests, but just some general full integration tests to check
    that the plots are behaving as expected.
    """


    def test_2d_bc_tables(self):
        p = get_dataset_path('EG15_001_bcc_check_R.shp', 'result')
        layer = QgsVectorLayer(str(p), 'EG15_001_bcc_check_R', 'ogr')
        res = BCTablesCheck(p, [layer])

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)  # first plot tab within the plot window (default is time-series)

            # data types
            self.assertEqual(3, len(plot.toolbar.data_types()))
            self.assertEqual(sorted(res.data_types('timeseries')), sorted(plot.toolbar.data_types()))

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['QT']]
            _ = [x.setChecked(True) for x in actions]
            QGIS.iface.setActiveLayer(layer)
            ch = list(layer.getFeatures('"Type" = \'QT\' AND "Source" LIKE \'BC000020:%\''))[0]
            layer.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            data = res.time_series('BC000020', 'QT').to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curves[0].getData())
            close = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(close.all())

    def test_sac_check(self):
        p = get_dataset_path('M03_5m_001_Check2D.gpkg', 'result')
        uri = f'{p}|layername=M03_5m_001_sac_check_R'
        layer = QgsVectorLayer(uri, 'M03_5m_001_sac_check_R', 'ogr')
        res = BCTablesCheck(uri, [layer])

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)

            action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'SA'][0]
            action.setChecked(True)

            plot.toggle_selection_tool(True)
            QGIS.iface.setActiveLayer(layer)
            ch = list(layer.getFeatures('"BC_Name" = \'FC06\''))[0]
            layer.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_dat_cross_sections(self):
        p = get_dataset_path('River_Sections_w_Junctions.dat', 'result')
        res = DATCrossSections(p)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)  # change first tab to section plot
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['xz', 'manning n']]
            _ = [x.setChecked(True) for x in actions]
            lyr = res.map_layers()[0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"Source" = \'DS_2A\''))[0]
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(2, len(curves))

    def test_catch_json_tmp_2(self):
        # this test was to check how many times results were being removed and replotted unnecessarily
        p = get_dataset_path('res.tuflow.json', 'result')
        res = CATCHJson(p)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)

            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0]
            wl_action.setChecked(True)
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            point = [1.15, 1.35]
            marker.setCenter(QgsPointXY(*point))
            plot.draw_tool_updated(marker, new=True)

            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_tuflow_cross_sections(self):
        p = get_dataset_path('1d_xs_EG14_001_L.shp', 'result')
        lyr = QgsVectorLayer(str(p), p.name, 'ogr')
        res = TuflowCrossSections(p, layers=[lyr])

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['xz']]
            _ = [x.setChecked(True) for x in actions]
            lyr = res.map_layers()[0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"Source" = \'..\\\\csv\\\\1d_xs_M14_ds1.csv\''))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([x.id() for x in ch])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_tuflow_cross_sections_unique_csv_x_column_name_flag(self):
        p = get_dataset_path('1d_xs_inlet_classify.shp', 'result')
        lyr = QgsVectorLayer(str(p), p.name, 'ogr')
        res = TuflowCrossSections(p, layers=[lyr])

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['xz']]
            _ = [x.setChecked(True) for x in actions]
            lyr = res.map_layers()[0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"Source" = \'./csv/xs_0165.csv\''))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([x.id() for x in ch])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_tuflow_cross_sections_packed_csv(self):
        p = get_dataset_path('1d_xs_EG14_003_L.shp', 'result')
        lyr = QgsVectorLayer(str(p), p.name, 'ogr')
        res = TuflowCrossSections(p, layers=[lyr])

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            # select a channel and plot bed level, pipes, pits
            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['xz']]
            _ = [x.setChecked(True) for x in actions]
            lyr = res.map_layers()[0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"Column_2" = \'1d_xs_M14_ds1_Z\''))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([x.id() for x in ch])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))
