import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from unittest.mock import patch, MagicMock

from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QMenu
from qgis.core import QgsPointXY, QgsGeometry
from qgis.gui import QgsVertexMarker, QgsRubberBand

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests._utils import get_dataset_path, add_result_to_viewer, TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.fmts import XMDF
from tuflow.tuflow_viewer_v2.widgets.plot_window import PlotWindow
from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.configure_dialog import ConfigureDialog
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve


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


def context_menu(plot) -> QMenu:
    vb = plot.plot_graph.getViewBox()
    menus = []
    with patch.object(QMenu, 'popup', lambda self, *a: menus.append(self)):
        vb.raiseContextMenu(FakeEvent(vb))
    return menus[0]


class TestConfigureDialog(TuflowViewerTestCase):

    def _time_series(self):
        plot_window = PlotWindow(get_viewer_instance())
        plot = plot_window.tabWidget_view1.widget(0)
        [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'water level'][0].setChecked(True)
        marker = QgsVertexMarker(QGIS.iface.mapCanvas())
        marker.setColor(QColor('#000000'))
        marker.setCenter(QgsPointXY(1., 1.))
        plot.draw_tool_updated(marker, new=True)
        return plot

    def test_action_is_below_plot_options_in_every_plot(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot_window = PlotWindow(get_viewer_instance())
            for change in (None, 'change_tab_to_section', 'change_tab_to_curtain', 'change_tab_to_profile'):
                if change:
                    getattr(plot_window.tabWidget_view1, change)(checked=True, tab_idx=0)
                plot = plot_window.tabWidget_view1.widget(0)
                texts = [x.text() for x in context_menu(plot).actions()]
                self.assertEqual(texts.index('Plot Options') + 1, texts.index('Customise...'), type(plot).__name__)
                self.assertFalse(plot.configure.action.icon().isNull())

    def test_menu_not_duplicated_after_reopening(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot = PlotWindow(get_viewer_instance()).tabWidget_view1.widget(0)
            context_menu(plot)
            texts = [x.text() for x in context_menu(plot).actions()]
            self.assertEqual(1, texts.count('Customise...'))

    def test_edit_axis_label_and_curve(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot = self._time_series()
            curve = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)][0]
            auto_label = plot.plot_graph.getAxis('left').labelText
            dlg = ConfigureDialog(plot)
            self.assertEqual(auto_label, dlg._axis_edits['left'].placeholderText())

            dlg._axis_edits['left'].setText('My level')
            dlg.label_edit.setText('Pond')
            dlg.style_combo.setCurrentIndex(dlg.style_combo.findText('Dashed'))
            dlg.width_spin.setValue(4.)
            dlg.colour_button.set_colour(QColor('#ff0000'))
            dlg.apply()

            self.assertEqual('My level', plot.plot_graph.getAxis('left').labelText)
            pen = curve.opts['pen']
            self.assertEqual((4., '#ff0000'), (pen.widthF(), pen.color().name()))
            self.assertEqual('#ff0000', curve.tooltip_colour)
            self.assertEqual('Dashed', dlg.style_combo.currentText())
            plot.legend.action.setChecked(True)
            self.assertEqual('Pond', plot.legend.curve_text(curve, False))

            # a plot refresh keeps the custom axis label, and clearing it restores the generated one
            plot.axis_labels.refresh()
            self.assertEqual('My level', plot.plot_graph.getAxis('left').labelText)
            dlg._axis_edits['left'].setText('')
            dlg.label_edit.setText('')
            dlg.apply()
            self.assertEqual(auto_label, plot.plot_graph.getAxis('left').labelText)
            self.assertIsNone(curve.custom_label)

    def test_reset_buttons_restore_automatic(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot = self._time_series()
            curve = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)][0]
            auto_label = plot.plot_graph.getAxis('left').labelText
            original = (curve.opts['pen'].widthF(), curve.opts['pen'].color().name())
            auto_text = plot.legend.curve_text(curve, True)

            dlg = ConfigureDialog(plot)
            dlg._axis_edits['left'].setText('My level')
            dlg.label_edit.setText('Pond')
            dlg.width_spin.setValue(6.)
            dlg.colour_button.set_colour(QColor('#ff0000'))
            dlg.apply()
            self.assertEqual(6., curve.opts['pen'].widthF())

            dlg = ConfigureDialog(plot)  # a new dialog still knows the original style
            dlg.reset_axes()
            dlg.reset_current_curve()
            self.assertEqual(auto_text, dlg.label_edit.text())
            dlg.apply()
            self.assertEqual(auto_label, plot.plot_graph.getAxis('left').labelText)
            self.assertIsNone(curve.custom_label)
            self.assertEqual(original, (curve.opts['pen'].widthF(), curve.opts['pen'].color().name()))

    def test_points_on_lines_are_off_by_default_and_configurable(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot = self._time_series()
            curve = [x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)][0]
            self.assertIsNone(curve.marker_item)
            self.assertFalse(curve.markers()['enabled'])

            dlg = ConfigureDialog(plot)
            self.assertFalse(dlg.points_group.isChecked())
            self.assertFalse(dlg.points_group.isHidden())
            dlg.points_group.setChecked(True)
            dlg.point_marker_combo.setCurrentIndex(dlg.point_marker_combo.findText('Square'))
            dlg.point_size_spin.setValue(12)
            dlg.point_fill_button.set_colour(QColor('#00ff00'))
            dlg.point_outline_button.set_colour(QColor('#0000ff'))
            dlg.apply()

            self.assertTrue(curve.marker_item.isVisible())
            self.assertEqual(len(curve.xData), len(curve.marker_item.data))
            opts = curve.marker_item.opts
            self.assertEqual(('s', 12), (opts['symbol'], opts['size']))
            self.assertEqual('#00ff00', opts['brush'].color().name())
            self.assertEqual('#0000ff', opts['pen'].color().name())

            # the markers follow new line data
            curve.setData(x=curve.xData[:3], y=curve.yData[:3])
            self.assertEqual(3, len(curve.marker_item.data))

            # the legend sample draws the marker
            plot.legend.action.setChecked(True)
            sample = plot.legend._legend.items[0][0]
            painter = MagicMock()
            with patch('tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.polygon.drawSymbol') as draw:
                sample._paint_marker(painter)
            draw.assert_called_once()
            self.assertEqual('s', draw.call_args[0][1])

            dlg = ConfigureDialog(plot)  # reset switches them off again
            dlg.reset_current_curve()
            self.assertFalse(dlg.points_group.isChecked())
            dlg.apply()
            self.assertFalse(curve.markers()['enabled'])
            self.assertFalse(curve.marker_item.isVisible())

    def test_reset_buttons_exist(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            dlg = ConfigureDialog(self._time_series())
            dlg.reset_axes_button.click()
            dlg.reset_curve_button.click()

    def test_curtain_lists_no_curves_to_configure(self):
        with add_result_to_viewer(XMDF(get_dataset_path('run.xmdf', 'result'))):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_curtain(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)
            [x for x in plot.toolbar.data_types_menu.actions() if x.text() == 'max vector velocity'][0].setChecked(True)
            line = QgsRubberBand(QGIS.iface.mapCanvas())
            line.setColor(QColor('#000000'))
            line.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(0.6, 0.5), QgsPointXY(1.6, 1.5)]))
            plot.draw_tool_updated(line, new=True)
            dlg = ConfigureDialog(plot)
            self.assertEqual(0, dlg.curve_combo.count())
            self.assertIn('bottom', dlg._axis_edits)
            dlg.apply()


