from unittest import TestCase
from qgis.PyQt.QtCore import Qt
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.pyqtgraph.graphicsItems.LegendItem import ItemSample
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import legend as lg

MODULE = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.legend'


class FakeCurve(lg.TuflowViewerCurve):

    def __init__(self, name, visible=True):
        super().__init__()
        self.opts = {'name': name}
        self._visible = visible

    def isVisible(self):
        return self._visible


def make_legend(curves):
    widget = MagicMock()
    widget.plot_graph.items.return_value = curves
    context_menu = MagicMock()
    with patch(f'{MODULE}.QAction'), patch(f'{MODULE}.SpinBoxAction'):
        legend = lg.PlotLegend(widget, context_menu)
    return legend, widget, context_menu


class TestPlotLegend(TestCase):

    def test_action_registered_in_context_menu(self):
        legend, w, menu = make_legend([])
        self.assertEqual(4, menu.add_action.call_count)
        self.assertIs(legend.action, menu.add_action.call_args_list[0].args[0])

    def test_hidden_by_default_and_refresh_is_noop(self):
        legend, w, menu = make_legend([FakeCurve('a')])
        legend.refresh()
        self.assertFalse(legend.visible)

    def test_toggle_on_adds_visible_named_curves(self):
        curves = [FakeCurve('a'), FakeCurve('b', visible=False), FakeCurve(''), MagicMock()]
        legend, w, menu = make_legend(curves)
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush'), patch(f'{MODULE}.mkPen'):
            legend._on_toggled(True)
            item = item_cls.return_value
            item.setParentItem.assert_called_once_with(w.plot_graph.graphicsItem())
            item.addItem.assert_called_once_with(curves[0], 'a')
            self.assertTrue(legend.visible)

    def test_legend_styled_from_theme(self):
        legend, w, menu = make_legend([])
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush') as brush, patch(f'{MODULE}.mkPen') as pen:
            legend._on_toggled(True)
            brush.assert_called_once_with(w.theme_palette.base().color())
            pen.assert_called_once_with(w.theme_palette.text().color())
            kwargs = item_cls.call_args.kwargs
            self.assertIs(brush.return_value, kwargs['brush'])
            self.assertIs(pen.return_value, kwargs['pen'])

    def test_set_theme_restyles_showing_legend(self):
        legend, w, menu = make_legend([])
        legend.set_theme()  # no legend showing is a no-op
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush') as brush, patch(f'{MODULE}.mkPen') as pen:
            legend._on_toggled(True)
            item = item_cls.return_value
            item.items = []
            legend.set_theme()
            item.setBrush.assert_called_once_with(brush.return_value)
            item.setPen.assert_called_once_with(pen.return_value)

    def test_refresh_rebuilds(self):
        curves = [FakeCurve('a')]
        legend, w, menu = make_legend(curves)
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush'), patch(f'{MODULE}.mkPen'):
            legend._on_toggled(True)
            item = item_cls.return_value
            item.reset_mock()
            curves.append(FakeCurve('b'))
            legend.refresh()
            item.clear.assert_called_once()
            self.assertEqual(2, item.addItem.call_count)

    def test_toggle_off_and_teardown_remove_legend(self):
        legend, w, menu = make_legend([])
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush'), patch(f'{MODULE}.mkPen'):
            legend._on_toggled(True)
            legend._on_toggled(False)
            self.assertFalse(legend.visible)
            item_cls.return_value.scene.return_value.removeItem.assert_called_once()
            legend.teardown()


def curve(result='r1', loc='', sel_type='selection', data_type='Water Level', colour='#ff0000'):
    c = FakeCurve('')
    c.result_name, c.loc, c.sel_type, c.data_type_pretty = result, loc, sel_type, data_type
    c._src_item = MagicMock(colour=colour)
    return c


