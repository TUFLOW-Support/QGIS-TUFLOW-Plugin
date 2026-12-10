from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import numpy as np

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import map_feedback as mf
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import qgis_hooks as qh
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import exporter as ex
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve

P = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget'


class TestMapFeedback(TestCase):

    def setUp(self):
        for name in ('_create_hover_marker', '_create_hover_rubber_band'):
            p = patch.object(mf.MapFeedback, name, return_value=MagicMock())
            p.start()
            self.addCleanup(p.stop)
        p = patch(f'{P}.map_feedback.CursorTrackerManager')
        p.start()
        self.addCleanup(p.stop)
        self.fb = mf.MapFeedback()

    def test_point_shows_marker_only(self):
        self.fb.update_static_feedback([1., 2.])
        self.fb._hover_marker.show.assert_called_once()
        self.fb._hover_rubber_band.hide.assert_called_once()
        self.fb._hover_rubber_band.show.assert_not_called()

    def test_line_shows_rubber_band_only(self):
        self.fb.update_static_feedback([[0., 0.], [1., 1.]])
        self.fb._hover_rubber_band.setToGeometry.assert_called_once()
        self.fb._hover_rubber_band.show.assert_called_once()
        self.fb._hover_marker.hide.assert_called_once()

    def test_none_hides_both(self):
        self.fb.update_static_feedback(None)
        self.fb._hover_marker.hide.assert_called_once()
        self.fb._hover_rubber_band.hide.assert_called_once()

    def test_marker_centre(self):
        self.fb.update_hover_marker_geometry([3., 4.])
        p = self.fb._hover_marker.setCenter.call_args[0][0]
        self.assertEqual((3., 4.), (p.x(), p.y()))

    def test_hide_hover_after_teardown_is_safe(self):
        self.fb.teardown()
        self.fb.hide_hover()
        self.fb.cursor_tracker.clear.assert_called_once()

    def test_cursor_tracking_delegates(self):
        self.fb.update_cursor_tracking(None)
        self.fb.cursor_tracker.update.assert_called_once_with(None)


class TestQgisHooks(TestCase):

    def setUp(self):
        self.canvas = MagicMock()
        self.iface = MagicMock()
        self.iface.mapCanvas.return_value = self.canvas
        self.iface.activeLayer.return_value = None
        for target in (f'{P}.qgis_hooks.iface', 'qgis.utils.iface'):
            p = patch(target, self.iface)
            p.start()
            self.addCleanup(p.stop)
        self.widget = MagicMock()
        self.hooks = qh.QgisHooks(self.widget)

    def vector_layer(self):
        lyr = MagicMock()
        lyr.type.return_value = qh.QgsMapLayer.VectorLayer
        return lyr

    def test_connects_canvas_signals(self):
        self.canvas.currentLayerChanged.connect.assert_called_once_with(self.hooks.on_current_layer_changed)
        self.canvas.temporalRangeChanged.connect.assert_called_once_with(self.widget.qgis_time_changed)

    def test_tracks_vector_layer_and_swaps(self):
        a, b = self.vector_layer(), self.vector_layer()
        self.hooks.on_current_layer_changed(a)
        a.selectionChanged.connect.assert_called_once()
        self.hooks.on_current_layer_changed(b)
        a.selectionChanged.disconnect.assert_called_once()
        self.assertIs(b, self.hooks.current_layer)

    def test_non_vector_layer_clears_current(self):
        self.hooks.on_current_layer_changed(self.vector_layer())
        raster = MagicMock()
        raster.type.return_value = 'raster'
        self.hooks.on_current_layer_changed(raster)
        self.assertIsNone(self.hooks.current_layer)

    def test_selection_is_reemitted(self):
        self.hooks._on_selection_changed([1], [2], False)
        self.widget.selection_changed.emit.assert_called_once_with([1], [2], False)

    def test_teardown_survives_deleted_layer(self):
        lyr = self.vector_layer()
        self.hooks.on_current_layer_changed(lyr)
        lyr.selectionChanged.disconnect.side_effect = RuntimeError
        self.hooks.teardown()
        self.assertIsNone(self.hooks.current_layer)

    def test_current_time_default_without_valid_range(self):
        self.canvas.temporalRange.return_value.begin.return_value.isValid.return_value = False
        self.assertEqual(datetime(1990, 1, 1, tzinfo=timezone.utc), qh.qgis_current_time())

    def test_current_time_is_made_timezone_aware(self):
        r = self.canvas.temporalRange.return_value
        r.begin.return_value.isValid.return_value = True
        r.begin.return_value.toPyDateTime.return_value = datetime(2020, 1, 2)
        self.assertEqual(datetime(2020, 1, 2, tzinfo=timezone.utc), qh.qgis_current_time())

    def test_time_range_end_default(self):
        self.canvas.temporalRange.return_value.end.return_value.isValid.return_value = False
        self.assertEqual(datetime(1990, 1, 1, tzinfo=timezone.utc), qh.qgis_time_range_end())

    def test_get_plot_layer_matches_geometry_suffix(self):
        output = MagicMock()
        output.__class__ = qh.INFO
        line, point = MagicMock(), MagicMock()
        for lyr, name in ((line, 'x_PLOT_L'), (point, 'x_PLOT_P')):
            lyr.storageType.return_value = 'Memory storage'
            lyr.name.return_value = name
        output.map_layers.return_value = [point, line]
        tv = MagicMock()
        tv.registry.output.return_value = output
        self.assertIs(line, qh.get_plot_layer(tv, 'o', 'Line'))
        self.assertIs(point, qh.get_plot_layer(tv, 'o', 'Point'))

    def test_get_plot_layer_none_for_non_info_output(self):
        tv = MagicMock()
        tv.registry.output.return_value = MagicMock()
        self.assertIsNone(qh.get_plot_layer(tv, 'o', 'Line'))
        self.assertIsNone(qh.get_channel_feature(tv, 'o', 'C1'))