class TestPolygonStyling(TuflowViewerTestCase):

    def test_pen_and_fill_applied_to_polygons(self):
        import numpy as np
        from unittest.mock import MagicMock
        from qgis.PyQt.QtCore import QPointF
        from qgis.PyQt.QtGui import QPolygonF, QPen
        from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.polygon import Polygons
        from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.configure_dialog import style_kind
        src_item = MagicMock()
        src_item.data_type = 'pipes'
        poly = QPolygonF([QPointF(0, 0), QPointF(1, 0), QPointF(1, 1), QPointF(0, 1)])
        pipes = Polygons([poly], ['ch1'], ['a', 'b'], src_item)
        self.assertEqual('polygon', style_kind(pipes))
        pen = QPen(QColor('#00ff00'))
        ConfigureDialog.apply_pen(pipes, pen)
        pipes.set_fill(__import__('tuflow.pyqtgraph', fromlist=['mkBrush']).mkBrush(QColor('#0000ff')))
        self.assertEqual('#00ff00', pipes.opts['pen'].color().name())
        self.assertEqual('#00ff00', pipes._polygons[0].pen().color().name())
        self.assertEqual('#0000ff', pipes.opts['brush'].color().name())
        self.assertEqual('#0000ff', pipes._polygons[0].brush().color().name())


