from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.enums import SelectionType
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import draw_controller as dc

MODULE = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.draw_controller'


def make_controller(geom_type='marker'):
    widget = MagicMock()
    widget._geom_type = geom_type
    tool = MagicMock()
    tool.__contains__ = lambda self, x: x in self._items
    tool._items = []
    with patch.object(dc.DrawController, '_create_tool', return_value=tool), patch(f'{MODULE}.QAction'):
        controller = dc.DrawController(widget, widget.exporter)
    return controller, widget, tool


def map_item(colour='#ff0000'):
    item = MagicMock()
    item.color.return_value.name.return_value = colour
    item.fillColor.return_value.name.return_value = colour
    return item


class TestDrawController(TestCase):

    def test_tool_signals_connected(self):
        c, w, tool = make_controller()
        tool.updated.connect.assert_called_with(c.on_tool_updated)
        tool.finished.connect.assert_called_with(c.on_tool_finished)

    def test_set_tool_swaps_connections(self):
        c, w, old = make_controller()
        new = MagicMock()
        c.set_tool(new)
        old.updated.disconnect.assert_called_once()
        old.finished.disconnect.assert_called_once()
        self.assertIs(new, c.tool)

    def test_toggle_on_sets_markers_and_starts(self):
        c, w, tool = make_controller('marker')
        c.toggle(True)
        tool.set_markers.assert_called_once_with(w.plot_window.markers())
        tool.start.assert_called_once()

    def test_toggle_on_sets_lines_for_line_widget(self):
        c, w, tool = make_controller('line')
        c.toggle(True)
        tool.set_lines.assert_called_once_with(w.plot_window.lines())
        tool.set_markers.assert_not_called()

    def test_toggle_off_finishes_and_unchecks(self):
        c, w, tool = make_controller()
        c.toggle(False)
        tool.finish.assert_called_once()
        w.toolbar.draw_action.setChecked.assert_called_once_with(False)

    def test_tool_finished_unchecks_toolbar(self):
        c, w, tool = make_controller()
        c.on_tool_finished()
        w.toolbar.draw_action.setChecked.assert_called_once_with(False)

    def test_is_active(self):
        c, w, tool = make_controller()
        tool.active = True
        self.assertTrue(c.is_active())
        c.tool = None
        self.assertFalse(c.is_active())

    def test_new_item_is_added_to_window_and_plot(self):
        c, w, tool = make_controller()
        item = map_item()
        c.on_tool_updated(item, True)
        w._plot_window.add_drawn_item.assert_called_once_with(item, ())
        w.plot_manager.add_drawn_item.assert_called_once_with(item)
        w.update_plot.assert_called_once()

    def test_updated_item_replaces_selection_and_notifies_window(self):
        c, w, tool = make_controller('line')
        item = map_item()
        c.on_tool_updated(item, False)
        w._plot_window.update_line.assert_called_once()
        w.plot_manager.remove_drawn_item.assert_called_once_with(item)
        w.plot_manager.add_drawn_item.assert_called_once_with(item)
        w.drawn_item_geom_changed.emit.assert_called_once_with(item)
        self.assertFalse(c._block_signal)

    def test_updates_ignored_without_plot_window(self):
        c, w, tool = make_controller()
        w._plot_window = None
        c.on_tool_updated(map_item(), True)
        w.plot_manager.add_drawn_item.assert_not_called()

    def test_action_toggled(self):
        c, w, tool = make_controller()
        action = MagicMock()
        c.on_action_toggled(action, True)
        w.plot_manager.add_drawn_item.assert_called_once_with(action.map_item)
        c.on_action_toggled(action, False)
        w.plot_manager.remove_drawn_item.assert_called_once_with(action.map_item)
        self.assertEqual(2, w.update_plot.call_count)

    def test_action_removed_removes_from_tool_window_and_releases_colour(self):
        c, w, tool = make_controller()
        item = map_item('#00ff00')
        tool._items.append(item)
        action = MagicMock()
        action.map_item = item
        c.on_action_removed(action)
        tool.remove.assert_called_once_with(map_item=item)
        w._plot_window.remove_drawn_item.assert_called_once_with(item)
        w.release_colour.assert_called_once_with('#00ff00', SelectionType.DRAWN)
        self.assertFalse(c._block_signal)

    def test_action_removed_blocked_is_ignored(self):
        c, w, tool = make_controller()
        c._block_signal = True
        c.on_action_removed(MagicMock())
        w.plot_manager.remove_drawn_item.assert_not_called()

    def test_clear_drawn_items_releases_all_colours(self):
        c, w, tool = make_controller()
        items = [map_item('#111111'), map_item('#222222')]
        w._plot_window.markers.return_value = items
        c.clear_drawn_items()
        self.assertEqual(2, w.release_colour.call_count)
        w.plot_manager.clear_drawn_selection.assert_called_once()
        w._plot_window.clear_markers.assert_called_once()
        w.update_plot.assert_called_once()

    def test_drawn_items_empty_without_window(self):
        c, w, tool = make_controller()
        w._plot_window = None
        self.assertEqual([], c.drawn_items())

    def test_teardown_finishes_active_tool_and_clears_when_last_plot(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = True
        w._plot_window.find_plot_widget_from_geom_type.return_value = [w]
        c.teardown()
        tool.finish.assert_called_once()
        tool.clear.assert_called_once()

    def test_teardown_keeps_tool_items_when_other_plots_share_them(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = False
        w._plot_window.find_plot_widget_from_geom_type.return_value = [w, MagicMock(_closed=False)]
        c.teardown()
        tool.clear.assert_not_called()

    def test_teardown_stops_listening_to_plot_window(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = False
        pw = w._plot_window
        pw.find_plot_widget_from_geom_type.return_value = [w, MagicMock(_closed=False)]
        c.teardown()
        pw.markersChanged.disconnect.assert_called_once_with(c._on_markers_changed)

    def test_teardown_releases_drawn_colours_and_clears_window_when_last_plot(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = False
        pw = w._plot_window
        pw.find_plot_widget_from_geom_type.return_value = [w]
        pw.markers.return_value = [map_item('#111111'), map_item('#222222')]
        c.teardown()
        self.assertEqual(['#111111', '#222222'], [x.args[0] for x in w.release_colour.call_args_list])
        pw.clear_markers.assert_called_once()

    def test_teardown_keeps_drawn_colours_when_other_plots_remain(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = False
        pw = w._plot_window
        pw.find_plot_widget_from_geom_type.return_value = [w, MagicMock(_closed=False)]
        pw.markers.return_value = [map_item('#111111')]
        c.teardown()
        w.release_colour.assert_not_called()
        pw.clear_markers.assert_not_called()

    def test_teardown_clears_tool_when_other_plots_are_already_closed(self):
        c, w, tool = make_controller()
        tool.isActive.return_value = False
        w._plot_window.find_plot_widget_from_geom_type.return_value = [w, MagicMock(_closed=True)]
        c.teardown()
        tool.clear.assert_called_once()


class TestDrawnItemNumber(TestCase):

    def test_number_matches_menu_order(self):
        c, w, tool = make_controller('marker')
        w._plot_window.markers.return_value = [map_item('#ff0000'), map_item('#00ff00')]
        self.assertEqual(2, c.drawn_item_number('#00ff00'))
        self.assertIsNone(c.drawn_item_number('#0000ff'))