def curve(data, visible=True, label='out/level'):
    c = MagicMock()
    c.__class__ = TuflowViewerCurve
    c.isVisible.return_value = visible
    c.export_data.return_value = np.array(data, dtype=float).reshape(-1, 2) if len(data) else np.empty((0, 2))
    c.src_item.export_label.return_value = label
    return c


class TestPlotExporter(TestCase):

    def setUp(self):
        for name in ('QMenu', 'QAction'):
            p = patch(f'{P}.exporter.{name}')
            p.start()
            self.addCleanup(p.stop)
        self.widget = MagicMock()
        self.context_menu = MagicMock()
        self.exporter = ex.PlotExporter(self.widget, self.context_menu)

    def test_registers_context_menu_group(self):
        self.context_menu.add_group.assert_called_once_with('export', insert_before=[])
        self.assertEqual(2, self.context_menu.add_action.call_count)

    def test_plot_data_combines_visible_curves(self):
        self.widget.plot_graph.items.return_value = [
            curve([[0, 1], [1, 2]], label='a'), curve([[0, 5], [1, 6]], visible=False, label='b'), object()
        ]
        df = self.exporter.plot_data()
        self.assertEqual([('a', 'x'), ('a', 'y')], list(df.columns))
        self.assertEqual(2, len(df))

    def test_plot_data_skips_empty_curves(self):
        self.widget.plot_graph.items.return_value = [curve([])]
        self.assertTrue(self.exporter.plot_data().empty)

    def test_copy_with_no_data_warns(self):
        self.widget.plot_graph.items.return_value = []
        with self.assertLogs('tuflow_viewer', 'WARNING'):
            self.exporter.copy_data_to_clipboard()

    def test_export_csv_writes_file_and_remembers_folder(self):
        self.widget.plot_graph.items.return_value = [curve([[0, 1], [1, 2]])]
        with TemporaryDirectory() as d:
            f = str(Path(d) / 'out.csv')
            with patch(f'{P}.exporter.QFileDialog.getSaveFileName', return_value=(f, '')), \
                    patch(f'{P}.exporter.QSettings') as settings:
                self.exporter.export_data_to_csv()
                settings.return_value.setValue.assert_called_once_with('tuflow_viewer/export_data_location', d)
            self.assertTrue(Path(f).exists())

    def test_export_csv_cancelled_writes_nothing(self):
        self.widget.plot_graph.items.return_value = [curve([[0, 1]])]
        with patch(f'{P}.exporter.QFileDialog.getSaveFileName', return_value=('', '')), \
                patch(f'{P}.exporter.QSettings') as settings:
            self.exporter.export_data_to_csv()
            settings.return_value.setValue.assert_not_called()