class TestCurveText(TestCase):

    def setUp(self):
        self.legend, self.w, _ = make_legend([])
        self.w.drawing.drawn_item_number.side_effect = lambda col: {'#ff0000': 1, '#00ff00': 2}.get(col)

    def test_selected_feature_single_result(self):
        self.assertEqual('Chan1 - Water Level', self.legend.curve_text(curve(loc='Chan1'), False))

    def test_selected_feature_multiple_results(self):
        self.assertEqual('r1 - Chan1 - Water Level', self.legend.curve_text(curve(loc='Chan1'), True))

    def test_list_loc_is_joined(self):
        self.assertEqual('A, B - Water Level', self.legend.curve_text(curve(loc=['A', 'B']), False))

    def test_drawn_item_uses_item_number(self):
        c = curve(sel_type='drawn', colour='#00ff00')
        self.assertEqual('Item 2 - Water Level', self.legend.curve_text(c, False))
        self.assertEqual('r1 - Item 2 - Water Level', self.legend.curve_text(c, True))

    def test_refresh_includes_result_name_only_for_several_results(self):
        curves = [curve('r1', 'A'), curve('r2', 'A')]
        self.w.plot_graph.items.return_value = curves
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush'), patch(f'{MODULE}.mkPen'):
            self.legend._on_toggled(True)
            texts = [c.args[1] for c in item_cls.return_value.addItem.call_args_list]
        self.assertEqual(['r2 - A - Water Level', 'r1 - A - Water Level'], texts)

    def test_refresh_lists_oldest_curve_first(self):
        curves = [curve('r1', 'B'), curve('r1', 'A')]  # scene order: newest first
        self.w.plot_graph.items.return_value = curves
        with patch(f'{MODULE}.LegendItem') as item_cls, patch(f'{MODULE}.mkBrush'), patch(f'{MODULE}.mkPen'):
            self.legend._on_toggled(True)
            texts = [c.args[1] for c in item_cls.return_value.addItem.call_args_list]
        self.assertEqual(['A - Water Level', 'B - Water Level'], texts)


class TestLegendFontSize(TestCase):

    def test_font_size_action_always_shown(self):
        legend, w, menu = make_legend([])
        callback = menu.add_action.call_args_list[1].kwargs['callback']
        self.assertTrue(callback(None))
        legend._legend = MagicMock()
        self.assertTrue(callback(None))

    def test_set_font_size_updates_legend(self):
        legend, w, menu = make_legend([])
        legend.set_font_size(12)  # no legend: no-op
        legend._legend = MagicMock()
        with patch.object(legend, 'refresh') as refresh:
            legend.set_font_size(12)
        legend._legend.setLabelTextSize.assert_called_once_with('12pt')
        refresh.assert_called_once()


class TestPolygonSample(TestCase):

    def test_polygons_use_box_sample_and_others_fall_back(self):
        from unittest.mock import patch as _patch
        item = MagicMock(spec=lg.Polygons)
        item.opts = {'pen': '#000000', 'brush': (200, 200, 200, 128)}
        item.isVisible.return_value = True
        sample = lg.PolygonItemSample.__new__(lg.PolygonItemSample)
        sample.item = item
        painter = MagicMock()
        with _patch.object(ItemSample, 'paint') as base_paint:
            sample.paint(painter)
            base_paint.assert_not_called()
            painter.drawRect.assert_called_once()
            painter.drawLine.assert_not_called()
            sample.item = FakeCurve('line')
            sample.paint(painter)
            base_paint.assert_called_once()


class TestCurtainColourBar(TestCase):

    def _curve(self):
        from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.polycollection import ColourCurve
        c = MagicMock(spec=lg.PolyCollection)
        c.minval, c.maxval = 0., 2.
        c.colour_gradient = ColourCurve()
        c.data_type_pretty = 'Velocity'
        c.data_type = 'velocity'
        c.src_item.output.units = 'SI'
        c.isVisible.return_value = True
        return c

    def test_curtain_legend_is_a_single_colour_bar(self):
        curve = self._curve()
        other = self._curve()
        widget = MagicMock()
        widget.PLOT_TYPE = lg.PlotType.CURTAIN
        widget.plot_graph.items.return_value = [other, curve]
        with patch(f'{MODULE}.QAction'), patch(f'{MODULE}.SpinBoxAction') as spin:
            spin.return_value.value.return_value = 9
            legend = lg.PlotLegend(widget, MagicMock())
        legend._legend = MagicMock()
        legend.refresh()
        legend._legend.addItem.assert_called_once()
        sample, text = legend._legend.addItem.call_args[0]
        self.assertIsInstance(sample, lg.ColourBarSample)
        self.assertIs(curve, sample.item)  # oldest first
        self.assertEqual('', text)
        self.assertEqual('V (m/s)', sample._title)

    def test_horizontal_orientation(self):
        legend, widget, _ = make_legend([self._curve()])
        widget.PLOT_TYPE = lg.PlotType.CURTAIN
        with patch(f'{MODULE}.QAction'), patch(f'{MODULE}.SpinBoxAction') as spin:
            spin.return_value.value.return_value = 9
            legend = lg.PlotLegend(widget, MagicMock())
        self.assertIsNotNone(legend.orientation_action)
        legend.orientation_action.isChecked.return_value = True
        legend.colour_bar_length_action.value.return_value = 300
        legend._legend = MagicMock()
        legend.refresh()
        sample = legend._legend.addItem.call_args[0][0]
        self.assertTrue(sample._horizontal)
        self.assertEqual(300, sample._bar_length)
        self.assertGreater(sample.boundingRect().width(), 300)
        sample.paint(MagicMock())
        self.assertGreater(sample.boundingRect().width(), sample.boundingRect().height())

    def test_vertical_length(self):
        sample = lg.ColourBarSample(self._curve(), 'V', 9, False, 220)
        self.assertEqual(220, sample._bar_length)
        self.assertGreater(sample.boundingRect().height(), 220)

    def test_no_orientation_or_length_action_for_other_plots(self):
        legend, _, _ = make_legend([])
        self.assertIsNone(legend.orientation_action)
        self.assertIsNone(legend.colour_bar_length_action)

    def test_clicking_colour_bar_does_not_hide_the_plot_item(self):
        curve = self._curve()
        sample = lg.ColourBarSample(curve, 'V', 9)
        event = MagicMock()
        event.button.return_value = Qt.MouseButton.LeftButton
        sample.mouseClickEvent(event)
        curve.setVisible.assert_not_called()
        event.accept.assert_called_once()

    def test_colour_bar_tick_labels_and_paint(self):
        sample = lg.ColourBarSample(self._curve(), 'Velocity', 9)
        self.assertEqual(['0', '0.5', '1', '1.5', '2'], [t for _, t in sample._labels])
        sample.paint(MagicMock())


