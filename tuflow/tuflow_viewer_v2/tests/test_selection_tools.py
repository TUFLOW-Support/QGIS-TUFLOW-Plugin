from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.selection_tool import SelectionTool
from tuflow.tuflow_viewer_v2.map_tools.selection_tool import SelectionMapTool


class FakeAction:
    def __init__(self):
        self.checked = False

    def setChecked(self, v):
        self.checked = v

    def isChecked(self):
        return self.checked


def make_widget(map_tool):
    w = MagicMock()
    action = FakeAction()
    w.toolbar.selection_action = action
    w.toolbar.selection_active.side_effect = action.isChecked
    w.tv.selection_map_tool = map_tool
    return w


class TestSelectionTool(TestCase):

    def setUp(self):
        self.map_tool = MagicMock()
        self.widget = make_widget(self.map_tool)
        self.tool = SelectionTool(self.widget)

    def test_active_reads_toolbar(self):
        self.assertFalse(self.tool.active)
        self.widget.toolbar.selection_action.setChecked(True)
        self.assertTrue(self.tool.active)

    def test_toggle_on_starts_map_tool_once(self):
        self.tool.toggle(True)
        self.tool.toggle(True)
        self.map_tool.start.assert_called_once()
        self.assertTrue(self.tool.active)

    def test_toggle_off_finishes_map_tool_once(self):
        self.tool.toggle(True)
        self.tool.toggle(False)
        self.tool.toggle(False)
        self.map_tool.finish.assert_called_once()
        self.assertFalse(self.tool.active)

    def test_toolbar_signal_starts_and_stops(self):
        self.tool._on_toggled(True)
        self.map_tool.start.assert_called_once()
        self.tool._on_toggled(False)
        self.map_tool.finish.assert_called_once()

    def test_map_tool_finished_unchecks_toolbar_without_finishing_again(self):
        self.tool.toggle(True)
        self.tool._on_map_tool_finished()
        self.assertFalse(self.tool.active)
        self.map_tool.finish.assert_not_called()
        self.tool.toggle(True)  # can be restarted afterwards
        self.assertEqual(2, self.map_tool.start.call_count)

    def test_teardown_releases_map_tool_and_unchecks(self):
        self.tool.toggle(True)
        self.tool.teardown()
        self.map_tool.finish.assert_called_once()
        self.assertFalse(self.tool.active)

    def test_teardown_disconnects_map_tool_finished(self):
        self.tool.teardown()
        self.map_tool.finished.disconnect.assert_called_with(self.tool._on_map_tool_finished)

    def test_map_tool_finished_tolerates_deleted_toolbar(self):
        self.tool._widget.toolbar.selection_action = MagicMock(**{'setChecked.side_effect': RuntimeError('deleted')})
        self.tool._on_map_tool_finished()

    def test_teardown_without_activation_does_not_finish(self):
        self.tool.teardown()
        self.map_tool.finish.assert_not_called()

    def test_selection_change_ignored_when_inactive(self):
        self.tool._on_layer_selection_changed([1])
        self.widget.plot_manager.update_feature_selection.assert_not_called()

    def test_selection_change_updates_plot_when_active(self):
        self.tool.toggle(True)
        self.tool._on_layer_selection_changed([1, 2])
        self.widget.plot_manager.update_feature_selection.assert_called_once_with(self.widget.qgis.current_layer, [1, 2])
        self.widget.update_plot.assert_called_once()

    def test_clear_requested(self):
        self.tool._on_clear_requested()
        self.widget.plot_manager.clear_feature_selection.assert_called_once()
        self.widget.update_plot.assert_called_once()

    def test_no_viewer_means_no_map_tool(self):
        w = make_widget(None)
        w.tv = None
        tool = SelectionTool(w)
        tool.toggle(True)  # must not raise
        self.assertTrue(tool.active)


class TestSelectionMapTool(TestCase):

    def setUp(self):
        viewer = MagicMock()
        viewer.help_text.owner = None
        patcher = patch('tuflow.tuflow_viewer_v2.map_tools.selection_tool.get_viewer_instance', return_value=viewer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.viewer = viewer
        self.canvas = QGIS.iface.mapCanvas()
        self.canvas.installEventFilter = MagicMock()
        self.canvas.removeEventFilter = MagicMock()
        self.tool = SelectionMapTool(MagicMock(), self.canvas)
        self.tool.shift_focus = MagicMock()

    def test_start_is_reference_counted(self):
        self.tool.start()
        self.tool.start()
        self.assertEqual(2, self.tool.stack)
        self.assertEqual(1, self.canvas.installEventFilter.call_count)
        self.tool.finish()
        self.assertTrue(self.tool.active)
        self.tool.finish()
        self.assertFalse(self.tool.active)
        self.canvas.removeEventFilter.assert_called_once()

    def test_finish_does_not_underflow(self):
        self.tool.finish()
        self.tool.finish()
        self.assertEqual(0, self.tool.stack)
        self.tool.start()
        self.assertEqual(1, self.tool.stack)

    def test_escape_stops_completely_and_notifies(self):
        from tuflow.compatibility_routines import QT_KEY_ESCAPE, QT_EVENT_KEY_PRESS
        self.tool.start()
        self.tool.start()
        finished = MagicMock()
        self.tool.finished.connect(finished)
        event = MagicMock()
        event.type.return_value = QT_EVENT_KEY_PRESS
        event.key.return_value = QT_KEY_ESCAPE
        self.assertTrue(self.tool.eventFilter(None, event))
        self.assertEqual(0, self.tool.stack)
        self.assertFalse(self.tool.active)
        finished.assert_called_once()

    def test_help_text_hidden_on_stop(self):
        self.tool.start()
        self.assertEqual('selection_map_tool', self.viewer.help_text.owner)
        self.tool.finish()
        self.viewer.help_text.hide.assert_called_once()