class TestSectionPitsAndPipes(TuflowViewerTestCase):

    def test_pits_and_pipes_are_configurable(self):
        from datetime import datetime
        from tuflow.tuflow_viewer_v2.fmts import TPC
        from tuflow.tuflow_viewer_v2.temporal_controller_widget import temporal_controller
        res = TPC(get_dataset_path('EG15_001.tpc', 'result'))
        with add_result_to_viewer(res):
            plot_window = PlotWindow(get_viewer_instance())
            plot_window.tabWidget_view1.change_tab_to_section(checked=True, tab_idx=0)
            plot = plot_window.tabWidget_view1.widget(0)
            plot.pits_action.setChecked(True)  # the marker styling is for pits displayed as points
            plot.toggle_selection_tool(True)
            for action in plot.toolbar.data_types_menu.actions():
                if action.text() in ['bed level', 'pipes', 'pits', 'water level']:
                    action.setChecked(True)
            lyr = [x for x in res.map_layers() if 'PLOT_L' in x.name()][0]
            QGIS.iface.setActiveLayer(lyr)
            ch = list(lyr.getFeatures('"ID" = \'Pipe10\''))[0]
            temporal_controller.setCurrentTime(datetime(1990, 1, 1, 1, 0, 0))
            lyr.selectByIds([ch.id()])
            curves = {x.src_item.data_type: x for x in plot.plot_graph.items() if isinstance(x, TuflowViewerCurve)}
            pits, pipes = curves['pits'], curves['pipes']

            dlg = ConfigureDialog(plot)
            idx = [dlg._curves.index(pits), dlg._curves.index(pipes)]
            dlg.curve_combo.setCurrentIndex(idx[0])
            self.assertFalse(dlg.marker_combo.isHidden())
            self.assertTrue(dlg.style_combo.isHidden())
            self.assertTrue(dlg.points_group.isHidden())
            dlg.marker_combo.setCurrentIndex(dlg.marker_combo.findText('Square'))
            dlg.size_spin.setValue(15)
            dlg.fill_button.set_colour(QColor('#00ff00'))
            dlg.colour_button.set_colour(QColor('#0000ff'))
            dlg.width_spin.setValue(3.)
            dlg.label_edit.setText('Manholes')
            dlg.curve_combo.setCurrentIndex(idx[1])
            self.assertTrue(dlg.marker_combo.isHidden())
            dlg.fill_button.set_colour(QColor('#123456'))
            dlg.apply()

            self.assertEqual('s', pits.opts['symbol'])
            self.assertEqual(15, pits.opts['size'])
            self.assertEqual('#00ff00', pits.opts['brush'].color().name())
            self.assertEqual(('#0000ff', 3.), (pits.opts['pen'].color().name(), pits.opts['pen'].widthF()))
            self.assertEqual('Manholes', plot.legend.curve_text(pits, False))
            self.assertEqual('#123456', pipes.opts['brush'].color().name())

            dlg = ConfigureDialog(plot)
            dlg.curve_combo.setCurrentIndex(dlg._curves.index(pits))
            dlg.reset_current_curve()
            dlg.apply()
            self.assertEqual('o', pits.opts['symbol'])
            self.assertEqual(7, pits.opts['size'])
            self.assertEqual('#ff0000', pits.opts['brush'].color().name())
            self.assertIsNone(pits.custom_label)
