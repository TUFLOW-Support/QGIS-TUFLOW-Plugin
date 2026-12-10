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


class TestProfileAndCurtainPlots(TuflowViewerTestCase):
    """General tests for plot widgets. Not unit tests, but just some general full integration tests to check
    that the plots are behaving as expected.
    """


    def test_profile_plot_xmdf(self):
        p = get_dataset_path('run.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_profile(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(4, len(plot.toolbar.data_types()))

            # result names
            self.assertEqual(['run'], plot.toolbar.result_names())

            # fake a drawn line to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'velocity'][0]
            wl_action.setChecked(True)
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            point = [0.85, 0.9]
            marker.setCenter(QgsPointXY(*point))
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 0, 5, 0))
            plot.draw_tool_updated(marker, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1'],
                             [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve properties
            curve = curves[0]
            src_item = curve.src_item
            self.assertEqual('velocity', src_item.data_type)
            self.assertEqual('#000000', src_item.colour)
            self.assertEqual(point, src_item.geom)
            self.assertEqual('drawn', src_item.sel_type)

            # check the curve data
            data = res.profile(point, 'velocity', 0.).to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curve.getData())[:,[1, 0]]
            close = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(close.all())

            # clear the drawn item
            plot.clear_drawn_items()
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(0, len(curves))

    def test_curtain_plot_nc(self):
        p = get_dataset_path('fv_res.nc', 'result')
        res = NCMesh(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_curtain(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            # data types
            self.assertEqual(1, len(plot.toolbar.data_types()))

            # result names
            self.assertEqual(['fv_res'], plot.toolbar.result_names())

            # fake a drawn line to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'velocity'][0]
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
            self.assertEqual('velocity', src_item.data_type)
            self.assertEqual('#000000', src_item.colour)
            self.assertEqual(points, src_item.geom)
            self.assertEqual('drawn', src_item.sel_type)

            # check the curve data
            data = res.curtain(points, 'velocity', 0.)
            data.columns = ['x', 'y', 'velocity', 'velocity_local']
            data = data.join(pd.DataFrame(data['velocity'].tolist(), columns=['vel_x', 'vel_y']))
            data['velocity'] = (data['vel_x'] ** 2 + data['vel_y'] ** 2) ** 0.5
            data = data[['x', 'y', 'velocity']].to_numpy()
            plot_data = np.column_stack(curve.getData())
            close = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(close.all())

            # clear the drawn item
            plot.clear_drawn_items()
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(0, len(curves))

    def test_curtain_plot_xmdf(self):
        p = get_dataset_path('run.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_curtain(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)

            vel_max_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'max vector velocity'][0]
            vel_max_action.setChecked(True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#000000'))
            line.setFillColor(QColor('#000000'))
            points = [[0.6, 0.5], [1.6, 1.5]]
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in points])
            line.setToGeometry(geom)
            plot.draw_tool_updated(line, new=True)

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))