class TestRefreshOnlyWhenChanged(TestCase):

    def test_unchanged_curves_do_not_rebuild(self):
        c = curve(loc='Chan1')
        legend, widget, _ = make_legend([c])
        legend._legend = MagicMock()
        legend.refresh()
        legend.refresh()
        legend._legend.clear.assert_called_once()
        legend._legend.addItem.assert_called_once()

    def test_changed_text_or_font_rebuilds(self):
        c = curve(loc='Chan1')
        legend, widget, _ = make_legend([c])
        legend._legend = MagicMock()
        legend.refresh()
        c.loc = 'Chan2'
        legend.refresh()
        self.assertEqual(2, legend._legend.clear.call_count)
        legend.font_size_action.value.return_value = 12
        legend.refresh()
        self.assertEqual(3, legend._legend.clear.call_count)

    def test_colour_bar_not_rebuilt_for_same_data(self):
        t = TestCurtainColourBar()
        c = t._curve()
        c.minval, c.maxval = 0., 2.
        widget = MagicMock()
        widget.PLOT_TYPE = lg.PlotType.CURTAIN
        widget.plot_graph.items.return_value = [c]
        with patch(f'{MODULE}.QAction'), patch(f'{MODULE}.SpinBoxAction') as spin:
            spin.return_value.value.return_value = 9
            legend = lg.PlotLegend(widget, MagicMock())
        legend._legend = MagicMock()
        legend.refresh()
        legend.refresh()
        self.assertEqual(1, legend._legend.addItem.call_count)
        c.maxval = 3.
        legend.refresh()
        self.assertEqual(2, legend._legend.addItem.call_count)


class TestLegendBorder(TestCase):

    def test_border_action_below_show_legend_and_checked_by_default(self):
        widget, context_menu = MagicMock(), MagicMock()
        with patch(f'{MODULE}.QAction', side_effect=lambda *a: MagicMock()), patch(f'{MODULE}.SpinBoxAction'):
            legend = lg.PlotLegend(widget, context_menu)
        positions = {c.args[0]: c.kwargs['position'] for c in context_menu.add_action.call_args_list}
        self.assertEqual(positions[legend.action] + 1, positions[legend.border_action])
        legend.border_action.setChecked.assert_called_once_with(True)

    def test_columns_action_below_border_and_applied_on_refresh(self):
        widget, context_menu = MagicMock(), MagicMock()
        with patch(f'{MODULE}.QAction', side_effect=lambda *a: MagicMock()), patch(f'{MODULE}.SpinBoxAction', side_effect=lambda *a: MagicMock()):
            legend = lg.PlotLegend(widget, context_menu)
        positions = {c.args[0]: c.kwargs['position'] for c in context_menu.add_action.call_args_list}
        self.assertEqual(positions[legend.border_action] + 1, positions[legend.columns_action])
        widget.plot_graph.items.return_value = [FakeCurve('a'), FakeCurve('b')]
        legend._legend = MagicMock()
        legend.columns_action.value.return_value = 2
        legend.refresh()
        legend._legend.setColumnCount.assert_called_once_with(2)

    def test_unchecked_border_removes_pen(self):
        legend, _, _ = make_legend([])
        legend._legend = MagicMock()
        legend.border_action.isChecked.return_value = False
        with patch(f'{MODULE}.mkPen') as pen:
            legend._update_border()
        pen.assert_called_once_with(None)
        legend._legend.setPen.assert_called_once_with(pen.return_value)

    def test_checked_border_uses_theme_text_colour(self):
        legend, widget, _ = make_legend([])
        legend._legend = MagicMock()
        legend.border_action.isChecked.return_value = True
        with patch(f'{MODULE}.mkPen') as pen:
            legend._update_border()
        pen.assert_called_once_with(widget.theme_palette.text().color())
