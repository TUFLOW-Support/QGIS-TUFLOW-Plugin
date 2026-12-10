import sys
from datetime import datetime

import numpy as np
try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd
from qgis.PyQt.QtCore import Qt, QSettings, QDateTime, QDate, QTime, QTimeZone
from qgis.PyQt.QtGui import QColor
from qgis.core import QgsWkbTypes, QgsPointXY, QgsGeometry, QgsVectorLayer, QgsFeature, QgsProject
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


class TestTimeSeriesPlots(TuflowViewerTestCase):
    """General tests for plot widgets. Not unit tests, but just some general full integration tests to check
    that the plots are behaving as expected.
    """


    def test_reference_time_change_shifts_datetime_curves(self):
        from datetime import timedelta
        res = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            get_viewer_instance().plot_windows.windows[99] = plot_window
            self.addCleanup(get_viewer_instance().plot_windows.windows.pop, 99, None)
            plot = plot_window.tabWidget_view1.widget(0)
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setCenter(QgsPointXY(1., 1.))
            [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0].setChecked(True)
            plot.draw_tool_updated(marker, new=True)
            plot.as_datetime.setChecked(True)

            curve = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)][0]
            before = np.array(curve.xData, dtype=float)
            old = res.reference_time
            new = old + timedelta(hours=2)
            res.map_layers()[0].setReferenceTime(
                QDateTime(QDate(new.year, new.month, new.day), QTime(new.hour, new.minute, new.second), QTimeZone(0)))
            res._metadata_changed()

            self.assertEqual(new, res.reference_time)
            self.assertTrue(np.allclose(before + 7200., np.array(curve.xData, dtype=float)))

    def test_maximum_single_point(self):
        res = TPC(get_dataset_path('EG15_001.tpc', 'result'))
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)
            tb = plot.toolbar
            self.assertTrue(tb.maximum_capable)
            self.assertEqual(res.data_types('timeseries'), [x.text() for x in tb.maximum_menu.actions()])

            plot.toggle_selection_tool(True)
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            lyr.selectByIds([list(lyr.getFeatures('"ID" = \'Pipe10\''))[0].id()])
            self.assertEqual([], [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)])

            [x for x in tb.maximum_menu.actions() if x.text() == 'flow'][0].setChecked(True)
            tb.maximum_menu.triggered.emit(tb.maximum_menu.actions()[0])
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))
            self.assertTrue(curves[0].src_item.is_maximum)
            self.assertEqual(Qt.PenStyle.NoPen, curves[0].opts['pen'].style())
            plot_window.show()
            self.assertGreater(curves[0].boundingRect().width(), 0)  # so the point can be hovered over
            self.assertEqual('Pipe10 - flow max', plot.legend.curve_text(curves[0], False))
            df = res.maximum('pipe10/channel', 'flow')
            self.assertEqual([df.iloc[0, 1]], list(curves[0].getData()[0]))
            self.assertEqual([df.iloc[0, 0]], list(curves[0].getData()[1]))

    def test_flux_map_output(self):
        p = get_dataset_path('run.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)

            curves = lambda: sorted(x.src_item.data_type for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve))
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            marker.setCenter(QgsPointXY(1., 1.))
            [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0].setChecked(True)
            plot.draw_tool_updated(marker, new=True)
            self.assertEqual(['water level'], curves())

            # the flux button only switches the draw/selection tool, it does not affect what is plotted
            plot.toolbar.flux_btn_action.setChecked(True)
            self.assertEqual('line', plot._geom_type)
            self.assertIs(plot.drawing.tool, plot.drawing._tools['line'])
            self.assertEqual(['water level'], curves())

            plot.toolbar.flux_action.setChecked(True)  # flux data types are not checked by default

            # draw a line - drawn lines do not need 'extract from map outputs'
            self.assertFalse(plot.toolbar.selection_includes_map_outputs())
            line_geom = [[0., 0.], [1., 0.]]
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#111111'))
            line.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*x) for x in line_geom]), None)
            plot.draw_tool_updated(line, new=True, markers=[])
            self.assertEqual(['flux', 'water level'], curves())
            flux_curve = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve) and x.src_item.data_type == 'flux'][0]
            expected = res.flux({'line': [tuple(x) for x in line_geom]})
            self.assertTrue(np.allclose(expected.iloc[:, 0].to_numpy(), flux_curve.getData()[1], equal_nan=True))

            self.assertIs(plot.exporter.export_animation_action, plot.exporter.export_menu.actions()[-1])

            # the draw menu lists the points and lines, and unchecking the line removes the flux results
            menu = plot.toolbar.draw_action_menu
            self.assertEqual(['Clear', 'Item 1', 'Line 1'], [x.text() for x in menu.actions() if not x.isSeparator()])
            line_action = [x for x in menu.drawn_item_actions() if x.text() == 'Line 1'][0]
            line_action.setChecked(False)
            self.assertEqual(['water level'], curves())
            line_action.setChecked(True)
            self.assertEqual(['flux', 'water level'], curves())

            # an edited line that is toggled off in the draw menu stays off
            line_action.setChecked(False)
            plot.draw_tool_updated(line, new=False, markers=[])
            self.assertEqual(['water level'], curves())
            line_action.setChecked(True)

            # the draw and selection tools are mutually exclusive
            plot.toolbar.selection_action.setChecked(True)
            plot.selection_tool._apply(True)
            plot.toolbar.draw_action.setChecked(True)
            self.assertFalse(plot.toolbar.selection_action.isChecked())
            self.assertTrue(plot.drawing.tool.active)
            plot.toolbar.selection_action.setChecked(True)
            plot.selection_tool._apply(True)
            self.assertFalse(plot.drawing.tool.active)
            self.assertIsNone(plot.drawing.tool.previous_map_tool)
            plot.toolbar.draw_action.setChecked(True)
            plot.selection_tool._apply(True)
            self.assertFalse(plot.toolbar.draw_action.isChecked())
            plot.selection_tool._on_toggled(True)  # the button is restored if the map tool change unchecked it
            self.assertTrue(plot.toolbar.selection_action.isChecked())
            plot.toolbar.selection_action.setChecked(False)
            plot.selection_tool._apply(False)

            # toggling the flux button while drawing swaps the active draw tool
            plot.toolbar.draw_action.setChecked(True)
            self.assertTrue(plot.drawing._tools['line'].active)
            plot.toolbar.flux_btn_action.setChecked(False)
            self.assertFalse(plot.drawing._tools['line'].active)
            self.assertTrue(plot.drawing._tools['marker'].active)
            self.assertTrue(plot.toolbar.draw_action.isChecked())
            plot.toolbar.draw_action.setChecked(False)

            # lines already in the plot window are listed in the draw menu whatever the state of the flux button
            plot.drawing.on_menu_updated()
            self.assertEqual(['Clear', 'Item 1', 'Line 1'], [x.text() for x in menu.actions() if not x.isSeparator()])
            # a line added to the plot window (e.g. drawn in the section plot) is also listed
            other = QgsRubberBand(QGIS.iface.mapCanvas())
            other.setColor(QColor('#222222'))
            other.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(0., 1.), QgsPointXY(1., 1.)]), None)
            plot.plot_window.add_drawn_item(other, [])
            self.assertEqual(['Clear', 'Item 1', 'Line 1', 'Line 2'], [x.text() for x in menu.actions() if not x.isSeparator()])
            plot.plot_window.remove_drawn_item(other)
            self.assertEqual(['Clear', 'Item 1', 'Line 1'], [x.text() for x in menu.actions() if not x.isSeparator()])
            plot.toolbar.flux_btn_action.setChecked(True)

            # toggling the button off does not change the plot
            plot.toolbar.flux_btn_action.setChecked(False)
            self.assertEqual('marker', plot._geom_type)
            self.assertEqual(['flux', 'water level'], curves())

            # checking/unchecking the flux data types adds/removes the flux results whatever the button state
            plot.toolbar.flux_integral_action.trigger()
            self.assertEqual(['flux', 'flux integral', 'water level'], curves())
            plot.toolbar.flux_action.trigger()
            plot.toolbar.flux_integral_action.trigger()
            self.assertEqual(['water level'], curves())
            plot.toolbar.flux_action.trigger()
            self.assertEqual(['flux', 'water level'], curves())

    def test_copy_and_export_drawn_items_with_points_and_lines(self):
        res = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(res):
            plot = PlotWindow(get_viewer_instance()).tabWidget_view1.widget(0)
            draw = plot.drawing
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            marker.setCenter(QgsPointXY(1., 1.))
            plot.draw_tool_updated(marker, new=True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#111111'))
            line.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(0., 0.), QgsPointXY(1., 0.)]), None)
            plot.plot_window.add_drawn_item(line, [])
            self.assertFalse(plot.toolbar.flux_btn_action.isChecked())  # the plot is currently in point mode

            lyrs = draw._convert_drawn_items_to_vector_layers()
            self.assertEqual(['Point', 'LineString'], [QgsWkbTypes.displayString(x.wkbType()) for x in lyrs])
            self.assertEqual([1, 1], [x.featureCount() for x in lyrs])
            self.assertEqual(['_points', '_lines'], [x.name().rsplit('_drawn_items', 1)[1] for x in lyrs])
            self.assertEqual(1, len(draw._convert_drawn_items_to_vector_layers(['line'])))

            # removing the point leaves the line, which is exportable even though the plot is in point mode
            plot.plot_window.remove_drawn_item(marker)
            lyrs = draw._convert_drawn_items_to_vector_layers()
            self.assertEqual(['LineString'], [QgsWkbTypes.displayString(x.wkbType()) for x in lyrs])
            self.assertTrue(lyrs[0].name().endswith('_drawn_items'))

    def test_flux_button_auto_checked_by_first_flux_data_type(self):
        res = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(res):
            tb = PlotWindow(get_viewer_instance()).tabWidget_view1.widget(0).toolbar
            self.assertFalse(tb.flux_btn_action.isChecked())

            tb.flux_action.trigger()  # first flux type with no other tool active
            self.assertTrue(tb.flux_btn_action.isChecked())

            # the user can turn the tool off, and another type does not turn it back on
            tb.flux_btn_action.setChecked(False)
            tb.flux_integral_action.trigger()
            self.assertFalse(tb.flux_btn_action.isChecked())

            # unchecking every type resets this, so the next one turns the tool on again
            tb.flux_action.trigger()
            tb.flux_integral_action.trigger()
            self.assertFalse(tb.selected_flux_data_types())
            tb.flux_action.trigger()
            self.assertTrue(tb.flux_btn_action.isChecked())

            # not turned on if another tool is active
            tb.flux_btn_action.setChecked(False)
            tb.flux_action.trigger()
            tb.selection_action.setChecked(True)
            tb.flux_action.trigger()
            self.assertFalse(tb.flux_btn_action.isChecked())

    def test_flux_tool_ignores_point_selection_until_toggled_off(self):
        res = XMDF(get_dataset_path('run.xmdf', 'result'))
        with add_result_to_viewer(res):
            plot = PlotWindow(get_viewer_instance()).tabWidget_view1.widget(0)
            plot.toggle_selection_tool(True)
            plot.toolbar.extract_map_outputs_action.setChecked(True)
            [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0].setChecked(True)
            lyr = QgsVectorLayer('Point', 'pts', 'memory')
            feat = QgsFeature()
            feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(1., 1.)))
            lyr.dataProvider().addFeatures([feat])
            QgsProject.instance().addMapLayer(lyr)
            try:
                QGIS.iface.setActiveLayer(lyr)
                n_curves = lambda: len([x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)])
                plot.toolbar.flux_btn_action.setChecked(True)
                lyr.selectByIds([lyr.allFeatureIds()[0]])
                self.assertEqual(0, n_curves())  # the flux tool only accepts lines
                plot.toolbar.flux_btn_action.setChecked(False)
                self.assertEqual(1, n_curves())
            finally:
                QgsProject.instance().removeMapLayer(lyr.id())

    def test_time_series_plot_map_output(self):
        # load XMDF result
        p = get_dataset_path('run.xmdf', 'result')
        res = XMDF(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)  # first plot tab within the plot window (default is time-series)

            # data types
            self.assertEqual(4, len(plot.toolbar.data_types()))
            self.assertEqual(res.data_types('timeseries'), plot.toolbar.data_types())

            # result names
            self.assertEqual(['run'], plot.toolbar.result_names())

            # fake a drawn point to get the plot to populate
            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0]
            wl_action.setChecked(True)
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            point = [1., 1.]
            marker.setCenter(QgsPointXY(*point))
            plot.draw_tool_updated(marker, new=True)

            # check the drawn menu item has been updated
            self.assertEqual(['Clear', 'Item 1'], [x.text() for x in plot.toolbar.draw_action_menu.actions() if not x.isSeparator()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve properties
            curve = curves[0]
            src_item = curve.src_item
            self.assertEqual('water level', src_item.data_type)
            self.assertEqual('#000000', src_item.colour)
            self.assertEqual(point, src_item.geom)
            self.assertEqual('drawn', src_item.sel_type)

            # check the curve data
            data = res.time_series(point, 'water level').reset_index().to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curve.getData())
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(isclose.all())

            # check the axis labels
            self.assertEqual('Time (h)', plot.plot_graph.getAxis('bottom').labelText)
            self.assertEqual('h (m)', plot.plot_graph.getAxis('left').labelText)

    def test_time_series_plot_time_series(self):
        # load TPC
        p = get_dataset_path('EG15_001.tpc', 'result')
        res = TPC(p)
        with add_result_to_viewer(res):  # context manager so results and layers are unloaded after test
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)  # first plot tab within the plot window (default is time-series)

            # data types
            self.assertEqual(9, len(plot.toolbar.data_types()))
            self.assertEqual(res.data_types('timeseries'), plot.toolbar.data_types())

            # select a channel and flow result
            plot.toggle_selection_tool(True)
            q_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'flow'][0]
            q_action.setChecked(True)
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'Pipe10\''))[0]
            lyr.selectByIds([ch.id()])

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve properties
            curve = curves[0]
            src_item = curve.src_item
            self.assertEqual('flow', src_item.data_type)
            self.assertEqual('selection', src_item.sel_type)

            # check the curve data
            data = res.time_series('pipe10', 'flow').reset_index().to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curve.getData())
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(isclose.all())

            # make another selection just to make sure it's updated properly
            ch = list(lyr.getFeatures('"ID" = \'Pipe1\''))[0]
            lyr.selectByIds([ch.id()])
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))
            data = res.time_series('pipe1', 'flow').reset_index().to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curves[0].getData())
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(isclose.all())

            # check flow regime
            r_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'channel flow regime'][0]
            r_action.setChecked(True)
            plot.update_plot()
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(2, len(curves), "Flow regime test failed")

    def test_nc_grid_time_series(self):
        p = get_dataset_path('small_model_001.nc', 'result')
        res = NCGrid(p, layer_names=['water_level'])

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

    def test_gpkg_flow_regime(self):
        p = get_dataset_path('EG15_001_TS_1D.gpkg', 'result')
        res = GPKG1D(p)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)

            plot.toggle_selection_tool(True)
            actions = [x for x in plot.toolbar.data_types_menu.actions() if x.text() in ['channel flow regime']]
            _ = [x.setChecked(True) for x in actions]
            lyr = [x for x in res.map_layers() if 'TS_1D_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'Pipe6\''))[0]
            lyr.selectByIds([ch.id()])

            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

    def test_time_series_multiple(self):
        p1 = get_dataset_path('EG15_001_TS_1D.gpkg', 'result')
        p2 = get_dataset_path('EG15_001_TS_2D.gpkg', 'result')
        res1 = GPKG1D(p1)
        res2 = GPKG2D(p2)
        with add_results_to_viewer([res1, res2]):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)  # first plot tab within the plot window (default is time-series)

            plot.toggle_selection_tool(True)
            q_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'flow'][0]
            q_action.setChecked(True)
            lyr = [x for x in res1.map_layers() if '1D_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'Pipe10\''))[0]
            with custom_log_handler.catch_with_filter(['Location "Pipe10/channel" not found in the output or a valid location filter - removing.']):
                lyr.selectByIds([ch.id()])
                self.assertEqual(0, custom_log_handler.msg_count)

    def test_dat_time_series(self):
        p = get_dataset_path('small_model_001_h.dat', 'result')
        res = DAT(p)

        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot = plot_window.tabWidget_view1.widget(0)  # first plot tab within the plot window (default is time-series)

            wl_action = [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0]
            wl_action.setChecked(True)
            marker = QgsVertexMarker(QGIS.iface.mapCanvas())
            marker.setColor(QColor('#000000'))
            point = [1., 1.]
            marker.setCenter(QgsPointXY(*point))
            plot.draw_tool_updated(marker, new=True)

            # check the curve has been added to the plot
            curves = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
            self.assertEqual(1, len(curves))

            # check the curve data
            data = res.time_series(point, 'water level').reset_index().to_numpy(dtype=np.float64)
            plot_data = np.column_stack(curves[0].getData())
            isclose = np.isclose(data, plot_data, equal_nan=True)
            self.assertTrue(isclose.all())
